
"""
Mohalla: Coordinates daily execution of all agents.
"""

from typing import List, Optional

from contracts.schemas import Observation, Action
from agents.agent_runner import run_agent


def run_all_agents(
    observations: List[Observation],
    tools_by_agent: Optional[dict] = None
) -> List[Action]:

    proposed_actions = []
    processed_agent_ids = set()

    # Reject duplicate agent IDs.
    for observation in observations:

        if observation.agent_id in processed_agent_ids:
            raise ValueError(
                f"Duplicate agent ID: {observation.agent_id}"
            )

        processed_agent_ids.add(observation.agent_id)

    # Run each agent independently.
    for observation in observations:

        try:
            if tools_by_agent is None:
                action = run_agent(
                    observation.role_key,
                    observation
                )

            else:
                agent_tools = tools_by_agent.get(
                    observation.agent_id,
                    []
                )

                action = run_agent(
                    observation.role_key,
                    observation,
                    tools=agent_tools
                )

            if action is not None:
                proposed_actions.append(action)

        except Exception as error:

            print(
                f"Agent {observation.agent_id} failed: {error}"
            )

    return proposed_actions
