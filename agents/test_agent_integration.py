
"""
A1: Tests complete agent-to-action integration using a mock response.
"""

from unittest.mock import patch
from langchain_core.messages import AIMessage

from agents.agent_runner import run_agent
from contracts.schemas import Observation, HomeInfo


# A1: Create sample Doctor observation.
def create_observation():
    return Observation(
        day=1,
        agent_id=9,
        role_key="doctor",
        cash_cents=5000,
        inventory={},
        food_days_left=3,
        wellness=100,
        patience=80,
        money_days_left=10.0,
        is_ill=False,
        job_status="employed",
        home=HomeInfo(
            home_type="apartment",
            weekly_rent_cents=2000
        ),
        next_payday_day=7,
        news=[],
        what_changed=[],
        open_requests=[],
        offers_to_me=[],
        available_tools=["work", "buy", "eat"],
        needs_decision=True
    )


# A1: Test complete agent-to-action integration.
def test_agent_integration_with_mock_llm():

    observation = create_observation()

    mock_response = AIMessage(
        content='{"type": "skip", "reason": "No action needed"}'
    )

    with patch("agents.agent_runner.get_llm") as mock_get_llm:
        mock_llm = mock_get_llm.return_value
        mock_llm.invoke.return_value = mock_response

        action = run_agent("doctor", observation)

    assert action is not None
    assert action.agent_id == 9
    assert action.type.value == "skip"
    assert action.reason == "No action needed"

    mock_llm.invoke.assert_called_once()
