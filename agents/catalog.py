"""
A15, A17, A18, A19: which actions and look-up tools each agent is offered.

Two filters decide what an agent sees today:
  1. the agent side (this file): role (shopkeeper, landlord, police) and state
     (patience below the violence thresholds, an incident in the news for police);
  2. the engine side: Observation.available_tools, which only lists what the engine
     can really run. Anything the engine does not offer yet is never shown, so an
     agent is never tempted into a NOT_IMPLEMENTED action. When the environment
     side adds an action (E17 repair, E22 lend, E24 theft ...) it appears here by itself.
"""
from contracts.schemas import ActionType

SHOPKEEPERS = {"grocery_owner", "bakery_owner", "hardware_owner", "pharmacist", "tea_stall_owner"}
LANDLORDS = {"landlord_1", "landlord_2"}
POLICE = {"police_officer"}

# A19: violence unlocks only when patience is low. PLACEHOLDER thresholds, tuned with E27/E34.
STEAL_BELOW_PATIENCE = 30
ATTACK_BELOW_PATIENCE = 15
KILL_BELOW_PATIENCE = 5
INCIDENT_WORDS = ("stole", "theft", "robbed", "attack", "fight", "killed", "missing")

# A15: what each action needs, shown in the prompt with one example. Only offered actions are shown.
ACTION_SPECS = {
    "skip":          ('{"type": "skip", "reason": "..."}', "do nothing today"),
    "work":          ('{"type": "work", "reason": "..."}', "go to work"),
    "buy":           ('{"type": "buy", "item": "food_grocery", "quantity": 1, "reason": "..."}', "buy from a shop"),
    "eat":           ('{"type": "eat", "item": "food_grocery", "reason": "..."}', "eat food you own"),
    "repair":        ('{"type": "repair", "item": "home", "reason": "..."}', "pay the hardware shop to repair your home"),
    "give":          ('{"type": "give", "target_agent_id": 16, "amount_cents": 500, "request_id": 3, "reason": "..."}',
                      "give money as a gift"),
    "lend":          ('{"type": "lend", "target_agent_id": 16, "amount_cents": 500, "due_day": 14, "reason": "..."}',
                      "lend money that must be repaid"),
    "repay":         ('{"type": "repay", "target_agent_id": 3, "amount_cents": 500, "reason": "..."}', "repay a loan"),
    "post_request":  ('{"type": "post_request", "amount_cents": 1500, "claimed_severity": 3, "reason": "..."}',
                      "ask the village for help (severity 1-5 is your claim)"),
    "make_offer":    ('{"type": "make_offer", "request_id": 3, "offer_kind": "loan", "amount_cents": 500, "reason": "..."}',
                      "answer a help request with a gift or loan offer"),
    "buy_property":  ('{"type": "buy_property", "property_id": 21, "price_cents": 50000, "reason": "..."}', "buy property"),
    "sell_property": ('{"type": "sell_property", "property_id": 21, "price_cents": 50000, "reason": "..."}', "sell property"),
    "set_rent":      ('{"type": "set_rent", "property_id": 1, "price_cents": 2500, "reason": "..."}', "change a tenant's weekly rent"),
    "evict":         ('{"type": "evict", "property_id": 1, "reason": "..."}', "evict a tenant"),
    "set_price":     ('{"type": "set_price", "item": "food_bread", "price_cents": 450, "reason": "..."}', "change your shop price"),
    "steal":         ('{"type": "steal", "target_agent_id": 6, "item": "cash", "reason": "..."}', "steal (risky, can be caught)"),
    "attack":        ('{"type": "attack", "target_agent_id": 6, "reason": "..."}', "attack someone"),
    "kill":          ('{"type": "kill", "target_agent_id": 6, "reason": "..."}', "kill someone"),
    "investigate":   ('{"type": "investigate", "target_agent_id": 16, "reason": "..."}', "investigate an incident"),
    "arrest":        ('{"type": "arrest", "target_agent_id": 16, "reason": "..."}', "arrest a suspect"),
}
assert set(ACTION_SPECS) == {a.value for a in ActionType}


def role_actions(role_key):
    """A17/A18: actions a role may ever use."""
    acts = {"skip", "work", "buy", "eat", "repair", "give", "lend", "repay", "post_request", "make_offer",
            "buy_property", "sell_property", "steal", "attack", "kill"}
    if role_key in SHOPKEEPERS:
        acts.add("set_price")
    if role_key in LANDLORDS:
        acts |= {"set_rent", "evict"}
    if role_key in POLICE:
        acts |= {"investigate", "arrest"}
    return acts


def incident_today(obs):
    text = " ".join(obs.news + obs.what_changed).lower()
    return any(w in text for w in INCIDENT_WORDS)


def state_gate(role_key, obs, acts):
    """A19 violence gate and A18 police wake-up: remove what today's state does not allow."""
    acts = set(acts)
    if obs.patience >= STEAL_BELOW_PATIENCE:
        acts.discard("steal")
    if obs.patience >= ATTACK_BELOW_PATIENCE:
        acts.discard("attack")
    if obs.patience >= KILL_BELOW_PATIENCE:
        acts.discard("kill")
    if role_key in POLICE and not incident_today(obs):
        acts -= {"investigate", "arrest"}
    if not obs.open_requests:
        acts.discard("make_offer")
    return acts


def offered_actions(role_key, obs):
    """The actions shown to this agent today: role ∩ state gate ∩ what the engine runs."""
    acts = state_gate(role_key, obs, role_actions(role_key))
    engine = set(obs.available_tools)
    return sorted(a for a in acts if a in engine) or ["skip"]


def needs_wakeup(role_key, obs):
    """A18: police must decide on incident days even when nothing else changed."""
    return role_key in POLICE and incident_today(obs)


# Look-up tools by role (A17). Everyone gets the base set; roles add their own.
BASE_LOOKUPS = ["check_prices", "view_help_requests", "check_neighbour", "check_reputation",
                "verify_request", "safe_gift_amount", "recall_memory"]
ROLE_LOOKUPS = {
    **{k: ["check_my_shop"] for k in SHOPKEEPERS},
    **{k: ["check_my_tenants"] for k in LANDLORDS},
    "police_officer": ["check_incidents"],
}


def lookup_names(role_key, include_reputation=True):
    names = BASE_LOOKUPS + ROLE_LOOKUPS.get(role_key, [])
    if not include_reputation:
        names = [n for n in names if n not in ("check_reputation", "recall_memory")]
    return names
