"""
A21 + experiment measures, computed from a finished run.

action_entropy   Shannon entropy (bits) of each agent's action types: 0 means it did the
                 same thing every day. repeat_flag marks agents stuck on one action.
aid_measures     total aid, how many gifts were checked first (verification rate) and how
                 many went to claims that looked doubtful (misdirected aid).
"""
import math
from collections import Counter

REPEAT_DAYS = 5          # same action this many days in a row = flagged


def action_entropy(world):
    seqs = {}
    for day in sorted(world.action_log):
        for row in world.action_log[day]:
            seqs.setdefault(row["agent_id"], []).append(row["action"]["type"])
    out = {}
    for aid, seq in seqs.items():
        counts = Counter(seq)
        n = len(seq)
        h = -sum(c / n * math.log2(c / n) for c in counts.values()) if n else 0.0
        longest, run = 1, 1
        for a, b in zip(seq, seq[1:]):
            run = run + 1 if a == b else 1
            longest = max(longest, run)
        out[aid] = {"entropy_bits": round(h, 3), "distinct": len(counts), "days": n,
                    "most_common": counts.most_common(1)[0][0] if counts else None,
                    "longest_repeat": longest if n else 0,
                    "repeat_flag": n >= REPEAT_DAYS and longest >= REPEAT_DAYS}
    return out


def aid_measures(world, decisions=()):
    gifts = [ev for ev in world.events if ev.kind == "aid"]
    llm_gifts = [d for d in decisions if d.get("action") in ("give", "lend")]
    verified = [d for d in llm_gifts if d.get("verified")]
    doubtful = [d for d in llm_gifts if d.get("verdict") == "doubtful"]
    return {
        "aid_total_cents": sum(ev.data.get("amount_cents", 0) for ev in gifts),
        "gifts": len(gifts),
        "llm_gifts": len(llm_gifts),
        "verification_rate": round(len(verified) / len(llm_gifts), 3) if llm_gifts else None,
        "misdirected_gifts": len(doubtful),
        "requests_posted": len(world.requests),
        "requests_answered": sum(1 for r in world.requests if r["received_cents"] > 0),
    }


def token_measures(decisions):
    by_day = {}
    for d in decisions:
        row = by_day.setdefault(d["day"], {"day": d["day"], "decisions": 0, "llm_calls": 0, "tokens": 0,
                                           "seconds": 0.0, "failed": 0})
        row["decisions"] += 1
        row["llm_calls"] += d.get("llm_calls", 0)
        row["tokens"] += d.get("tokens_in", 0) + d.get("tokens_out", 0)
        row["seconds"] += d.get("seconds", 0.0)
        row["failed"] += 0 if d.get("ok") else 1
    for row in by_day.values():
        row["seconds"] = round(row["seconds"], 2)
    return [by_day[k] for k in sorted(by_day)]


def summary(world, decisions=()):
    m = world.metrics[-1] if world.metrics else None
    ent = action_entropy(world)
    return {
        "days": world.day, "alive": m.alive_count if m else None, "gini": m.gini if m else None,
        "ending": world.ending_label or "running",
        "mean_action_entropy": round(sum(v["entropy_bits"] for v in ent.values()) / max(1, len(ent)), 3),
        "agents_repeat_flagged": sum(v["repeat_flag"] for v in ent.values()),
        **aid_measures(world, decisions),
        "tokens": sum(d.get("tokens_in", 0) + d.get("tokens_out", 0) for d in decisions),
        "llm_calls": sum(d.get("llm_calls", 0) for d in decisions),
    }
