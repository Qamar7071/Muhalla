
"""
A1: Builds system prompts and observation context
for Mohalla AI agents.
"""

from agents.personas import AGENT_PERSONAS, PERSONA_TRAITS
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
Character: {PERSONA_TRAITS.get(role_key, {}).get('tag', 'ordinary')}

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

HOW MONEY AND FOOD WORK:
- Money is in whole cents ($4.00 = 400). food_days_left drops by 1 every day.
- To eat you first BUY food (one action), then EAT it (another day's action).
- Wages and rent are settled automatically on payday.

TOOLS: you may call look-up tools (check_prices, view_help_requests, check_neighbour)
up to 3 rounds before deciding. Before giving money, consider verifying the request.

FINAL ANSWER: reply with ONE JSON object and nothing else. Examples:
{{"type": "buy", "item": "food_grocery", "quantity": 1, "reason": "..."}}
{{"type": "eat", "item": "food_grocery", "reason": "..."}}
{{"type": "give", "target_agent_id": 16, "amount_cents": 500, "request_id": 3, "reason": "..."}}
{{"type": "post_request", "amount_cents": 1500, "claimed_severity": 3, "reason": "..."}}
{{"type": "skip", "reason": "..."}}
Items: food_grocery, food_bread, food_cooked, cake, medicine.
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
