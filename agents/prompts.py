
"""
A1: Builds system prompts and observation context
for Mohalla AI agents.
"""

from agents.personas import AGENT_PERSONAS
from contracts.schemas import Observation


def build_agent_prompt(role_key: str) -> str:

    persona = AGENT_PERSONAS.get(role_key)

    if persona is None:
        raise ValueError(f"Unknown agent role: {role_key}")

    prompt = f"""
You are an AI agent living in Mohalla.

YOUR IDENTITY:
Name: {persona['name']}
Personality: {persona['personality']}
Main Goal: {persona['goal']}

YOUR RESPONSIBILITIES:
1. Understand your daily observation.
2. Consider your personal situation.
3. Check your available tools.
4. Choose one suitable action.
5. Follow your role and personality.

IMPORTANT RULES:
- Use only information from your observation.
- Never invent world information.
- Never use unavailable tools.
- Propose only one action per day.
- Never directly modify the world.
- The World Engine validates and executes actions.
- If no action is needed, choose SKIP.

Return your proposed action in the required structured format.
"""

    return prompt


def build_agent_context(
    role_key: str,
    observation: Observation
) -> str:
    """
    A1: Combines agent identity with its daily observation.
    """

    system_prompt = build_agent_prompt(role_key)

    if observation.role_key != role_key:
        raise ValueError("Agent role does not match observation role.")

    if not observation.needs_decision:
        raise ValueError("This agent does not need an LLM decision today.")

    observation_data = observation.model_dump_json(indent=2)

    context = f"""
{system_prompt}

TODAY'S OBSERVATION:

{observation_data}

Based only on this observation, propose one suitable action.
"""

    return context
