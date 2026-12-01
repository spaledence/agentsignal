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
    company: str = "",
    domain: str | None = None,
    today: date | None = None,
) -> ScoreResult:
    """is_competitor is the MODEL's flag: it only raises a review warning. Disqualification as a
    competitor comes from the human-curated icp.competitors list in the config."""
    today = today or date.today()
    signals = cfg["signals"]
    gate = cfg["quality_gate"]
    max_age = gate["max_signal_age_days"]
    stale_age = gate.get("stale_signal_age_days", max_age)

    # Verified evidence only. Credit decays with age: full within max_age (or undated),
    # half until stale_age, then nothing. Each signal takes its best-credited evidence.
    negatives = cfg.get("negative_signals", {})
    usable = []
    for e in evidence:
        if not e.verified or e.signal not in (signals | negatives) or e.signal == "recency":
            continue
        d = _parse_date(e.published_date)
        age = (today - d).days if d else None
        credit = 1.0 if age is None or age <= max_age else 0.5 if age <= stale_age else 0.0
        if credit:
            usable.append((e, d, credit))

    breakdown = {k: 0 for k in signals} | {k: 0 for k in negatives}
    for e, _, credit in usable:
        if e.signal in negatives:
            breakdown[e.signal] = min(breakdown[e.signal], -round(negatives[e.signal]["penalty"] * credit))
        else:
            breakdown[e.signal] = max(breakdown[e.signal], round(signals[e.signal]["weight"] * credit))

    dated = [d for e, d, _ in usable if d and e.signal in signals]
    newest = max(dated) if dated else None
    if newest:
        age = (today - newest).days
        w = signals["recency"]["weight"]
        breakdown["recency"] = w if age < 90 else (w // 2 if age < 180 else 0)

    sourced = sum(1 for k, v in breakdown.items() if k in signals and k != "recency" and v > 0)
    score = max(0, sum(breakdown.values()))

    names = {company.lower(), (domain or "").lower().split(".")[0]} - {""}
    listed = [c for c in cfg.get("icp", {}).get("competitors", []) or [] if c.lower() in names
              or any(c.lower() in n or n in c.lower() for n in names)]

    dq = None
    if is_existing_customer:
        dq = "existing customer"
    elif listed:
        dq = f"competitor ({listed[0]})"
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
        # Outreach needs enough independent evidence AND a score worth acting on (tier B or better).
        passes_quality_gate=(not dq) and sourced >= gate["min_sourced_signals_for_outreach"]
        and score >= tiers["B"],
        disqualified_reason=dq,
        possible_competitor=is_competitor and not listed,
        newest_signal_date=newest.isoformat() if newest else None,
    )
