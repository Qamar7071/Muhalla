import asyncio
import json

from mcp_server.server import TownSession, build_agent_server, build_town_server


def _text(result):
    return " ".join(getattr(c, "text", "") for c in result.content)


def test_each_agent_server_has_only_its_tools():
    s = TownSession()

    async def names(aid):
        return {t.name for t in await build_agent_server(s, aid).list_tools()}

    shop, landlord, police, nurse = (asyncio.run(names(a)) for a in (1, 6, 8, 10))
    assert "check_my_shop" in shop and "check_my_shop" not in nurse
    assert "check_my_tenants" in landlord and "check_my_tenants" not in shop
    assert "check_incidents" in police
    assert {"my_observation", "propose_action", "verify_request", "check_reputation"} <= nurse


def test_town_server_guards_and_runs_a_day():
    s = TownSession()
    srv = build_town_server(s)

    async def go():
        denied = _text(await srv.call_tool("check_my_shop", {"agent_id": 10}))
        ok = _text(await srv.call_tool("propose_action", {"agent_id": 10, "action_json": json.dumps(
            {"type": "buy", "item": "food_bread"})}))
        bad = _text(await srv.call_tool("propose_action", {"agent_id": 10, "action_json": json.dumps(
            {"type": "evict", "property_id": 1})}))
        day = _text(await srv.call_tool("next_day", {}))
        return denied, ok, bad, day

    denied, ok, bad, day = asyncio.run(go())
    assert "tool_not_available" in denied
    assert '"ok": true' in ok
    assert "tool_not_available" in bad
    assert json.loads(day)["money_ok"] is True
    assert any(e.kind == "action" and e.agent_id == 10 and e.data.get("action") == "buy" for e in s.world.events)
