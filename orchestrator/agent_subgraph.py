"""
A2 + A3 + A9: one agent's day as a LangGraph subgraph.

    perceive -> llm <-> tools (at most 3 rounds) -> validate -> commit -> reflect
                 ^                                   |
                 +---- one repair try on a bad answer+

perceive  builds the prompt: persona, offered actions, recalled memories, observation.
llm       calls the model; with tools bound while rounds are left.
tools     runs every tool call of that round (parallel calls allowed) and returns results.
validate  parses the JSON action and checks it against the offered actions; a bad
          answer gets ONE repair round with the error, then the routine takes over.
commit    hands the proposal to the world graph (the engine is the only one that
          really commits; agents never touch the world).
reflect   writes a short memory of what the agent decided and why.

Runtime objects (llm, tools, memory, traits) travel in config["configurable"],
so the graph is compiled once and shared by all 20 agents.
"""
import json
from typing import Any, Optional, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from agents.action_parser import parse_agent_action
from agents.catalog import offered_actions
from agents.prompts import build_agent_context

MAX_TOOL_ROUNDS = 3
MAX_REPAIRS = 1


class AgentState(TypedDict, total=False):
    obs: Any
    messages: list
    rounds: int
    repairs: int
    offered: list
    action: Optional[Any]
    error: str
    tokens_in: int
    tokens_out: int
    tokens_estimated: bool
    llm_calls: int
    tool_calls: list


def _cfg(config):
    return (config or {}).get("configurable", {})


def _usage(msg, prompt_chars):
    meta = getattr(msg, "usage_metadata", None) or {}
    if meta.get("input_tokens") is not None:
        return meta.get("input_tokens", 0), meta.get("output_tokens", 0), False
    text = msg.content if isinstance(msg.content, str) else json.dumps(msg.content, default=str)
    return prompt_chars // 4, max(1, len(text) // 4), True


def perceive(state: AgentState, config):
    c = _cfg(config)
    obs = state["obs"]
    memory = c.get("memory")
    tools = c.get("tools") or []
    blocked = set(c.get("blocked_actions") or ())
    offered = [a for a in offered_actions(obs.role_key, obs) if a not in blocked] or ["skip"]
    query = " ".join(obs.news + obs.what_changed + [r.reason for r in obs.open_requests]) or "food money help"
    memory_text = memory.prompt_block(query, obs.day) if memory is not None else None
    context = build_agent_context(obs.role_key, obs, memory_text=memory_text, allowed_actions=offered,
                                  traits=c.get("traits"), tool_names=[t.name for t in tools])
    return {"messages": [HumanMessage(content=context)], "rounds": 0, "repairs": 0, "offered": offered,
            "tokens_in": 0, "tokens_out": 0, "tokens_estimated": False, "llm_calls": 0, "tool_calls": []}


def call_llm(state: AgentState, config):
    c = _cfg(config)
    llm = c["llm"]
    tools = c.get("tools") or []
    messages = list(state["messages"])
    use_tools = bool(tools) and state["rounds"] < MAX_TOOL_ROUNDS and state["repairs"] == 0
    if bool(tools) and state["rounds"] >= MAX_TOOL_ROUNDS and not isinstance(messages[-1], HumanMessage):
        messages.append(HumanMessage(content="Tool calling limit reached. Do not call any more tools. "
                                             "Return your final JSON action now."))
    model = llm.bind_tools(tools) if use_tools and hasattr(llm, "bind_tools") else llm
    resp = model.invoke(messages)
    if not use_tools and getattr(resp, "tool_calls", None):
        resp = AIMessage(content=resp.content or "", usage_metadata=getattr(resp, "usage_metadata", None))
    tin, tout, est = _usage(resp, sum(len(str(m.content)) for m in messages))
    return {"messages": messages + [resp], "tokens_in": state["tokens_in"] + tin,
            "tokens_out": state["tokens_out"] + tout, "tokens_estimated": state["tokens_estimated"] or est,
            "llm_calls": state["llm_calls"] + 1}


def run_tools(state: AgentState, config):
    tool_map = {t.name: t for t in (_cfg(config).get("tools") or [])}
    last = state["messages"][-1]
    out, log = [], list(state["tool_calls"])
    for call in last.tool_calls:
        tool = tool_map.get(call["name"])
        if tool is None:
            result = f"Error: tool '{call['name']}' is not available to you."
        else:
            try:
                result = tool.invoke(call.get("args") or {})
            except Exception as err:
                result = f"Tool failed: {err}"
        log.append({"name": call["name"], "args": call.get("args") or {}, "result": str(result)[:400]})
        out.append(ToolMessage(content=str(result), tool_call_id=call.get("id") or call["name"]))
    return {"messages": state["messages"] + out, "rounds": state["rounds"] + 1, "tool_calls": log}


def after_llm(state: AgentState):
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None) and state["rounds"] < MAX_TOOL_ROUNDS:
        return "tools"
    return "validate"


def validate(state: AgentState, config):
    obs = state["obs"]
    last = state["messages"][-1]
    text = last.content if isinstance(last.content, str) else json.dumps(last.content)
    action = parse_agent_action(text, obs.agent_id)
    error = ""
    if action is None:
        error = "Your answer was not one valid JSON action."
    elif action.type.value not in state["offered"]:
        error = f"'{action.type.value}' is not offered to you today. Choose one of: {', '.join(state['offered'])}."
    elif action.type.value in ("give", "lend") and action.target_agent_id == obs.agent_id:
        error = "You cannot give or lend to yourself."
    if error and state["repairs"] < MAX_REPAIRS:
        return {"messages": state["messages"] + [HumanMessage(content=f"{error} Reply with ONE JSON action only.")],
                "repairs": state["repairs"] + 1, "error": error, "action": None}
    return {"action": None if error else action, "error": error}


def after_validate(state: AgentState):
    if state.get("error") and state.get("action") is None and state["repairs"] <= MAX_REPAIRS \
            and isinstance(state["messages"][-1], HumanMessage):
        return "llm"
    return "commit"


def commit(state: AgentState):
    # The proposal leaves the agent here; the world graph's commit node applies it.
    return {}


def reflect(state: AgentState, config):
    memory = _cfg(config).get("memory")
    act = state.get("action")
    if memory is not None and act is not None:
        looked = sorted({t["name"] for t in state.get("tool_calls", [])})
        memory.add(state["obs"].day, "intent",
                   f"I decided to {act.type.value}" + (f" ({act.reason})" if act.reason else "")
                   + (f" after checking {', '.join(looked)}" if looked else "") + ".", 0.3,
                   about=act.target_agent_id)
    return {}


def build_agent_subgraph():
    g = StateGraph(AgentState)
    g.add_node("perceive", perceive)
    g.add_node("llm", call_llm)
    g.add_node("tools", run_tools)
    g.add_node("validate", validate)
    g.add_node("commit", commit)
    g.add_node("reflect", reflect)
    g.add_edge(START, "perceive")
    g.add_edge("perceive", "llm")
    g.add_conditional_edges("llm", after_llm, {"tools": "tools", "validate": "validate"})
    g.add_edge("tools", "llm")
    g.add_conditional_edges("validate", after_validate, {"llm": "llm", "commit": "commit"})
    g.add_edge("commit", "reflect")
    g.add_edge("reflect", END)
    return g.compile()


AGENT_GRAPH = build_agent_subgraph()


def run_agent_graph(obs, llm, tools=None, memory=None, traits=None, blocked_actions=()):
    """Run one agent's day. Returns the final state (action may be None).
    blocked_actions: actions the agent knows it cannot use today (e.g. post_request while
    its own request is still open)."""
    return AGENT_GRAPH.invoke({"obs": obs},
                              config={"configurable": {"llm": llm, "tools": tools or [], "memory": memory,
                                                       "traits": traits, "blocked_actions": list(blocked_actions)},
                                      "recursion_limit": 25})
