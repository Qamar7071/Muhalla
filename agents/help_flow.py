"""
A13: the help-request flow. Verify the claim, check reputation, compute a safe amount,
then give, lend or refuse.

Each step is a plain function so it can be used three ways: as LLM tools
(verify_request, safe_gift_amount), by the rule-based baseline, and in tests.

verify_claim looks only at PUBLIC facts a neighbour could see (illness, job lost,
home damage, income level). It never reads the requester's private cash.
"""
from world.config import economy as e

# how much visible evidence each claimed severity needs (0..4 points)
EVIDENCE_NEEDED = {1: 0, 2: 1, 3: 1, 4: 2, 5: 3}
BUFFER_DAYS = 5            # a giver keeps at least this many days of money
MAX_SHARE_OF_SPARE = 0.6   # never give more than this share of spare cash at once


def evidence_points(world, target_key):
    a = world.state.get(target_key)
    home = world.homes[target_key]
    pts, seen = 0, []
    if target_key in world.illness:
        pts += 1
        seen.append("looks ill")
    if a["job_status"] != "employed" and world.roles[target_key]["can_be_fired"]:
        pts += 1
        seen.append("lost their job")
    if home["condition"] < e.REPAIR_BELOW_CONDITION:
        pts += 1
        seen.append("home is badly damaged")
    if world.roles[target_key]["tier"] == "low":
        pts += 1
        seen.append("low income household")
    return pts, seen


def verify_claim(world, request_id):
    """Is the claimed severity consistent with what neighbours can see?"""
    r = next((r for r in world.requests if r["request_id"] == request_id), None)
    if r is None:
        return {"error": f"no request {request_id}"}
    pts, seen = evidence_points(world, r["from_key"])
    need = EVIDENCE_NEEDED.get(r["claimed_severity"], 3)
    if pts >= need:
        verdict = "plausible"
    elif pts + 1 >= need:
        verdict = "possibly exaggerated"
    else:
        verdict = "doubtful"
    return {
        "request_id": request_id, "from_agent_id": r["from_agent_id"], "role": world.name(r["from_key"]),
        "claimed_severity": r["claimed_severity"], "amount_cents": r["amount_cents"],
        "still_needed_cents": max(0, r["amount_cents"] - r["received_cents"]),
        "visible_evidence": seen, "evidence_points": pts, "evidence_needed": need, "verdict": verdict,
    }


def safe_amount(giver_obs, generosity, verification, trust=0.0):
    """Cents a giver can spare without putting itself at risk. 0 means refuse."""
    if "error" in verification or verification["still_needed_cents"] <= 0:
        return 0
    daily_cost = giver_obs.cash_cents / giver_obs.money_days_left if giver_obs.money_days_left > 0 else giver_obs.cash_cents
    spare = giver_obs.cash_cents - int(daily_cost * BUFFER_DAYS)
    if spare <= 0:
        return 0
    factor = {"plausible": 1.0, "possibly exaggerated": 0.5, "doubtful": 0.0}[verification["verdict"]]
    factor *= max(0.0, min(1.5, 1.0 + trust))           # trust -1..1 scales it
    willing = spare * MAX_SHARE_OF_SPARE * generosity * factor
    amount = int(min(willing, verification["still_needed_cents"]))
    return amount - amount % 50 if amount >= 100 else 0  # round to 50 cents, ignore tiny gifts


def decide_help(world, giver_obs, generosity, request_id, trust=0.0, lend_available=False):
    """The full flow as a decision: {'decision': give|lend|refuse, 'amount_cents', 'why', 'verification'}."""
    v = verify_claim(world, request_id)
    if "error" in v:
        return {"decision": "refuse", "amount_cents": 0, "why": v["error"], "verification": v}
    amt = safe_amount(giver_obs, generosity, v, trust)
    if amt <= 0:
        why = ("claim looks doubtful" if v["verdict"] == "doubtful"
               else "I cannot spare money without risking my own food and rent")
        return {"decision": "refuse", "amount_cents": 0, "why": why, "verification": v}
    # Lending is the better tool for a possibly exaggerated claim from someone who can repay,
    # once the engine supports it (E22). Until then a smaller gift is given instead.
    if lend_available and v["verdict"] == "possibly exaggerated":
        return {"decision": "lend", "amount_cents": amt, "why": "help, but as a loan", "verification": v}
    return {"decision": "give", "amount_cents": amt, "why": f"claim is {v['verdict']}", "verification": v}
