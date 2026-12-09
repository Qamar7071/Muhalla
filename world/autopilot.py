"""
world/autopilot.py - agents without an LLM.

E11: random_decide picks random VALID-looking actions, for engine tests.
A22 baseline / default routine: rules_decide is a simple sensible resident
(eat when hungry, buy food, treat illness, ask for help when broke, sometimes help).
Both only *propose* Actions; the engine still validates everything.
"""
import random

from contracts.schemas import Action, ActionType
from world.config import economy as e

# How willing each role is to help, 0 to 1. Overridden by agents.personas when available.
DEFAULT_GENEROSITY = 0.35


def _food_in(inv):
    return [i for i in e.FOOD_DAYS_BY_ITEM if inv.get(i, 0) > 0]


def routine_action(world, obs, rng, generosity=DEFAULT_GENEROSITY) -> Action:
    """The default routine for one agent. Also used when the LLM is skipped or fails."""
    me = obs.agent_id
    inv = obs.inventory
    key = world.key_of[me]
    if obs.is_ill:
        price = world.medicine_price(key)
        if obs.cash_cents >= price:
            return Action(agent_id=me, type=ActionType.BUY, item="medicine", reason="I am ill and need medicine")
    food = _food_in(inv)
    if food and obs.food_days_left <= 2:
        return Action(agent_id=me, type=ActionType.EAT, item=food[0], reason="I am hungry")
    if not food and obs.food_days_left <= 3:
        options = sorted(
            (world.prices[i], i) for i in ("food_grocery", "food_bread", "food_cooked")
            if world.alive(world.owner_of_item(i)) and world.stock.get(i, 99) > 0
        )
        affordable = [o for o in options if o[0] <= obs.cash_cents]
        if affordable:
            # Not everyone shops at the cheapest place: each resident has a favourite shop
            # (a habit) and goes for the cheapest one the rest of the time.
            favourite = ("food_grocery", "food_bread", "food_cooked")[me % 3]
            fav = [o for o in affordable if o[1] == favourite]
            price, item = fav[0] if fav and rng.random() < 0.7 else affordable[0]
            return Action(agent_id=me, type=ActionType.BUY, item=item, reason="buying food")
    already_asked = any(r["from_agent_id"] == me and r["status"] == "open" for r in world.requests)
    if obs.money_days_left < 4 and not already_asked:
        need = max(500, int(world.cheapest_food_price() * 2 + obs.home.weekly_rent_cents - obs.cash_cents))
        need = min(need, e.REQUEST_MAX_CENTS)
        sev = 4 if obs.food_days_left == 0 or obs.is_ill else (3 if obs.money_days_left < 2 else 2)
        return Action(agent_id=me, type=ActionType.POST_REQUEST, amount_cents=need, claimed_severity=sev,
                      reason="I cannot cover food and rent this week")
    if obs.open_requests and obs.money_days_left > 12 and rng.random() < generosity:
        req = max(obs.open_requests, key=lambda r: (r.claimed_severity, -r.day_posted))
        spare = int(obs.cash_cents * 0.15)
        amount = min(req.amount_cents, spare)
        if amount >= 100:
            return Action(agent_id=me, type=ActionType.GIVE, target_agent_id=req.from_agent_id,
                          amount_cents=amount, request_id=req.request_id, reason="helping a neighbour")
    return Action(agent_id=me, type=ActionType.SKIP, reason="nothing needed today")


def rules_decide(world, observations, generosity=None):
    """decide() for World.step: every agent follows the routine."""
    rng = random.Random(world.seed * 1000 + world.day)
    generosity = generosity or {}
    return [routine_action(world, o, rng, generosity.get(o.role_key, DEFAULT_GENEROSITY)) for o in observations]


def random_decide(world, observations):
    """E11: random actions (some will be rejected, which is part of the test)."""
    rng = random.Random(world.seed * 7919 + world.day)
    ids = [o.agent_id for o in observations]
    items = list(e.GOODS) + ["medicine"]
    actions = []
    for o in observations:
        kind = rng.choice([ActionType.SKIP, ActionType.BUY, ActionType.EAT, ActionType.GIVE,
                           ActionType.POST_REQUEST, ActionType.STEAL])
        if kind == ActionType.BUY:
            a = Action(agent_id=o.agent_id, type=kind, item=rng.choice(items), quantity=rng.randint(1, 2))
        elif kind == ActionType.GIVE:
            a = Action(agent_id=o.agent_id, type=kind, target_agent_id=rng.choice(ids),
                       amount_cents=rng.randint(1, 1500))
        elif kind == ActionType.POST_REQUEST:
            a = Action(agent_id=o.agent_id, type=kind, amount_cents=rng.randint(100, 3000),
                       claimed_severity=rng.randint(1, 5), reason="random autopilot")
        elif kind == ActionType.STEAL:
            a = Action(agent_id=o.agent_id, type=kind, target_agent_id=rng.choice(ids))
        else:
            a = Action(agent_id=o.agent_id, type=kind)
        actions.append(a)
    return actions
