"""
Runs the day loop: the world engine plus a way of deciding.

Modes (MOHALLA_AGENT_MODE):
  rules   rule-based residents (default; no API key needed)
  random  random autopilot (E11, engine tests)
  llm     the 20 LLM agents through Groq. Agents that need no decision (A8)
          and agents whose LLM call fails use the default routine instead.
"""
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor

from agents.personas import PERSONA_TRAITS
from contracts.schemas import Action, ActionType
from world.autopilot import random_decide, routine_action, rules_decide

MODES = ("rules", "random", "llm")
GENEROSITY = {k: v["generosity"] for k, v in PERSONA_TRAITS.items()}
LLM_WORKERS = int(os.getenv("MOHALLA_LLM_WORKERS", "4"))


def make_decider(mode, pool=None):
    if mode == "random":
        return random_decide
    if mode == "rules":
        return lambda world, obs: rules_decide(world, obs, GENEROSITY)
    if mode == "llm":
        return LLMDecider(pool)
    raise ValueError(f"unknown mode '{mode}', use one of {MODES}")


class LLMDecider:
    def __init__(self, pool=None):
        from orchestrator.key_pool import KeyPool
        self.pool = pool or KeyPool()
        self.calls = []          # A9: one row per agent decision

    def __call__(self, world, observations):
        rng = random.Random(world.seed * 31 + world.day)
        fallback = {o.agent_id: routine_action(world, o, rng, GENEROSITY.get(o.role_key, 0.3)) for o in observations}
        need = [o for o in observations if o.needs_decision]
        for o in observations:
            if not o.needs_decision:
                world._log("tool_call", f"{world.name(o.role_key)} follows the routine (no decision needed).",
                           o.role_key, tool="routine", skipped_llm=True)
        if not need or len(self.pool) == 0:
            if need:
                world._log("system", "No Groq key found: LLM agents fall back to the routine.")
            return list(fallback.values())
        with ThreadPoolExecutor(max_workers=LLM_WORKERS) as ex:
            results = list(ex.map(lambda o: self._decide_one(world, o), need))
        for o, act in zip(need, results):
            if act is not None:
                fallback[o.agent_id] = act
        return list(fallback.values())

    def _decide_one(self, world, obs):
        from agents.agent_runner import run_agent
        from agents.llm import get_llm
        from agents.tools import build_lookup_tools

        key = self.pool.acquire()
        if key is None:
            world._log("tool_call", f"{world.name(obs.role_key)}: no key free, routine used.", obs.role_key,
                       tool="routine", fallback=True)
            return None

        def on_call(name, args, result):
            world._log("tool_call", f"{world.name(obs.role_key)} looked up {name}{' ' + str(args) if args else ''}.",
                       obs.role_key, tool=name, args=args, result=result[:400], key=self.pool.label(key))

        tools = build_lookup_tools(world, obs.agent_id, on_call)
        obs = obs.model_copy(update={"available_tools": obs.available_tools + [t.name for t in tools]})
        started = time.time()
        try:
            action = run_agent(obs.role_key, obs, tools=tools, llm=get_llm(key))
            ok = action is not None
        except Exception as err:      # rate limit, timeout, bad output
            self.pool.report_error(key)
            action, ok = None, False
            world._log("tool_call", f"{world.name(obs.role_key)}: LLM error ({type(err).__name__}), routine used.",
                       obs.role_key, tool="llm_error", error=str(err)[:300], key=self.pool.label(key))
        seconds = round(time.time() - started, 2)
        self.calls.append({"day": world.day, "agent_id": obs.agent_id, "ok": ok, "seconds": seconds,
                           "key": self.pool.label(key)})
        if action is not None:
            world._log("tool_call", f"{world.name(obs.role_key)} decided: {action.type.value}"
                       f"{' - ' + action.reason if action.reason else ''}", obs.role_key,
                       tool="decide", action=action.type.value, seconds=seconds, key=self.pool.label(key))
        return action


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
