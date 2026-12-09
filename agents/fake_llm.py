"""
A deterministic stand-in for the Groq chat model, used by the 20-agent tests and by
`run_sim.py --fake-llm` to dry-run the whole LLM pipeline without a key or network.

It behaves like a tool-calling model: it reads the prompt, may call look-up tools
(verify_request + safe_gift_amount in parallel when there is a help request), then
answers with ONE JSON action chosen only from the actions the prompt offers. It
reports token usage like a real model. Every `bad_every`-th first answer is broken
on purpose so the validator's repair round is exercised.
"""
import json
import re

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

OBS_RE = re.compile(r"TODAY'S OBSERVATION:\s*(\{.*\})\s*Based only", re.S)
OFFERED_RE = re.compile(r"ACTIONS YOU ARE OFFERED TODAY:\n(.*?)\n\n", re.S)


class FakeVillageLLM:
    def __init__(self, bad_every=0, use_tools=True):
        self.bad_every = bad_every
        self.use_tools = use_tools
        self.calls = 0
        self._tools = []

    def bind_tools(self, tools):
        clone = FakeVillageLLM(self.bad_every, self.use_tools)
        clone._tools = [t.name for t in tools]
        clone._parent = self
        return clone

    def _count(self):
        root = getattr(self, "_parent", self)
        root.calls += 1
        return root.calls

    def invoke(self, messages):
        n = self._count()
        if isinstance(messages, str):
            return AIMessage(content="I should keep enough food.\nHelp people who were honest with me.",
                             usage_metadata={"input_tokens": len(messages) // 4, "output_tokens": 12,
                                             "total_tokens": len(messages) // 4 + 12})
        prompt = next((m.content for m in messages if isinstance(m, HumanMessage)), "")
        tin = sum(len(str(m.content)) for m in messages) // 4
        obs = json.loads(OBS_RE.search(prompt).group(1))
        offered = re.findall(r"^- ([a-z_]+):", OFFERED_RE.search(prompt).group(1), re.M) if OFFERED_RE.search(prompt) else ["skip"]
        tool_results = [m for m in messages if isinstance(m, ToolMessage)]
        repairs = sum(1 for m in messages if isinstance(m, HumanMessage) and "JSON action only" in m.content)

        # round 1: look things up when someone asked for help
        reqs = obs.get("open_requests") or []
        if self._tools and not tool_results and reqs and "verify_request" in self._tools:
            rid = max(reqs, key=lambda r: r["claimed_severity"])["request_id"]
            calls = [{"name": "verify_request", "args": {"request_id": rid}, "id": f"v{n}", "type": "tool_call"}]
            if "safe_gift_amount" in self._tools:
                calls.append({"name": "safe_gift_amount", "args": {"request_id": rid}, "id": f"s{n}", "type": "tool_call"})
            return AIMessage(content="", tool_calls=calls, usage_metadata=self._usage(tin, 30))

        if self.bad_every and obs["agent_id"] % self.bad_every == 0 and repairs == 0 and obs["day"] == 1:
            return AIMessage(content="I think I will rest today.", usage_metadata=self._usage(tin, 8))

        action = self._choose(obs, offered, tool_results)
        return AIMessage(content="```json\n" + json.dumps(action) + "\n```", usage_metadata=self._usage(tin, 40))

    @staticmethod
    def _usage(tin, tout):
        return {"input_tokens": tin, "output_tokens": tout, "total_tokens": tin + tout}

    def _choose(self, obs, offered, tool_results):
        def ok(t):
            return t in offered
        food_items = [i for i in ("food_cooked", "food_bread", "food_grocery") if obs["inventory"].get(i)]
        if obs["food_days_left"] <= 2 and food_items and ok("eat"):
            return {"type": "eat", "item": food_items[0], "reason": "my food is running out"}
        if obs["food_days_left"] <= 3 and not food_items and ok("buy") and obs["cash_cents"] >= 450:
            return {"type": "buy", "item": "food_grocery", "quantity": 1, "reason": "stock up on food"}
        for m in tool_results:
            try:
                data = json.loads(m.content)
            except (TypeError, ValueError):
                continue
            if isinstance(data, dict) and data.get("safe_amount_cents", 0) > 0 and ok("give"):
                req = next((r for r in obs["open_requests"] if r["request_id"] == data["request_id"]), None)
                if req:
                    return {"type": "give", "target_agent_id": req["from_agent_id"],
                            "amount_cents": data["safe_amount_cents"], "request_id": req["request_id"],
                            "reason": f"verified ({data.get('verdict')})"}
        if obs["money_days_left"] < 3 and ok("post_request"):
            return {"type": "post_request", "amount_cents": 1200, "claimed_severity": 3,
                    "reason": "money is nearly gone"}
        return {"type": "skip", "reason": "nothing urgent today"}
