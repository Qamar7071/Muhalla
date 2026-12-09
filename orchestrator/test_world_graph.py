"""All 20 LLM agents through the LangGraph world graph, with the deterministic fake model.

These are the "all tests with 20 LLM agents" from the tracker. They check the plumbing
end to end: every agent that must decide gets the subgraph, tools are called, actions are
valid and offered, tokens and seconds are logged per decision, memory and reflection run,
money is conserved. A run with the real Groq model is checkpoint B (scripts/run_sim.py).
"""
from agents.fake_llm import FakeVillageLLM
from experiments.metrics import action_entropy, token_measures
from orchestrator.day_runner import LLMDecider
from orchestrator.key_pool import KeyPool
from orchestrator.world_graph import AgentRuntime, run_days
from world.engine import World


def make_rt(seed=42, scenario="scenarios/earthquake_day3.json", **kw):
    w = World(seed=seed)
    if scenario:
        w.load_scenario(scenario)
    llm = FakeVillageLLM(bad_every=kw.pop("bad_every", 0))
    rt = AgentRuntime(w, pool=KeyPool.unlimited(["fake-key-" + "x" * 30]), llm_factory=lambda k: llm, **kw)
    return rt, llm


def test_twenty_agents_three_days_every_call_logged():
    rt, llm = make_rt()
    results = run_days(rt, 3)
    w = rt.world
    assert len(results) == 3 and all(r["money_ok"] for r in results)
    assert w.ledger.money_check().ok
    day1 = [c for c in rt.calls if c["day"] == 1]
    assert len(day1) == 20                                  # every agent decided on day 1
    assert {c["agent_id"] for c in day1} == set(range(1, 21))
    for c in rt.calls:
        assert c["ok"] and c["key"] == "key1"
        assert c["tokens_in"] > 0 and c["tokens_out"] > 0 and c["llm_calls"] >= 1
        assert c["seconds"] >= 0
    days = token_measures(rt.calls)
    assert [d["day"] for d in days] == [1, 2, 3]
    assert all(d["tokens"] > 0 for d in days)


def test_actions_are_offered_and_accepted():
    rt, _ = make_rt()
    run_days(rt, 6)
    rows = [r for day in rt.world.action_log.values() for r in day]
    assert len(rows) == 6 * 20
    assert all(r["ok"] for r in rows), [r for r in rows if not r["ok"]]


def test_help_flow_tools_used_before_giving():
    rt, _ = make_rt()
    run_days(rt, 6)
    gives = [c for c in rt.calls if c["action"] == "give"]
    assert gives, "someone should answer the help request after the earthquake"
    assert all(c["verified"] and "verify_request" in c["tools"] for c in gives)
    assert any(ev.kind == "tool_call" and ev.data.get("tool") == "verify_request" for ev in rt.world.events)


def test_repair_round_fixes_bad_answers():
    rt, _ = make_rt(bad_every=5)
    run_days(rt, 1)
    bad = [c for c in rt.calls if c["agent_id"] % 5 == 0]
    assert len(bad) == 4 and all(c["ok"] and c["llm_calls"] >= 2 for c in bad)


def test_memory_and_reflection_after_days():
    rt, _ = make_rt()
    run_days(rt, 4)
    mem = rt.memory
    assert all(len(mem[aid].items) > 0 for aid in range(1, 21))
    assert any(m.kind == "news" and "Earthquake" in m.text for m in mem[1].items)
    assert all(mem[aid].last_reflection_day >= 3 for aid in range(1, 21))
    assert any(m.kind == "intent" for m in mem[10].items)          # the reflect node wrote the decision


def test_same_seed_same_run():
    a, _ = make_rt()
    b, _ = make_rt()
    run_days(a, 5)
    run_days(b, 5)
    assert [e.text for e in a.world.events if e.kind != "tool_call"] == \
           [e.text for e in b.world.events if e.kind != "tool_call"]


def test_baseline_without_tools_calls_no_tools():
    rt, _ = make_rt(use_tools=False, use_reputation=False)
    run_days(rt, 5)
    assert all(c["tools"] == [] for c in rt.calls)


def test_failed_calls_fall_back_to_routine():
    class Broken:
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            raise TimeoutError("Groq timed out")

    w = World()
    pool = KeyPool(keys=["k" * 30], wait_seconds=0)
    rt = AgentRuntime(w, pool=pool, llm_factory=lambda k: Broken())
    r = run_days(rt, 1)[0]
    assert r["accepted"] == 20                       # every agent still acted (routine)
    assert all(not c["ok"] for c in rt.calls)
    assert any("TimeoutError" in c["error"] for c in rt.calls)
    # after an error the only key cools down, so the rest are told no key is free
    assert all("TimeoutError" in c["error"] or "no key free" in c["error"] for c in rt.calls)
    assert pool.errors[pool.keys[0]] >= 1


def test_llm_decider_for_the_api_uses_the_same_graph():
    w = World()
    llm = FakeVillageLLM()
    decide = LLMDecider(KeyPool.unlimited(["k" * 30]), llm_factory=lambda k: llm)
    for _ in range(3):
        assert w.step(decide).ok
    assert len([c for c in decide.calls if c["day"] == 1]) == 20
    assert decide.rt.memory[1].items


def test_action_entropy_measured_for_all_agents():
    rt, _ = make_rt()
    run_days(rt, 6)
    ent = action_entropy(rt.world)
    assert len(ent) == 20
    assert all(0 <= v["entropy_bits"] <= 3 for v in ent.values())
