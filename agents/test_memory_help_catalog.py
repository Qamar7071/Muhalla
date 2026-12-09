from agents.catalog import offered_actions, state_gate, role_actions, needs_wakeup, lookup_names
from agents.help_flow import decide_help, safe_amount, verify_claim
from agents.memory import AgentMemory, MemoryBank
from agents.personas import AGENT_PERSONAS, PERSONA_PROFILES, PERSONA_TRAITS, traits_for
from agents.prompts import build_agent_prompt
from contracts.schemas import Action, ActionType, HomeInfo, Observation
from world.engine import World


def obs(role="nurse", patience=80, tools=None, news=(), requests=()):
    return Observation(day=3, agent_id=10, role_key=role, cash_cents=8000, food_days_left=4, wellness=90,
                       patience=patience, money_days_left=12.0, home=HomeInfo(home_type="apartment"),
                       next_payday_day=7, news=list(news), open_requests=list(requests),
                       available_tools=tools or ["buy", "eat", "give", "post_request", "skip"])


# ---------------------------------------------------------------- personas
def test_every_agent_has_a_full_profile_and_traits():
    assert set(PERSONA_PROFILES) == set(AGENT_PERSONAS) == set(PERSONA_TRAITS)
    for k, p in PERSONA_PROFILES.items():
        assert {"backstory", "values", "money", "neighbours", "under_stress", "voice"} <= set(p)
        assert {"generosity", "honesty", "risk"} <= set(PERSONA_TRAITS[k])


def test_variants_override_generosity():
    assert traits_for("nurse", "selfish")["generosity"] < 0.1
    assert traits_for("landlord_1", "generous")["generosity"] > 0.8
    assert traits_for("nurse")["generosity"] == PERSONA_TRAITS["nurse"]["generosity"]


def test_prompt_shows_only_offered_actions():
    p = build_agent_prompt("nurse", ["buy", "skip"], tool_names=["check_prices"])
    assert "- buy:" in p and "- skip:" in p and "- give:" not in p
    assert "Backstory" in p and "check_prices" in p


# ---------------------------------------------------------------- catalog
def test_engine_decides_what_is_offered():
    assert "steal" not in offered_actions("day_laborer", obs("day_laborer", patience=5))   # engine lacks it
    assert offered_actions("nurse", obs()) == ["buy", "eat", "give", "post_request", "skip"]


def test_violence_gate_and_police_wakeup():
    acts = role_actions("day_laborer")
    assert "steal" not in state_gate("day_laborer", obs(patience=50), acts)
    assert "steal" in state_gate("day_laborer", obs(patience=20), acts)
    assert "attack" not in state_gate("day_laborer", obs(patience=20), acts)
    assert {"steal", "attack", "kill"} <= state_gate("day_laborer", obs(patience=2), acts)
    assert "investigate" not in state_gate("police_officer", obs("police_officer"), role_actions("police_officer"))
    o = obs("police_officer", news=["Someone stole from the grocery."])
    assert "investigate" in state_gate("police_officer", o, role_actions("police_officer"))
    assert needs_wakeup("police_officer", o) and not needs_wakeup("nurse", o)


def test_role_tools():
    assert "set_price" in role_actions("bakery_owner") and "set_price" not in role_actions("nurse")
    assert "evict" in role_actions("landlord_2")
    assert "check_my_shop" in lookup_names("pharmacist")
    assert "check_reputation" not in lookup_names("nurse", include_reputation=False)


# ---------------------------------------------------------------- help flow
def _world_with_request(severity):
    w = World()
    w.begin_day()
    w.execute(Action(agent_id=16, type=ActionType.POST_REQUEST, amount_cents=2000, claimed_severity=severity))
    return w


def test_verify_claim_uses_visible_evidence():
    w = _world_with_request(5)
    assert verify_claim(w, 1)["verdict"] in ("possibly exaggerated", "doubtful")    # low income only
    w.inject_event("earthquake", 3)
    w.inject_event("job_loss", 3)
    v = verify_claim(w, 1)
    assert v["evidence_points"] >= 1 and "low income household" in v["visible_evidence"]
    assert verify_claim(w, 99) == {"error": "no request 99"}


def test_safe_amount_keeps_a_buffer_and_scales():
    w = _world_with_request(2)
    v = verify_claim(w, 1)
    rich = obs()
    poor = rich.model_copy(update={"cash_cents": 500, "money_days_left": 2.0})
    assert safe_amount(poor, 0.9, v) == 0
    generous, stingy = safe_amount(rich, 0.9, v), safe_amount(rich, 0.1, v)
    assert generous > stingy
    assert safe_amount(rich, 0.9, v, trust=-1.0) == 0
    assert decide_help(w, rich, 0.9, 1)["decision"] == "give"


# ---------------------------------------------------------------- memory
def test_recall_prefers_relevant_and_recent():
    m = AgentMemory(10, "Nurse")
    m.add(1, "news", "The well dried up", 0.3)
    m.add(5, "aid_received", "#3 gave me $5.00 for medicine", 0.8, about=3)
    m.add(5, "news", "Prices went up at the bakery", 0.3)
    top = m.recall("medicine help", today=5, k=1)
    assert top[0].about == 3


def test_reflection_writes_beliefs():
    m = AgentMemory(10)
    for d in (1, 2):
        m.add(d, "aid_received", "#3 gave me money", 0.8, about=3)
    beliefs = m.reflect(3)
    assert beliefs and "#3 helped me 2" in beliefs[0]
    assert m.beliefs and any(i.kind == "reflection" for i in m.items)


def test_bank_tracks_trust_and_records():
    w = World()
    bank = MemoryBank(w)
    w.begin_day()
    w.execute(Action(agent_id=10, type=ActionType.GIVE, target_agent_id=16, amount_cents=300))
    bank.observe_day(w)
    assert bank[16].trust[10] > 0
    assert bank[16].reputation_of(10)["times_they_helped_me"] == 1
    bank.seed_record(16, "bad")
    assert bank[1].trust[16] < -0.5 and bank[1].reputation_of(16)["claims_that_looked_false"] == 3
