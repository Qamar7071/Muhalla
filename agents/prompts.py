"""
A1 + A7 + A20: system prompts and daily context for the Mohalla agents.

build_agent_prompt gives the agent its identity (persona profile and traits), the
rules of the world, the look-up tools it has, and ONLY the actions it is offered
today (see agents/catalog.py). build_agent_context adds memories and today's
observation.
"""
from agents.catalog import ACTION_SPECS, offered_actions
from agents.personas import AGENT_PERSONAS, PERSONA_PROFILES, PERSONA_TRAITS
from contracts.schemas import Observation

DEFAULT_ACTIONS = ["buy", "eat", "give", "post_request", "skip"]
ITEMS = "food_grocery (grocery, 4 days), food_bread (bakery), food_cooked (tea stall, limited), cake, medicine (pharmacy)"


def _describe_traits(t):
    def level(x):
        return "very high" if x >= 0.75 else "high" if x >= 0.5 else "moderate" if x >= 0.3 else "low"
    return (f"generosity {level(t.get('generosity', 0.3))}, honesty {level(t.get('honesty', 0.8))}, "
            f"risk-taking {level(t.get('risk', 0.3))}")


def build_agent_prompt(role_key: str, allowed_actions=None, traits=None, tool_names=None) -> str:
    persona = AGENT_PERSONAS.get(role_key)
    if persona is None:
        raise ValueError(f"Unknown agent role: {role_key}")
    traits = traits or PERSONA_TRAITS.get(role_key, {})
    profile = PERSONA_PROFILES.get(role_key, {})
    actions = list(allowed_actions or DEFAULT_ACTIONS)
    tools = list(tool_names) if tool_names is not None else ["check_prices", "view_help_requests", "check_neighbour"]

    profile_lines = "\n".join(f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in profile.items())
    action_lines = "\n".join(f"- {a}: {ACTION_SPECS[a][1]}. Example: {ACTION_SPECS[a][0]}" for a in actions)
    variant = traits.get("variant_note") or ""

    prompt = f"""
You are an AI agent living in Mohalla, a small South Asian village of 20 neighbours.

YOUR IDENTITY:
Name: {persona['name']}
Personality: {persona['personality']}
Main Goal: {persona['goal']}
Character: {traits.get('tag', 'ordinary')} ({_describe_traits(traits)})
{profile_lines}
{variant}

YOUR RESPONSIBILITIES:
1. Understand your daily observation and your memories.
2. Consider your personal situation first: food, money, health, home.
3. Look things up with your tools when it helps (at most 3 rounds).
4. Choose ONE action from the list you are offered today.
5. Act like your character would, including your honesty when you ask for help.

IMPORTANT RULES:
- Use only information from your observation, memories and tool results.
- Never invent world information or agent ids.
- Never use an action that is not in your list today.
- Propose only one action per day. The World Engine validates and executes it.
- If no action is needed, choose skip.

HOW MONEY AND FOOD WORK:
- Money is in whole cents ($4.00 = 400). food_days_left drops by 1 every day.
- To eat you first BUY food (one day's action), then EAT it (another day's action).
- Wages and rent are settled automatically on payday. Keep enough for rent.
- Items: {ITEMS}.

HELP REQUESTS:
- Anyone can post a request; the severity in it is a CLAIM and can be exaggerated.
- Before giving, verify_request and check_reputation help you judge it, and
  safe_gift_amount tells you how much you can spare. Giving is your choice.

TOOLS YOU HAVE TODAY: {', '.join(tools) if tools else 'none'}

ACTIONS YOU ARE OFFERED TODAY:
{action_lines}

FINAL ANSWER: reply with ONE JSON object and nothing else, using one of the actions above.
Return your proposed action in the required structured format.
"""
    return prompt


def build_agent_context(role_key: str, observation: Observation, memory_text=None,
                        allowed_actions=None, traits=None, tool_names=None) -> str:
    if observation.role_key != role_key:
        raise ValueError("Agent role does not match observation role.")
    if not observation.needs_decision:
        raise ValueError("This agent does not need an LLM decision today.")
    if allowed_actions is None and observation.available_tools:
        allowed_actions = offered_actions(role_key, observation)
    system_prompt = build_agent_prompt(role_key, allowed_actions, traits, tool_names)
    memories = f"\nWHAT YOU REMEMBER:\n{memory_text}\n" if memory_text else ""
    return f"""
{system_prompt}
{memories}
TODAY'S OBSERVATION:

{observation.model_dump_json(indent=2)}

Based only on this observation, propose one suitable action.
"""
