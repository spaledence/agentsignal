"""Deterministic scoring. Claude gathers evidence; Python decides the score."""
from datetime import date

from .models import ScoredEvidence, ScoreResult


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    parts = s.strip()[:10].split("-")
    try:
        y = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 6   # unknown month -> mid-year
        d = int(parts[2]) if len(parts) > 2 else 15
        return date(y, m, d)
    except (ValueError, IndexError):
        return None


def score_account(
    evidence: list[ScoredEvidence],
    cfg: dict,
    *,
    is_existing_customer: bool,
    is_competitor: bool,
    employee_estimate: int | None,
    today: date | None = None,
) -> ScoreResult:
    today = today or date.today()
    signals = cfg["signals"]
    gate = cfg["quality_gate"]
    max_age = gate["max_signal_age_days"]

    # Only verified, dated-within-window (or undated) evidence counts.
    negatives = cfg.get("negative_signals", {})
    usable = []
    for e in evidence:
        if not e.verified or e.signal not in (signals | negatives) or e.signal == "recency":
            continue
        d = _parse_date(e.published_date)
        if d and (today - d).days > max_age:
            continue
        usable.append((e, d))

    breakdown = {k: 0 for k in signals} | {k: 0 for k in negatives}
    for e, _ in usable:
        if e.signal in negatives:
            breakdown[e.signal] = -negatives[e.signal]["penalty"]
        else:
            breakdown[e.signal] = signals[e.signal]["weight"]

    dated = [d for e, d in usable if d and e.signal in signals]
    newest = max(dated) if dated else None
    if newest:
        age = (today - newest).days
        w = signals["recency"]["weight"]
        breakdown["recency"] = w if age < 90 else (w // 2 if age < 180 else 0)

    sourced = sum(1 for k, v in breakdown.items() if k in signals and k != "recency" and v > 0)
    score = max(0, sum(breakdown.values()))

    dq = None
    if is_existing_customer:
        dq = "existing customer"
    elif is_competitor:
        dq = "competitor"
    else:
        firmo = cfg.get("icp", {}).get("firmographics", {})
        lo, hi = firmo.get("min_employees"), firmo.get("max_employees")
        if employee_estimate is not None and lo and employee_estimate < lo:
            dq = f"below ICP size ({employee_estimate:,} < {lo:,} employees)"
        elif employee_estimate is not None and hi and employee_estimate > hi:
            dq = f"above ICP size ({employee_estimate:,} > {hi:,} employees)"

    tiers = cfg["tiers"]
    tier = "DQ" if dq else ("A" if score >= tiers["A"] else "B" if score >= tiers["B"] else "C")

    return ScoreResult(
        score=score,
        tier=tier,
        breakdown=breakdown,
        sourced_signals=sourced,
        passes_quality_gate=(not dq) and sourced >= gate["min_sourced_signals_for_outreach"],
        disqualified_reason=dq,
        newest_signal_date=newest.isoformat() if newest else None,
    )
