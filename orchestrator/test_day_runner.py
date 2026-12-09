"""LLM day loop with a fake LLM: look-up tool round, final JSON action, engine applies it."""
from unittest.mock import patch

from langchain_core.messages import AIMessage

from contracts.schemas import Action, ActionType
from orchestrator.day_runner import LLMDecider, make_decider
from orchestrator.key_pool import KeyPool
from world.engine import World


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content="", tool_calls=[{"name": "check_neighbour", "args": {"target_agent_id": 16},
                                                      "id": "c1", "type": "tool_call"}])
        return AIMessage(content='```json\n{"type": "give", "target_agent_id": 16, "amount_cents": 500, '
                                 '"reason": "verified: home damaged"}\n```')


def test_llm_decider_runs_tools_and_gives():
    w = World()
    w.inject_event("earthquake", 2)
    w.begin_day()
    w.execute(Action(agent_id=16, type=ActionType.POST_REQUEST, amount_cents=1500, claimed_severity=4))
    w._acted_today.clear()
    decider = LLMDecider(KeyPool(keys=["x" * 40]))
    with patch("agents.llm.get_llm", return_value=FakeLLM()):
        actions = decider(w, [w.build_observation("nurse")])
    assert actions[0].type == ActionType.GIVE and actions[0].target_agent_id == 16
    assert any(ev.kind == "tool_call" and ev.data.get("tool") == "check_neighbour" for ev in w.events)
    res = w.apply_actions(actions)
    assert res[10].ok
    assert w.ledger.money_check().ok


def test_llm_mode_without_keys_falls_back_to_routine():
    w = World()
    decide = LLMDecider(KeyPool(keys=[]))
    r = w.step(decide)
    assert r.ok and r.data["accepted"] == 20


def test_unknown_mode():
    import pytest
    with pytest.raises(ValueError):
        make_decider("telepathy")
