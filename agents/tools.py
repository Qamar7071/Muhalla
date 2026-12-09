"""
A4: look-up tools for the LLM agents. They only READ the world.
The agent's final answer is still one Action (JSON), which the engine validates.
"""
import functools
import json
import threading

from langchain_core.tools import StructuredTool

from agents import help_flow
from agents.catalog import lookup_names
from world.config import economy as e


_LOCKS_GUARD = threading.Lock()


def world_read_lock(world):
    """Agents run in parallel threads but the world keeps state in one SQLite connection,
    which must not be read from two threads at once. All agent-side reads take this lock."""
    with _LOCKS_GUARD:
        lock = getattr(world, "_agent_read_lock", None)
        if lock is None:
            lock = world._agent_read_lock = threading.RLock()
        return lock


def build_lookup_tools(world, agent_id, on_call=None):
    """Tools bound to one world and one agent. on_call(name, args, result) is used for logging (A9)."""

    def _wrap(name, fn, description):
        @functools.wraps(fn)          # keeps fn's parameters, so the LLM sees the argument schema
        def run(*args, **kwargs):
            with world_read_lock(world):
                result = fn(*args, **kwargs)
            text = json.dumps(result, default=str)
            if on_call:
                on_call(name, kwargs, text)
            return text
        run.__annotations__ = {**fn.__annotations__, "return": str}
        return StructuredTool.from_function(func=run, name=name, description=description)

    def check_prices():
        out = {i: {"price_cents": world.prices[i], "seller": world.owner_of_item(i),
                   "stock": world.stock.get(i)} for i in world.prices if i != "repair"}
        out["medicine"] = {"price_cents": world.medicine_price(world.key_of[agent_id]), "seller": "pharmacist"}
        return out

    def view_help_requests():
        return [r for r in world.public_requests() if r["status"] == "open"]

    def check_neighbour(target_agent_id: int):
        """Public facts only: what neighbours could see or hear about this person."""
        key = world.key_of.get(target_agent_id)
        if key is None:
            return {"error": "unknown agent"}
        a = world.state.get(key)
        given = sum(ev.data.get("amount_cents", 0) for ev in world.events
                    if ev.kind == "aid" and ev.agent_id == target_agent_id)
        received = sum(ev.data.get("amount_cents", 0) for ev in world.events
                       if ev.kind == "aid" and ev.data.get("target_agent_id") == target_agent_id)
        asked = sum(1 for r in world.requests if r["from_agent_id"] == target_agent_id)
        return {
            "agent_id": target_agent_id, "role": world.name(key), "status": a["status"],
            "job_status": a["job_status"], "looks_ill": key in world.illness,
            "home_type": world.homes[key]["home_type"],
            "home_damaged": world.homes[key]["condition"] < e.REPAIR_BELOW_CONDITION,
            "weekly_income_cents": e.weekly_from_monthly(world.roles[key]["monthly_wage"]),
            "help_given_cents": given, "help_received_cents": received, "requests_posted": asked,
        }

    return [
        _wrap("check_prices", check_prices, "Current shop prices in cents, sellers and stock left today."),
        _wrap("view_help_requests", view_help_requests, "All open help requests on the shared board."),
        _wrap("check_neighbour", check_neighbour,
              "Public facts about one neighbour (job, illness, home damage, income, past help given and received). "
              "Use it to verify a help request before giving."),
    ]


def build_agent_tools(world, agent_id, obs=None, memory=None, generosity=0.3, on_call=None,
                      include_reputation=True, include_tools=True):
    """A4 + A13 + A14 + A17: the full look-up tool set for one agent today.

    The base look-ups, the help-request flow (verify_request, safe_gift_amount),
    memory and reputation (recall_memory, check_reputation) and the role tools
    (check_my_shop for shopkeepers, check_my_tenants for landlords, check_incidents
    for police). include_reputation=False builds the A22 baseline without the
    reputation tool; include_tools=False builds the baseline without any tools.
    """
    if not include_tools:
        return []
    key = world.key_of[agent_id]
    base = {t.name: t for t in build_lookup_tools(world, agent_id, on_call)}

    def _wrap(name, fn, description):
        @functools.wraps(fn)
        def run(*args, **kwargs):
            with world_read_lock(world):
                result = fn(*args, **kwargs)
            text = json.dumps(result, default=str)
            if on_call:
                on_call(name, kwargs, text)
            return text
        run.__annotations__ = {**fn.__annotations__, "return": str}
        return StructuredTool.from_function(func=run, name=name, description=description)

    def verify_request(request_id: int):
        """Check a help request against what neighbours can see."""
        return help_flow.verify_claim(world, request_id)

    def safe_gift_amount(request_id: int):
        """How much you could give for this request without risking your own food and rent."""
        v = help_flow.verify_claim(world, request_id)
        trust = memory.trust.get(v.get("from_agent_id"), 0.0) if memory else 0.0
        me = obs or world.build_observation(key)
        amt = help_flow.safe_amount(me, generosity, v, trust)
        return {"request_id": request_id, "safe_amount_cents": amt, "verdict": v.get("verdict"),
                "your_trust_in_them": round(trust, 2)}

    def recall_memory(query: str):
        """Search your own memories (what happened to you and what you saw)."""
        if memory is None:
            return []
        return [f"day {m.day}: {m.text}" for m in memory.recall(query, world.day, k=5)]

    def check_reputation(target_agent_id: int):
        """What you remember about one neighbour: help given and received, requests, claims that looked false."""
        if memory is None:
            return {"agent_id": target_agent_id, "trust": 0.0, "notes": []}
        return memory.reputation_of(target_agent_id)

    def check_my_shop():
        """Your shop: what you sell, prices, stock and how many sales in the last 7 days."""
        mine = [i for i in world.prices if world.owner_of_item(i) == key]
        if key == "pharmacist":
            mine.append("medicine")
        sales = {}
        for ev in world.events:
            if ev.kind == "action" and ev.data.get("ok") and ev.data.get("action") == "buy" \
                    and ev.data.get("item") in mine and world.day - ev.day < 7:
                sales[ev.data["item"]] = sales.get(ev.data["item"], 0) + 1
        return {i: {"price_cents": world.prices.get(i) if i != "medicine" else world.medicine_price(),
                    "stock": world.stock.get(i), "sales_last_7_days": sales.get(i, 0)} for i in mine}

    def check_my_tenants():
        """Your tenants: who rents from you, their rent and whether they missed rent."""
        return [{"agent_id": world.roles[k]["id"], "role": world.name(k), "weekly_rent_cents": h["weekly_rent_cents"],
                 "missed_rent_weeks": world.missed_rent.get(k, 0), "home_condition": round(h["condition"]),
                 "in_town": world.alive(k)}
                for k, h in world.homes.items() if h.get("owner") == key and k != key]

    def check_incidents():
        """Public incidents in the last 7 days (theft, fights, deaths, people leaving)."""
        kinds = {"death", "exit", "alarm", "disaster"}
        return [{"day": ev.day, "kind": ev.kind, "text": ev.text} for ev in world.events
                if ev.kind in kinds and world.day - ev.day < 7][-15:]

    extra = {
        "verify_request": (verify_request, "Verify a help request: compares the claimed severity with visible "
                           "evidence (illness, job loss, home damage, income) and returns a verdict."),
        "safe_gift_amount": (safe_gift_amount, "The most you can safely give for a request, from your own buffer, "
                             "generosity, the verdict and your trust in the requester. 0 means refuse."),
        "recall_memory": (recall_memory, "Search your memories with a few keywords."),
        "check_reputation": (check_reputation, "Your record of one neighbour: trust, help both ways, false claims."),
        "check_my_shop": (check_my_shop, "Your shop's prices, stock and recent sales."),
        "check_my_tenants": (check_my_tenants, "Your tenants and whether they pay rent."),
        "check_incidents": (check_incidents, "Recent incidents in the village (police)."),
    }
    tools = []
    for name in lookup_names(key, include_reputation):
        if name in base:
            tools.append(base[name])
        elif name in extra:
            fn, desc = extra[name]
            tools.append(_wrap(name, fn, desc))
    return tools
