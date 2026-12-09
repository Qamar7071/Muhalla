
"""
A1: Tests agent prompt and observation context generation.
"""

import pytest

from agents.prompts import build_agent_prompt, build_agent_context
from contracts.schemas import Observation, HomeInfo


# A1: Create a sample Doctor observation.
def create_observation(role_key="doctor", needs_decision=True):

    return Observation(
        day=1,
        agent_id=9,
        role_key=role_key,
        cash_cents=5000,
        food_days_left=3,
        wellness=100,
        patience=80,
        money_days_left=10.0,
        home=HomeInfo(
            home_type="apartment",
            weekly_rent_cents=2000
        ),
        next_payday_day=7,
        available_tools=["work", "buy", "eat"],
        needs_decision=needs_decision
    )


# A1: Test successful system prompt generation.
def test_build_agent_prompt():

    prompt = build_agent_prompt("doctor")

    assert isinstance(prompt, str)
    assert "YOUR IDENTITY" in prompt
    assert "Main Goal" in prompt


# A1: Test successful observation context generation.
def test_build_agent_context():

    observation = create_observation()

    context = build_agent_context("doctor", observation)

    assert "TODAY'S OBSERVATION" in context
    assert '"agent_id": 9' in context
    assert "Based only on this observation" in context


# A1: Test invalid agent role.
def test_unknown_agent_role():

    with pytest.raises(ValueError):
        build_agent_prompt("unknown_role")


# A1: Test role mismatch and decision requirement.
def test_agent_context_validation():

    observation = create_observation(role_key="teacher")

    with pytest.raises(ValueError):
        build_agent_context("doctor", observation)

    observation = create_observation(needs_decision=False)

    with pytest.raises(ValueError):
        build_agent_context("doctor", observation)
