"""
A4: look-up tools for the LLM agents. They only READ the world.
The agent's final answer is still one Action (JSON), which the engine validates.
"""
import functools
import json

from langchain_core.tools import StructuredTool

from world.config import economy as e


def build_lookup_tools(world, agent_id, on_call=None):
    """Tools bound to one world and one agent. on_call(name, args, result) is used for logging (A9)."""

    def _wrap(name, fn, description):
        @functools.wraps(fn)          # keeps fn's parameters, so the LLM sees the argument schema
        def run(*args, **kwargs):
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
