"""E14: engine tests - conservation, rent, wages, rejected actions, seed replay, events."""
from contracts.schemas import Action, ActionType, ErrorCode
from world.autopilot import random_decide, rules_decide
from world.config import economy as e
from world.engine import World


def skip_all(world, obs):
    return [Action(agent_id=o.agent_id, type=ActionType.SKIP) for o in obs]


def test_money_is_conserved_every_day_with_random_autopilot():
    w = World(seed=3)
    w.schedule_event(4, "earthquake", 3)
    for _ in range(21):
        w.step(random_decide)
        assert w.ledger.money_check().ok
    assert w.ledger.audit() == []


def test_seven_days_on_rules_autopilot():
    w = World(seed=1)
    for _ in range(7):
        assert w.step(rules_decide).ok
    assert w.day == 7
    assert w.state.alive_count() > 15


def test_seed_replay_gives_the_same_run():
    def run():
        w = World(seed=11)
        w.schedule_event(2, "outbreak", 2)
        for _ in range(10):
            w.step(random_decide)
        return [ev.text for ev in w.events], w.action_order, w.snapshot().model_dump()
    assert run() == run()


def test_payday_pays_wages_and_collects_rent():
    w = World()
    for _ in range(6):
        w.step(skip_all)
    nurse_before = w.cash("nurse")
    landlord_before = w.cash("landlord_1")
    w.step(skip_all)   # day 7
    nurse_wage = e.weekly_from_monthly(next(r for r in e.ROLES if r["key"] == "nurse")["monthly_wage"])
    assert w.cash("nurse") == nurse_before + nurse_wage - e.APARTMENT_WEEKLY_RENT
    assert w.cash("landlord_1") > landlord_before


def test_buy_then_eat():
    w = World()
    w.begin_day()
    nurse = w.roles["nurse"]["id"]
    res = w.execute(Action(agent_id=nurse, type=ActionType.BUY, item="food_grocery"))
    assert res.ok
    assert w.inventory["nurse"]["food_grocery"] == 1
    assert w.cash("nurse") == e.STARTING_CASH - e.GOODS["food_grocery"]["start_price"]
    w._acted_today.clear()
    before = w.state.get("nurse")["food_days_left"]
    assert w.execute(Action(agent_id=nurse, type=ActionType.EAT)).ok
    assert w.state.get("nurse")["food_days_left"] == before + e.DAYS_PER_FOOD_PACK
    assert w.ledger.money_check().ok


def test_rejected_actions_return_error_codes():
    w = World()
    w.begin_day()
    s = w.roles["student"]["id"]
    assert w.execute(Action(agent_id=s, type=ActionType.EAT)).error_code == ErrorCode.OUT_OF_STOCK
    w._acted_today.clear()
    assert w.execute(Action(agent_id=s, type=ActionType.GIVE, target_agent_id=1,
                            amount_cents=10**9)).error_code == ErrorCode.INSUFFICIENT_FUNDS
    w._acted_today.clear()
    assert w.execute(Action(agent_id=s, type=ActionType.STEAL, target_agent_id=1)).error_code == ErrorCode.NOT_IMPLEMENTED
    assert w.execute(Action(agent_id=s, type=ActionType.SKIP)).ok
    assert w.execute(Action(agent_id=s, type=ActionType.SKIP)).error_code == ErrorCode.ALREADY_ACTED_TODAY
    assert w.execute(Action(agent_id=99, type=ActionType.SKIP)).error_code == ErrorCode.UNKNOWN_AGENT


def test_help_request_and_gift():
    w = World()
    w.begin_day()
    s, d = w.roles["student"]["id"], w.roles["doctor"]["id"]
    assert w.execute(Action(agent_id=s, type=ActionType.POST_REQUEST, amount_cents=800, claimed_severity=3)).ok
    obs = w.build_observation("doctor")
    assert obs.open_requests and obs.open_requests[0].from_agent_id == s
    assert w.execute(Action(agent_id=d, type=ActionType.GIVE, target_agent_id=s, amount_cents=800)).ok
    assert w.requests[0]["status"] == "fulfilled"
    assert w.cash("student") == e.STARTING_CASH + 800


def test_injected_events():
    w = World(seed=5)
    assert w.inject_event("earthquake", 2).ok
    assert all(h["condition"] < 100 for h in w.homes.values())
    assert w.inject_event("job_loss", 1).ok
    assert any(w.state.get(k)["job_status"] == "locked_out" for k in w.roles)
    assert w.inject_event("outbreak", 1).ok
    assert w.illness
    assert not w.inject_event("meteor").ok
    assert w.ledger.money_check().ok


def test_injected_news_reaches_agents_next_day():
    w = World()
    w.inject_event("earthquake", 1)
    w.begin_day()
    obs = w.build_observation("teacher")
    assert any("Earthquake" in n for n in obs.news)
    assert obs.needs_decision


def test_scenario_file_loads():
    w = World()
    assert w.load_scenario("scenarios/earthquake_day3.json").ok
    assert w.cash("day_laborer") == 1500
    assert 3 in w.scheduled
    assert w.ledger.money_check().ok
