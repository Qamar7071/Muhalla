"""
A10: the world graph. One simulated day as a LangGraph run, agents in parallel with Send.

    begin_day -> observe --Send per agent that must decide--> agent (x N, parallel) -> commit -> reflect -> END
                        \\--------------- nobody must decide --------------------------^

observe   builds the 20 observations, puts the routine action for everyone in the
          state (A8: agents that need no decision keep it, no LLM call) and fans out.
agent     runs the agent subgraph (orchestrator/agent_subgraph.py) with a key from
          the pool; on any failure the routine action stands.
commit    the engine applies all proposals in its seeded order and ends the day.
reflect   memories are updated from the day's events and reflection runs every few days.

AgentRuntime holds what is shared and not serialisable (world, key pool, memories,
logs), and travels in config["configurable"]["rt"].
"""
import operator
import random
import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agents import help_flow
from agents.catalog import needs_wakeup
from agents.memory import MemoryBank
from agents.personas import traits_for
from world.autopilot import routine_action


class DayState(TypedDict, total=False):
    day: int
    routine: dict                                    # agent_id -> routine Action
    proposals: Annotated[list, operator.add]         # Actions from the agent nodes
    decisions: Annotated[list, operator.add]         # A9 log rows
    result: Any


class AgentRuntime:
    """Everything the agent nodes share for a run."""

    def __init__(self, world, pool=None, memory=None, llm_factory=None, variant="base",
                 use_tools=True, use_reputation=True, reflect_llm=None):
        from orchestrator.key_pool import KeyPool
        self.world = world
        self.pool = pool if pool is not None else KeyPool()
        self.memory = memory or MemoryBank(world)
        self.llm_factory = llm_factory
        self.variant = variant
        self.use_tools = use_tools
        self.use_reputation = use_reputation
        self.reflect_llm = reflect_llm
        self.calls = []            # every agent decision, one row each (A9 / A12)
        self.verified_false = set()
        self.today = []            # observations of the current day

    def llm_for(self, key):
        if self.llm_factory is not None:
            return self.llm_factory(key)
        from agents.llm import get_llm
        return get_llm(key)

    def traits(self, role_key):
        return traits_for(role_key, self.variant)

    def routine(self, observations):
        w = self.world
        rng = random.Random(w.seed * 31 + w.day)
        return {o.agent_id: routine_action(w, o, rng, self.traits(o.role_key)["generosity"]) for o in observations}

    def must_decide(self, o):
        return o.needs_decision or needs_wakeup(o.role_key, o)


# ---------------------------------------------------------------- agent node
def decide_one(rt: AgentRuntime, obs):
    """One agent: key -> subgraph -> logged decision row. Returns (action or None, row)."""
    from agents.tools import build_agent_tools
    from orchestrator.agent_subgraph import run_agent_graph

    w = rt.world
    name = w.name(obs.role_key)
    row = {"day": w.day, "agent_id": obs.agent_id, "role": obs.role_key, "ok": False, "action": None,
           "seconds": 0.0, "key": "none", "tokens_in": 0, "tokens_out": 0, "tokens_estimated": False,
           "llm_calls": 0, "tools": [], "error": ""}
    key = rt.pool.acquire()
    if key is None:
        row["error"] = "no key free or token budget spent"
        w._log("tool_call", f"{name}: no key free, routine used.", obs.role_key, tool="routine", fallback=True)
        return None, row
    row["key"] = rt.pool.label(key)
    traits = rt.traits(obs.role_key)
    mem = rt.memory[obs.agent_id]

    def on_call(tool, args, result):
        w._log("tool_call", f"{name} looked up {tool}{' ' + str(args) if args else ''}.", obs.role_key,
               tool=tool, args=args, result=result[:400], key=row["key"])

    tools = build_agent_tools(w, obs.agent_id, obs=obs, memory=mem if rt.use_reputation else None,
                              generosity=traits["generosity"], on_call=on_call,
                              include_reputation=rt.use_reputation, include_tools=rt.use_tools)
    from agents.tools import world_read_lock
    with world_read_lock(w):
        own_open = any(r["from_agent_id"] == obs.agent_id and r["status"] == "open" for r in w.requests)
    blocked = ["post_request"] if own_open else []
    started = time.time()
    action = None
    try:
        final = run_agent_graph(obs, rt.llm_for(key), tools=tools, memory=mem, traits=traits,
                                blocked_actions=blocked)
        action = final.get("action")
        row.update(tokens_in=final.get("tokens_in", 0), tokens_out=final.get("tokens_out", 0),
                   tokens_estimated=final.get("tokens_estimated", False), llm_calls=final.get("llm_calls", 0),
                   tools=[t["name"] for t in final.get("tool_calls", [])], error=final.get("error", ""))
        rt.pool.record_usage(key, row["tokens_in"] + row["tokens_out"])
        row["ok"] = action is not None
    except Exception as err:          # rate limit, timeout, network
        rt.pool.report_error(key, err)
        row["error"] = f"{type(err).__name__}: {str(err)[:200]}"
        w._log("tool_call", f"{name}: LLM error ({type(err).__name__}), routine used.", obs.role_key,
               tool="llm_error", error=str(err)[:300], key=row["key"])
    row["seconds"] = round(time.time() - started, 2)
    if action is not None:
        row["action"] = action.type.value
        if action.type.value in ("give", "lend") and action.target_agent_id is not None:
            from agents.tools import world_read_lock
            with world_read_lock(w):
                _note_verification(rt, obs, action, row)
        w._log("tool_call", f"{name} decided: {action.type.value}{' - ' + action.reason if action.reason else ''}",
               obs.role_key, tool="decide", action=action.type.value, seconds=row["seconds"], key=row["key"],
               tokens=row["tokens_in"] + row["tokens_out"], tools_used=row["tools"])
    return action, row


def _note_verification(rt, obs, action, row):
    """For the experiments: did the giver check before giving, and was the claim doubtful?"""
    w = rt.world
    req = next((r for r in w.requests if r["from_agent_id"] == action.target_agent_id and r["status"] == "open"), None)
    row["target"] = action.target_agent_id
    row["verified"] = any(t in ("verify_request", "check_neighbour", "check_reputation", "safe_gift_amount")
                          for t in row["tools"])
    if req is not None:
        v = help_flow.verify_claim(w, req["request_id"])
        row["verdict"] = v.get("verdict")
        if row["verified"] and v.get("verdict") == "doubtful":
            rt.verified_false.add((obs.agent_id, action.target_agent_id))


def agent_node(payload, config):
    rt = config["configurable"]["rt"]
    action, row = decide_one(rt, payload["obs"])
    return {"proposals": [action] if action is not None else [], "decisions": [row]}


# ---------------------------------------------------------------- day nodes
def begin_day(state, config):
    rt = config["configurable"]["rt"]
    rt.world.begin_day()
    return {"day": rt.world.day}


def observe(state, config):
    rt = config["configurable"]["rt"]
    obs = rt.world.observations()
    rt.today = obs
    for o in obs:
        if not rt.must_decide(o):
            rt.world._log("tool_call", f"{rt.world.name(o.role_key)} follows the routine (no decision needed).",
                          o.role_key, tool="routine", skipped_llm=True)
    return {"routine": rt.routine(obs)}


def fan_out(state, config):
    rt = config["configurable"]["rt"]
    need = [o for o in rt.today if rt.must_decide(o)]
    if not need or len(rt.pool) == 0:
        if need:
            rt.world._log("system", "No Groq key found: LLM agents fall back to the routine.")
        return "commit"
    return [Send("agent", {"obs": o}) for o in need]


def merge(routine, proposals):
    final = dict(routine)
    for a in proposals:
        final[a.agent_id] = a
    return list(final.values())


def commit(state, config):
    rt = config["configurable"]["rt"]
    w = rt.world
    actions = merge(state.get("routine", {}), state.get("proposals", []))
    results = w.apply_actions(actions)
    end = w.end_day()
    ok = sum(1 for r in results.values() if r.ok)
    rt.calls.extend(state.get("decisions", []))
    return {"result": {"day": w.day, "actions": len(results), "accepted": ok, "rejected": len(results) - ok,
                       "alive": end.data["alive"], "money_ok": end.data["money_ok"],
                       "ending_label": w.ending_label, "llm_decisions": len(state.get("decisions", []))}}


def reflect(state, config):
    rt = config["configurable"]["rt"]
    rt.memory.observe_day(rt.world, rt.verified_false)
    rt.verified_false = set()
    rt.memory.reflect_all(rt.world.day, rt.reflect_llm)
    rt.pool.reset_day()
    return {}


def build_world_graph():
    g = StateGraph(DayState)
    g.add_node("begin_day", begin_day)
    g.add_node("observe", observe)
    g.add_node("agent", agent_node)
    g.add_node("commit", commit)
    g.add_node("reflect", reflect)
    g.add_edge(START, "begin_day")
    g.add_edge("begin_day", "observe")
    g.add_conditional_edges("observe", fan_out, ["agent", "commit"])
    g.add_edge("agent", "commit")
    g.add_edge("commit", "reflect")
    g.add_edge("reflect", END)
    return g.compile()


def build_decision_graph():
    """Only the fan-out part, for callers that run the engine themselves (the API's step())."""
    def start(state, config):
        return {}

    def fan(state, config):
        rt = config["configurable"]["rt"]
        need = [o for o in rt.today if rt.must_decide(o)]
        return [Send("agent", {"obs": o}) for o in need] or END

    g = StateGraph(DayState)
    g.add_node("start", start)
    g.add_node("agent", agent_node)
    g.add_edge(START, "start")
    g.add_conditional_edges("start", fan, ["agent", END])
    g.add_edge("agent", END)
    return g.compile()


WORLD_GRAPH = build_world_graph()
DECISION_GRAPH = build_decision_graph()


def run_day(rt: AgentRuntime, max_concurrency=4):
    """Run one full day through the world graph. Returns the commit summary."""
    with rt.world.lock:
        if rt.world.is_over():
            return None
        out = WORLD_GRAPH.invoke({}, config={"configurable": {"rt": rt}, "max_concurrency": max_concurrency,
                                             "recursion_limit": 50})
        return out.get("result")


def run_days(rt: AgentRuntime, days, max_concurrency=4, on_day=None):
    results = []
    for _ in range(days):
        r = run_day(rt, max_concurrency)
        if r is None:
            break
        results.append(r)
        if on_day:
            on_day(r)
    return results
