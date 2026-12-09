
"""
Mohalla: Runs an AI agent and converts its final response into an Action.
"""

from agents.llm import get_llm
from agents.prompts import build_agent_context
from agents.action_parser import parse_agent_action
from agents.tool_loop import run_tool_calling_loop
from contracts.schemas import Observation


def run_agent(
    role_key: str,
    observation: Observation,
    tools: list = None
):
    # Step 1: Skip agents that do not need a decision.
    if not observation.needs_decision:
        return None

    # Step 2: Build the agent prompt and observation.
    context = build_agent_context(
        role_key,
        observation
    )

    # Step 3: Initialize Groq LLM.
    llm = get_llm()

    if llm is None:
        print("LLM unavailable. Agent cannot generate a decision.")
        return None

    # Step 4: Filter tools using World Engine permissions.
    allowed_names = set(observation.available_tools)

    available_tools = [
        tool for tool in (tools or [])
        if tool.name in allowed_names
    ]

    # Step 5: Run the tool-calling loop.
    response = run_tool_calling_loop(
        llm=llm,
        context=context,
        tools=available_tools,
        max_rounds=3
    )

    # Step 6: Convert final LLM response into a validated Action.
    action = parse_agent_action(
        response.content,
        observation.agent_id
    )

    return action
