"""
Runs the day loop: the world engine plus a way of deciding.

Modes (MOHALLA_AGENT_MODE):
  rules   rule-based residents (default; no API key needed)
  random  random autopilot (E11, engine tests)
  llm     the 20 LLM agents through Groq (LangGraph agent subgraph, memory, tools).
          Agents that need no decision (A8) and agents whose LLM call fails use
          the default routine instead.
  llm_no_tools       A22 baseline: the LLM decides without any look-up tools.
  llm_no_reputation  A22 baseline: tools, but no reputation tool and no memory recall tool.
"""
import os

from agents.personas import PERSONA_TRAITS, traits_for
from world.autopilot import random_decide, rules_decide

MODES = ("rules", "random", "llm", "llm_no_tools", "llm_no_reputation")
GENEROSITY = {k: v["generosity"] for k, v in PERSONA_TRAITS.items()}
LLM_WORKERS = int(os.getenv("MOHALLA_LLM_WORKERS", "4"))
PERSONA_VARIANT = os.getenv("MOHALLA_PERSONA_VARIANT", "base")


def make_decider(mode, pool=None, variant=None, llm_factory=None):
    variant = variant or PERSONA_VARIANT
    if mode == "random":
        return random_decide
    if mode == "rules":
        gen = {k: traits_for(k, variant)["generosity"] for k in PERSONA_TRAITS}
        return lambda world, obs: rules_decide(world, obs, gen)
    if mode in ("llm", "llm_no_tools", "llm_no_reputation"):          # A22 baselines
        return LLMDecider(pool, variant=variant, llm_factory=llm_factory,
                          use_tools=mode != "llm_no_tools", use_reputation=mode == "llm")
    raise ValueError(f"unknown mode '{mode}', use one of {MODES}")


class LLMDecider:
    """decide(world, observations) for World.step(): the LangGraph agents decide in parallel.

    It uses the same agent node as the world graph (orchestrator/world_graph.py): each agent
    that must decide runs the agent subgraph with a key from the pool; everyone else, and every
    agent whose call fails, keeps the routine action. Memories are updated at the start of the
    next day from the events the engine logged.
    """

    def __init__(self, pool=None, variant="base", llm_factory=None, use_tools=True, use_reputation=True):
        self.pool = pool
        self.variant = variant
        self.llm_factory = llm_factory
        self.use_tools = use_tools
        self.use_reputation = use_reputation
        self.rt = None

    @property
    def calls(self):
        return self.rt.calls if self.rt else []

    def runtime(self, world):
        from orchestrator.world_graph import AgentRuntime
        if self.rt is None or self.rt.world is not world:
            self.rt = AgentRuntime(world, pool=self.pool, llm_factory=self.llm_factory, variant=self.variant,
                                   use_tools=self.use_tools, use_reputation=self.use_reputation)
            self.pool = self.rt.pool
        return self.rt

    def __call__(self, world, observations):
        from orchestrator.world_graph import DECISION_GRAPH, merge
        rt = self.runtime(world)
        rt.memory.observe_day(world, rt.verified_false)       # what happened since the last call
        rt.verified_false = set()
        rt.memory.reflect_all(world.day, rt.reflect_llm)
        rt.today = observations
        routine = rt.routine(observations)
        need = [o for o in observations if rt.must_decide(o)]
        for o in observations:
            if not rt.must_decide(o):
                world._log("tool_call", f"{world.name(o.role_key)} follows the routine (no decision needed).",
                           o.role_key, tool="routine", skipped_llm=True)
        if not need or len(rt.pool) == 0:
            if need:
                world._log("system", "No Groq key found: LLM agents fall back to the routine.")
            return list(routine.values())
        out = DECISION_GRAPH.invoke({}, config={"configurable": {"rt": rt}, "max_concurrency": LLM_WORKERS,
                                                "recursion_limit": 50})
        rt.calls.extend(out.get("decisions", []))
        rt.pool.reset_day()
        return merge(routine, out.get("proposals", []))


def run(days=7, mode="rules", seed=42, scenario=None, world=None):
    from world.engine import World
    world = world or World(seed=seed)
    if scenario:
        world.load_scenario(scenario)
    decide = make_decider(mode)
    for _ in range(days):
        if world.is_over():
            break
        world.step(decide)
    return world
