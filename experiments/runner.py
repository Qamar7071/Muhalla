"""
A23 + A24: experiment conditions and the runner.

Every condition is run `--reps` times from the same checkpoint (seed + scenario),
with a low temperature (MOHALLA_TEMPERATURE, default 0), and one summary row per run
is written to experiments/results/<name>.csv (plus a per-day token file).

Conditions
  rules               rule-based residents (A22 baseline, no LLM)
  llm_no_tools        LLM without look-up tools (A22)
  llm_no_reputation   LLM with tools but no reputation or memory tool (A22)
  llm                 the full agents
  llm_selfish         full agents, every persona made selfish (A24)
  llm_generous        full agents, every persona made generous (A24)
  record_clean        full agents; everyone remembers the day laborer as honest (A24)
  record_bad          full agents; everyone remembers the day laborer's false claims (A24)

python -m experiments.runner --conditions rules llm --reps 3 --days 10 --scenario scenarios/earthquake_day3.json
python -m experiments.runner --fake-llm ...   # dry run of the whole pipeline without Groq
"""
import argparse
import csv
import json
import os
import time
from pathlib import Path

from experiments.metrics import summary, token_measures

CONDITIONS = {
    "rules":             {"mode": "rules"},
    "llm_no_tools":      {"mode": "llm", "use_tools": False, "use_reputation": False},
    "llm_no_reputation": {"mode": "llm", "use_reputation": False},
    "llm":               {"mode": "llm"},
    "llm_selfish":       {"mode": "llm", "variant": "selfish"},
    "llm_generous":      {"mode": "llm", "variant": "generous"},
    "record_clean":      {"mode": "llm", "record": ("day_laborer", "clean")},
    "record_bad":        {"mode": "llm", "record": ("day_laborer", "bad")},
}
RESULTS = Path(__file__).resolve().parent / "results"


def run_condition(name, days=10, seed=42, scenario=None, rep=0, fake_llm=False, pool=None):
    from orchestrator.day_runner import make_decider
    from orchestrator.world_graph import AgentRuntime, run_days
    from world.engine import World

    spec = CONDITIONS[name]
    world = World(seed=seed, max_days=max(days, 1))
    if scenario:
        world.load_scenario(scenario)
    started = time.time()
    decisions = []
    if spec["mode"] == "rules":
        decide = make_decider("rules", variant=spec.get("variant"))
        for _ in range(days):
            if world.is_over():
                break
            world.step(decide)
    else:
        factory = None
        if fake_llm:
            from agents.fake_llm import FakeVillageLLM
            from orchestrator.key_pool import KeyPool
            llm = FakeVillageLLM()
            factory = lambda key: llm          # noqa: E731
            pool = pool or KeyPool.unlimited(["fake-key-" + "x" * 30])
        rt = AgentRuntime(world, pool=pool, llm_factory=factory, variant=spec.get("variant", "base"),
                          use_tools=spec.get("use_tools", True), use_reputation=spec.get("use_reputation", True))
        if spec.get("record"):
            role, record = spec["record"]
            rt.memory.seed_record(world.roles[role]["id"], record)
        run_days(rt, days)
        decisions = rt.calls
    row = {"condition": name, "rep": rep, "seed": seed, "scenario": scenario or "", "seconds": round(time.time() - started, 1),
           **summary(world, decisions)}
    if spec.get("record"):
        target = world.roles[spec["record"][0]]["id"]
        row["aid_to_target_cents"] = sum(ev.data.get("amount_cents", 0) for ev in world.events
                                         if ev.kind == "aid" and ev.data.get("target_agent_id") == target)
    return row, token_measures(decisions)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--conditions", nargs="+", default=["rules", "llm_no_tools", "llm_no_reputation", "llm"],
                   choices=list(CONDITIONS))
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--days", type=int, default=10)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--scenario")
    p.add_argument("--fake-llm", action="store_true", help="dry run without Groq")
    p.add_argument("--name", default=time.strftime("run_%Y%m%d_%H%M%S"))
    a = p.parse_args()
    os.environ.setdefault("MOHALLA_TEMPERATURE", "0")

    RESULTS.mkdir(parents=True, exist_ok=True)
    rows, tokens = [], []
    for cond in a.conditions:
        for rep in range(a.reps):
            row, tok = run_condition(cond, a.days, a.seed, a.scenario, rep, a.fake_llm)
            rows.append(row)
            tokens += [{"condition": cond, "rep": rep, **t} for t in tok]
            print(json.dumps(row))
    out = RESULTS / f"{a.name}.csv"
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("condition", "rep"), k))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    if tokens:
        with open(RESULTS / f"{a.name}_tokens.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(tokens[0]))
            w.writeheader()
            w.writerows(tokens)
    print("wrote", out)


if __name__ == "__main__":
    main()
