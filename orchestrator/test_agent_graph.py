
"""
A1: Tests the Multi-Agent LangGraph workflow.
"""

from unittest.mock import patch

from contracts.schemas import Observation, HomeInfo, Action, ActionType

from orchestrator.agent_graph import create_multi_agent_graph


# A1: Create sample observations.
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


# A1: Test the multi-agent graph.
def test_multi_agent_graph():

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

    with patch(
        "orchestrator.supervisor.run_agent"
    ) as mock_agent:

        mock_agent.side_effect = [
            doctor_action,
            nurse_action
        ]

        graph = create_multi_agent_graph()

        result = graph.invoke({
            "observations": observations,
            "actions": []
        })

    assert len(result["actions"]) == 2
    assert result["actions"][0].agent_id == 9
    assert result["actions"][1].agent_id == 10

    print("Multi-Agent LangGraph test successful!")
    
# A1: Test LangGraph with all 20 Mohalla agents.
def test_langgraph_runs_all_20_agents():

    from world.config.economy import ROLES

    # A1: Create observations for all 20 agents.
    observations = []

    for role in ROLES:

        observation = create_observation(
            role["id"],
            role["key"]
        )

        observations.append(observation)

    # A1: Create mock actions for every agent.
    def mock_agent(role_key, observation):

        return Action(
            agent_id=observation.agent_id,
            type=ActionType.SKIP,
            reason="20-agent LangGraph test"
        )

    # A1: Mock agent execution without using Groq API.
    with patch(
        "orchestrator.supervisor.run_agent",
        side_effect=mock_agent
    ) as mock_run:

        graph = create_multi_agent_graph()

        result = graph.invoke({
            "observations": observations,
            "actions": []
        })

    # A1: Verify all 20 agents were executed.
    assert mock_run.call_count == 20
    assert len(result["actions"]) == 20

    # A1: Verify all agent IDs are present.
    assert [
        action.agent_id for action in result["actions"]
    ] == list(range(1, 21))

    print("20-Agent LangGraph integration successful!")

