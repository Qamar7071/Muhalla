
"""
A1: Tests the agent runner without a Groq API key.
"""

from unittest.mock import patch

from agents.agent_runner import run_agent
from contracts.schemas import Observation, HomeInfo


# A1: Create a sample Doctor observation.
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
        needs_decision=False
    )


# A1: Test that an agent with no decision needed skips LLM.
def test_agent_runner_skips_llm_when_no_decision_needed():

    observation = create_observation()

    with patch("agents.agent_runner.get_llm") as mock_llm:
        result = run_agent("doctor", observation)

    assert result is None
    mock_llm.assert_not_called()
