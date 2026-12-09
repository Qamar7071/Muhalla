"""Run Mohalla from the command line (checkpoints A, B and D).

python scripts/run_sim.py --days 7 --mode rules
python scripts/run_sim.py --days 3 --mode llm                       # checkpoint B: needs Groq keys in .env
python scripts/run_sim.py --days 6 --mode llm --scenario scenarios/earthquake_day3.json   # checkpoint D
python scripts/run_sim.py --days 3 --mode llm --fake-llm            # dry run of the LLM pipeline, no key

LLM modes run through the LangGraph world graph (orchestrator/world_graph.py). Every agent
decision is written to logs/<name>_calls.csv (agent, action, tools used, tokens, seconds, key)
and the per-day totals (calls, tokens, seconds) are printed and written to logs/<name>_days.csv.
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orchestrator.day_runner import MODES, make_decider  # noqa: E402
from world.engine import World  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--mode", choices=MODES, default="rules")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--scenario")
    p.add_argument("--variant", default="base", choices=["base", "selfish", "generous"])
    p.add_argument("--fake-llm", action="store_true", help="use the built-in fake model (no Groq)")
    p.add_argument("--log", help="write the event log as JSON lines here")
    p.add_argument("--name", default=None, help="file name prefix in logs/")
    a = p.parse_args()

    world = World(seed=a.seed, max_days=max(a.days, 1))
    if a.scenario:
        world.load_scenario(a.scenario)

    def report(d):
        m = world.metrics[-1]
        extra = ""
        if "llm_decisions" in d:
            day_calls = [c for c in rt.calls if c["day"] == d["day"]]
            tok = sum(c["tokens_in"] + c["tokens_out"] for c in day_calls)
            extra = (f"  llm {len(day_calls):>2} decisions, {sum(c['llm_calls'] for c in day_calls):>3} calls, "
                     f"{tok:>6} tokens, {sum(c['seconds'] for c in day_calls):>5.1f}s")
        print(f"day {d['day']:>2}  alive {d['alive']:>2}  actions {d['accepted']:>2} ok / {d['rejected']} rejected  "
              f"aid ${m.aid_given_cents / 100:>6.2f}  gini {m.gini:.3f}  money {'ok' if d['money_ok'] else 'FAILED'}"
              + extra)

    rt = None
    if a.mode.startswith("llm"):
        from orchestrator.key_pool import KeyPool
        from orchestrator.world_graph import AgentRuntime, run_days
        factory, pool = None, None
        if a.fake_llm:
            from agents.fake_llm import FakeVillageLLM
            llm = FakeVillageLLM()
            factory, pool = (lambda key: llm), KeyPool.unlimited(["fake-key-" + "x" * 30])
        rt = AgentRuntime(world, pool=pool, llm_factory=factory, variant=a.variant,
                          use_tools=a.mode != "llm_no_tools", use_reputation=a.mode == "llm")
        if len(rt.pool) == 0:
            print("No GROQ_API_KEY_1..4 in .env: every agent will use the routine. Use --fake-llm for a dry run.")
        run_days(rt, a.days, on_day=report)
        print("key pool:", json.dumps(rt.pool.stats()))
        write_logs(rt, a.name or f"{a.mode}_seed{a.seed}{'_fake' if a.fake_llm else ''}")
    else:
        decide = make_decider(a.mode, variant=a.variant)
        for _ in range(a.days):
            r = world.step(decide)
            if not r.ok:
                print(r.message)
                break
            report(r.data)
    if world.ending_label:
        print("ending:", world.ending_label)
    if a.log:
        with open(a.log, "w", encoding="utf-8") as f:
            for ev in world.events:
                f.write(json.dumps(ev.model_dump()) + "\n")


def write_logs(rt, name):
    from experiments.metrics import token_measures
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    cols = ["day", "agent_id", "role", "ok", "action", "tools", "llm_calls", "tokens_in", "tokens_out",
            "tokens_estimated", "seconds", "key", "error"]
    with open(logs / f"{name}_calls.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for c in rt.calls:
            w.writerow({**c, "tools": " ".join(c.get("tools", []))})
    days = token_measures(rt.calls)
    if days:
        with open(logs / f"{name}_days.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(days[0]))
            w.writeheader()
            w.writerows(days)
    total = sum(c["tokens_in"] + c["tokens_out"] for c in rt.calls)
    print(f"LLM: {len(rt.calls)} decisions, {sum(c['llm_calls'] for c in rt.calls)} calls, {total} tokens, "
          f"{sum(1 for c in rt.calls if c['ok'])} ok. Logs: logs/{name}_calls.csv, logs/{name}_days.csv")


if __name__ == "__main__":
    t = time.time()
    main()
    print(f"done in {time.time() - t:.1f}s")
