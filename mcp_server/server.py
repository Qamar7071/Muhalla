"""
A5: the Mohalla MCP server, with role-based and state-based tool lists.

Two ways to use it:

1. One server per agent (in process): build_agent_server(session, agent_id) registers
   ONLY the tools that agent has: the base look-ups, its role tools (check_my_shop for
   shopkeepers, check_my_tenants for landlords, check_incidents for police), its
   observation, the list of actions it is offered today, and propose_action.

2. One town server over stdio, for an external MCP client (Claude Desktop, an IDE, a
   LangGraph MCP adapter):

       python -m mcp_server.server --seed 42

   Every tool takes agent_id. list_my_tools(agent_id) returns that agent's role- and
   state-based list, and any other tool answers tool_not_available for that agent.
   next_day applies the proposals (everyone else follows the routine) and runs the day.

Agents never change the world directly: propose_action only queues a proposal, and
the engine validates and commits it when the day runs.
"""
import argparse
import json
import random

from agents.catalog import lookup_names, offered_actions
from agents.memory import MemoryBank
from agents.personas import traits_for
from agents.tools import build_agent_tools
from contracts.schemas import Action
from world.autopilot import routine_action

try:                                    # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                     # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server


class TownSession:
    """A world, its memories and today's queued proposals."""

    def __init__(self, world=None, seed=42, scenario=None):
        from world.engine import World
        self.world = world or World(seed=seed)
        if scenario:
            self.world.load_scenario(scenario)
        self.memory = MemoryBank(self.world)
        self.proposals = {}             # agent_id -> Action
        self._started = False

    def ensure_day(self):
        """Open day 1 the first time anyone looks, so observations are for a live day."""
        if not self._started:
            self.world.begin_day()
            self._started = True

    def observation(self, agent_id):
        self.ensure_day()
        return self.world.build_observation(self.world.key_of[agent_id])

    def tools_for(self, agent_id):
        obs = self.observation(agent_id)
        key = self.world.key_of[agent_id]
        return build_agent_tools(self.world, agent_id, obs=obs, memory=self.memory[agent_id],
                                 generosity=traits_for(key)["generosity"])

    def tool_names(self, agent_id):
        key = self.world.key_of[agent_id]
        return ["my_observation", "list_my_actions", "propose_action"] + lookup_names(key)

    def propose(self, agent_id, action_json):
        obs = self.observation(agent_id)
        try:
            data = json.loads(action_json) if isinstance(action_json, str) else dict(action_json)
            data["agent_id"] = agent_id
            act = Action.model_validate(data)
        except Exception as err:
            return {"ok": False, "error_code": "invalid_argument", "message": str(err)[:300]}
        offered = offered_actions(obs.role_key, obs)
        if act.type.value not in offered:
            return {"ok": False, "error_code": "tool_not_available",
                    "message": f"'{act.type.value}' is not offered today; offered: {offered}"}
        self.proposals[agent_id] = act
        return {"ok": True, "message": f"proposal queued: {act.type.value}. The engine applies it at next_day."}

    def next_day(self):
        self.ensure_day()
        w = self.world
        rng = random.Random(w.seed * 31 + w.day)
        actions = {o.agent_id: routine_action(w, o, rng, traits_for(o.role_key)["generosity"])
                   for o in w.observations()}
        actions.update(self.proposals)
        results = w.apply_actions(list(actions.values()))
        end = w.end_day()
        self.memory.observe_day(w)
        self.memory.reflect_all(w.day)
        self.proposals = {}
        summary = {"day": w.day, "accepted": sum(r.ok for r in results.values()),
                   "rejected": sum(not r.ok for r in results.values()), "alive": end.data["alive"],
                   "money_ok": end.data["money_ok"], "ending": w.ending_label}
        if not w.is_over():
            w.begin_day()
        return summary


def _dump(x):
    return x.model_dump(mode="json") if hasattr(x, "model_dump") else x


def build_agent_server(session: TownSession, agent_id: int):
    """One agent's MCP server: only the tools this agent has (role- and state-based)."""
    key = session.world.key_of[agent_id]
    server = _Server(name=f"mohalla-{key}", instructions=f"Tools for the {session.world.name(key)} of Mohalla.")

    def my_observation() -> dict:
        """Everything you can see today: your own state, news, open help requests."""
        return _dump(session.observation(agent_id))

    def list_my_actions() -> list:
        """The actions you are offered today (role, state and engine permitting)."""
        obs = session.observation(agent_id)
        return offered_actions(obs.role_key, obs)

    def propose_action(action_json: str) -> dict:
        """Propose today's ONE action as JSON, e.g. {"type": "buy", "item": "food_grocery"}."""
        return session.propose(agent_id, action_json)

    server.add_tool(my_observation, name="my_observation", description=my_observation.__doc__)
    server.add_tool(list_my_actions, name="list_my_actions", description=list_my_actions.__doc__)
    server.add_tool(propose_action, name="propose_action", description=propose_action.__doc__)
    for t in session.tools_for(agent_id):
        server.add_tool(t.func, name=t.name, description=t.description)
    return server


def build_town_server(session: TownSession):
    """The stdio server: every tool takes agent_id and checks that agent's own tool list."""
    server = _Server(name="mohalla", instructions="Mohalla village: 20 agents. Call list_my_tools(agent_id) first.")
    w = session.world

    def _guard(agent_id, tool):
        if agent_id not in w.key_of:
            return {"ok": False, "error_code": "unknown_agent", "message": f"no agent {agent_id}"}
        if tool not in session.tool_names(agent_id):
            return {"ok": False, "error_code": "tool_not_available",
                    "message": f"{tool} is not one of agent {agent_id}'s tools"}
        return None

    def _lookup(agent_id, tool, **args):
        bad = _guard(agent_id, tool)
        if bad:
            return bad
        t = next(t for t in session.tools_for(agent_id) if t.name == tool)
        return json.loads(t.invoke(args))

    def list_my_tools(agent_id: int) -> list:
        """The tools this agent may use today (role-based and state-based)."""
        return _guard(agent_id, "my_observation") or session.tool_names(agent_id)

    def my_observation(agent_id: int) -> dict:
        """The agent's observation for today."""
        return _guard(agent_id, "my_observation") or _dump(session.observation(agent_id))

    def list_my_actions(agent_id: int) -> list:
        """The actions this agent is offered today."""
        bad = _guard(agent_id, "list_my_actions")
        if bad:
            return bad
        obs = session.observation(agent_id)
        return offered_actions(obs.role_key, obs)

    def propose_action(agent_id: int, action_json: str) -> dict:
        """Queue this agent's one action for today as JSON."""
        return _guard(agent_id, "propose_action") or session.propose(agent_id, action_json)

    def check_prices(agent_id: int) -> dict:
        """Shop prices, sellers and stock."""
        return _lookup(agent_id, "check_prices")

    def view_help_requests(agent_id: int) -> list:
        """Open help requests."""
        return _lookup(agent_id, "view_help_requests")

    def check_neighbour(agent_id: int, target_agent_id: int) -> dict:
        """Public facts about one neighbour."""
        return _lookup(agent_id, "check_neighbour", target_agent_id=target_agent_id)

    def check_reputation(agent_id: int, target_agent_id: int) -> dict:
        """The agent's own record of one neighbour."""
        return _lookup(agent_id, "check_reputation", target_agent_id=target_agent_id)

    def verify_request(agent_id: int, request_id: int) -> dict:
        """Compare a help request's claim with visible evidence."""
        return _lookup(agent_id, "verify_request", request_id=request_id)

    def safe_gift_amount(agent_id: int, request_id: int) -> dict:
        """How much the agent can safely give for a request."""
        return _lookup(agent_id, "safe_gift_amount", request_id=request_id)

    def recall_memory(agent_id: int, query: str) -> list:
        """Search the agent's memories."""
        return _lookup(agent_id, "recall_memory", query=query)

    def check_my_shop(agent_id: int) -> dict:
        """Shopkeepers only: prices, stock and recent sales."""
        return _lookup(agent_id, "check_my_shop")

    def check_my_tenants(agent_id: int) -> list:
        """Landlords only: tenants and rent."""
        return _lookup(agent_id, "check_my_tenants")

    def check_incidents(agent_id: int) -> list:
        """Police only: recent incidents."""
        return _lookup(agent_id, "check_incidents")

    def next_day() -> dict:
        """Run the day: queued proposals plus the routine for everyone else."""
        return session.next_day()

    def town_state() -> dict:
        """The public town snapshot."""
        return _dump(w.snapshot())

    for fn in (list_my_tools, my_observation, list_my_actions, propose_action, check_prices, view_help_requests,
               check_neighbour, check_reputation, verify_request, safe_gift_amount, recall_memory, check_my_shop,
               check_my_tenants, check_incidents, next_day, town_state):
        server.add_tool(fn, name=fn.__name__, description=fn.__doc__)
    return server


def main():
    p = argparse.ArgumentParser(description="Mohalla MCP server (stdio)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--scenario")
    a = p.parse_args()
    build_town_server(TownSession(seed=a.seed, scenario=a.scenario)).run()


if __name__ == "__main__":
    main()
