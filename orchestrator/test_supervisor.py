
"""
A1: Tests Supervisor coordination and failure handling.
"""

from unittest.mock import patch
import pytest

import orchestrator.supervisor as supervisor_module

from contracts.schemas import (
    Observation,
    HomeInfo,
    Action,
    ActionType
)


# A1: Create sample observations for testing.
def create_observation(agent_id, role_key):

    return Observation(
        day=1,
        agent_id=agent_id,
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
        needs_decision=True
    )


# A1: Test Supervisor with multiple agents.
def test_supervisor_runs_multiple_agents():

    observations = [
        create_observation(9, "doctor"),
        create_observation(10, "nurse")
    ]

    doctor_action = Action(
        agent_id=9,
        type=ActionType.SKIP,
        reason="Doctor has no action today"
    )

    nurse_action = Action(
        agent_id=10,
        type=ActionType.WORK,
        reason="Nurse goes to work"
    )

    with patch.object(
        supervisor_module,
        "run_agent"
    ) as mock_agent:

        mock_agent.side_effect = [
            doctor_action,
            nurse_action
        ]

        actions = supervisor_module.run_all_agents(observations)

    assert len(actions) == 2
    assert actions[0].agent_id == 9
    assert actions[1].agent_id == 10
    assert mock_agent.call_count == 2

    print("Supervisor multiple-agent test successful!")


# A1: Test Supervisor with all 20 Mohalla agents.
def test_supervisor_runs_all_20_agents():

    from world.config.economy import ROLES
    from agents.personas import AGENT_PERSONAS

    role_keys = [role["key"] for role in ROLES]

    assert len(role_keys) == 20
    assert all(role in AGENT_PERSONAS for role in role_keys)

    observations = []

    for role in ROLES:
        observations.append(
            create_observation(
                role["id"],
                role["key"]
            )
        )

    def mock_agent(role_key, observation):

        return Action(
            agent_id=observation.agent_id,
            type=ActionType.SKIP,
            reason="Mock agent response"
        )

    with patch.object(
        supervisor_module,
        "run_agent",
        side_effect=mock_agent
    ) as mock_run:

        actions = supervisor_module.run_all_agents(observations)

    assert mock_run.call_count == 20
    assert len(actions) == 20

    successful_ids = [
        action.agent_id for action in actions
    ]

    assert successful_ids == list(range(1, 21))

    print("Supervisor 20-agent test successful!")


# A1: Test that one agent failure does not stop other agents.
def test_supervisor_continues_after_agent_failure():

    observations = [
        create_observation(9, "doctor"),
        create_observation(10, "nurse"),
        create_observation(11, "teacher")
    ]

    def mock_agent(role_key, observation):

        if observation.agent_id == 10:
            raise RuntimeError("Simulated agent failure")

        return Action(
            agent_id=observation.agent_id,
            type=ActionType.SKIP,
            reason="Agent completed successfully"
        )

    with patch.object(
        supervisor_module,
        "run_agent",
        side_effect=mock_agent
    ):

        actions = supervisor_module.run_all_agents(observations)

    assert len(actions) == 2

    successful_ids = [
        action.agent_id for action in actions
    ]

    assert successful_ids == [9, 11]

    print("Supervisor failure handling successful!")
# A1: Test that duplicate agent IDs are rejected.
def test_supervisor_rejects_duplicate_agent_ids():

    observations = [
        create_observation(9, "doctor"),
        create_observation(9, "nurse")
    ]

    with pytest.raises(
        ValueError,
        match="Duplicate agent ID: 9"
    ):
        supervisor_module.run_all_agents(observations)

    print("Duplicate agent ID validation successful!")