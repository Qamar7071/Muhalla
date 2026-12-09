"""Run Mohalla from the command line (checkpoint A / B).

python scripts/run_sim.py --days 7 --mode rules
python scripts/run_sim.py --days 3 --mode llm --scenario scenarios/earthquake_day3.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.day_runner import MODES, make_decider  # noqa: E402
from world.engine import World  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--mode", choices=MODES, default="rules")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--scenario")
    p.add_argument("--log", help="write the event log as JSON lines here")
    a = p.parse_args()

    world = World(seed=a.seed, max_days=max(a.days, 1))
    if a.scenario:
        world.load_scenario(a.scenario)
    decide = make_decider(a.mode)
    for _ in range(a.days):
        t = time.time()
        r = world.step(decide)
        if not r.ok:
            print(r.message)
            break
        d = r.data
        m = world.metrics[-1]
        print(f"day {d['day']:>2}  alive {d['alive']:>2}  actions {d['accepted']:>2} ok / {d['rejected']} rejected  "
              f"aid ${m.aid_given_cents / 100:>6.2f}  gini {m.gini:.3f}  money {'ok' if d['money_ok'] else 'FAILED'}  "
              f"{time.time() - t:.1f}s")
    if getattr(decide, "calls", None):
        calls = decide.calls
        print(f"LLM calls: {len(calls)}, ok {sum(c['ok'] for c in calls)}, "
              f"avg {sum(c['seconds'] for c in calls) / max(1, len(calls)):.1f}s")
    if world.ending_label:
        print("ending:", world.ending_label)
    if a.log:
        with open(a.log, "w", encoding="utf-8") as f:
            for ev in world.events:
                f.write(json.dumps(ev.model_dump()) + "\n")


if __name__ == "__main__":
    main()
