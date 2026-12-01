"""Discovery: find companies currently showing your buying signals.

Signal-first search: Claude turns each signal into targeted searches (funding news, job boards,
exec-hire announcements, ...), and returns candidate companies with a sourced quote for each hit.
Python then enforces the guardrails, so the model can't talk its way past them:

  - every piece of evidence must cite a URL the search tools actually returned  (no proof -> dropped)
  - evidence must be recent (dated within the window; undated evidence ranks lower)
  - signals must be ones in your profile
  - no companies you've already researched or dismissed, nor customers / competitors
  - size outside your range (with slack for rough estimates) -> dropped
  - at most 3 leads per source page (one listicle can't fill the list)
  - ranked by the weights of DISTINCT verified signals (two signals beat one)

Leads are suggestions only. Full research (agentsignal.research) confirms or rejects them, and
the dashboard tracks how many discovered leads end up Tier A/B.

    python -m agentsignal.discover [--target NAME] [--days 90] [--max 15] [--where "SF Bay Area"]
"""
import argparse
import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field

from . import claude_code, db
from .config import get_active, load_config
from .research import _norm


class LeadEvidence(BaseModel):
    signal: str = Field(description="Signal key from the list given")
    claim: str = Field(description="One sentence: what this shows about the company")
    source_url: str = Field(description="Exact URL of the page where you saw it")
    published_date: Optional[str] = Field(default=None, description="YYYY-MM-DD if shown, else null")
    quote: str = Field(description="Short verbatim quote from that page")


class Lead(BaseModel):
    company: str
    domain: Optional[str] = Field(default=None, description="Primary website domain, null if not sure")
    location: Optional[str] = Field(default=None, description="HQ city if known")
    industry: Optional[str] = None
    employee_estimate: Optional[int] = Field(default=None, description="Rough headcount if known, else null")
    why_now: str = Field(description="One line: why this company is worth a look right now")
    evidence: list[LeadEvidence]


class DiscoveryResult(BaseModel):
    leads: list[Lead]
    queries_tried: list[str] = Field(description="The searches you ran")
    notes: str = Field(description="Which signals were easy or hard to find, and anything the user should know")


SEARCH_HINTS = {
    "recent_funding": "funding news (TechCrunch, Axios Pro Rata, Business Wire, PR Newswire, company blogs)",
    "headcount_growth": "careers pages and job boards with many open roles",
    "new_executive": "'joins as' / 'appointed' / 'welcomes' announcements, press releases, LinkedIn posts",
    "hiring_buyer_team": "job boards: boards.greenhouse.io, jobs.lever.co, jobs.ashbyhq.com, Wellfound",
    "job_post_mentions_problem": "job boards (greenhouse, lever, ashby) searching for the words the buyer would use",
    "platform_migration": "engineering blogs and job posts mentioning a migration",
    "public_pain": "engineering blogs, postmortems, conference talks, leaders' posts",
    "compliance_pressure": "trust pages, SOC 2 / ISO announcements, GRC job posts",
    "ai_initiative": "engineering blogs, AI job posts, enterprise AI rollout announcements",
    "market_expansion": "press about new offices or launches in new countries",
}


def _prompt(cfg: dict, *, days: int, max_leads: int, where: str | None, extra: str | None,
            signals: list[str], exclude: list[str]) -> str:
    c, icp = cfg["company"], cfg.get("icp", {})
    firmo = icp.get("firmographics", {})
    lines = []
    for k in signals:
        s = cfg["signals"][k]
        hint = SEARCH_HINTS.get(k)
        no = "; ".join(s.get("does_not_count", []))
        lines.append(f"- {k}: {s['why']} Examples: {'; '.join(s.get('examples', []))}."
                     + (f" Does NOT count: {no}." if no else "") + (f" Good places to search: {hint}." if hint else ""))
    negatives = "; ".join(f"{k} ({v['why']})" for k, v in cfg.get("negative_signals", {}).items()) or "none"
    size = (f"{firmo.get('min_employees') or 'any'}-{firmo.get('max_employees') or 'any'} employees")
    today = date.today().isoformat()
    return f"""Today is {today}. Find companies that are good prospects for {c['name']} RIGHT NOW, by searching for
public evidence of these buying signals:
{chr(10).join(lines)}

About {c['name']}: {c['one_liner']}
Ideal customer: {size}; industries: {', '.join(firmo.get('industries_priority') or []) or 'any'}.
{f'Location: {where}.' if where else ''}
{f'Also: {extra}' if extra else ''}

How to search (signal first, not company first):
1. For each signal, run 1-3 targeted searches where that signal shows up (see "good places to search").
   Use date words ("2026", "this month", "announces") to get recent results.
2. Collect companies that appear, and read the most promising pages with WebFetch to get exact quotes.
3. For promising companies, a quick extra search for a SECOND signal is worth more than a new weak lead.

Rules:
- Only events from the last {days} days. Skip anything older.
- Every evidence item needs the exact URL you saw it on, the date, and a short verbatim quote. No guessing.
- Skip these companies (already known, customers or competitors): {', '.join(exclude) or 'none'}.
- Skip companies showing these negative signals: {negatives}.
- At least half the leads should be companies a typical reader would NOT already know. Avoid giant
  household-name companies unless the evidence is unusually strong.
- Do not take more than 3 companies from the same listicle or article.
- If you don't know a company's domain or size, leave it null rather than guess.
- Return up to {max_leads} leads, best first. Fewer, well-sourced leads beat many weak ones.

Use up to 20 searches and 8 page fetches."""


def _known(target: str, cfg: dict) -> tuple[set[str], set[str]]:
    """Names and domains to exclude: researched accounts, previous leads, customers, competitors."""
    names, domains = set(), set()
    with db._dconnect() as conn:
        for r in conn.execute("SELECT company, record_json FROM accounts WHERE target = ?", (target,)):
            names.add(r["company"].lower())
            d = json.loads(r["record_json"]).get("domain")
            d and domains.add(d.lower().removeprefix("www."))
        for r in conn.execute("SELECT company, domain FROM leads WHERE target = ?", (target,)):
            names.add(r["company"].lower())
            r["domain"] and domains.add(r["domain"].lower())
    names |= {x.lower() for x in cfg["company"].get("existing_customers") or []}
    names |= {x.lower() for x in cfg.get("icp", {}).get("competitors") or []}
    return names, domains


def _key(name: str) -> str:
    return re.sub(r"\b(inc|llc|ltd|corp|co|technologies|labs|ai|hq)\b|[^a-z0-9]", "", name.lower())


def _age_days(d: str | None) -> int | None:
    try:
        return (date.today() - datetime.fromisoformat(d[:10]).date()).days
    except (TypeError, ValueError):
        return None


def filter_leads(result: DiscoveryResult, seen: set[str], cfg: dict, *, days: int,
                 known_names: set[str], known_domains: set[str]) -> tuple[list[dict], Counter]:
    """Apply the guardrails. Returns (kept leads as dicts with strength, drop-reason counts)."""
    weights = {k: v["weight"] for k, v in cfg["signals"].items() if k != "recency"}
    firmo = cfg.get("icp", {}).get("firmographics", {})
    lo, hi = firmo.get("min_employees"), firmo.get("max_employees")
    dropped: Counter = Counter()
    merged: dict[str, dict] = {}

    for lead in result.leads:
        dom = (lead.domain or "").lower().removeprefix("www.").strip("/") or None
        k = _key(lead.company)
        if lead.company.lower() in known_names or k in {_key(n) for n in known_names} or (dom and dom in known_domains):
            dropped["already known / customer / competitor"] += 1
            continue
        if lead.employee_estimate and ((lo and lead.employee_estimate < lo / 2) or (hi and lead.employee_estimate > hi * 2)):
            dropped["outside your size range"] += 1
            continue
        ev = []
        for e in lead.evidence:
            if e.signal not in weights:
                dropped["evidence: not one of your signals"] += 1
            elif _norm(e.source_url) not in seen:
                dropped["evidence: link not in search results"] += 1
            elif (age := _age_days(e.published_date)) is not None and age > days:
                dropped["evidence: too old"] += 1
            else:
                ev.append({**e.model_dump(), "age_days": age})
        if not ev:
            dropped["lead: no verifiable recent evidence"] += 1
            continue
        slot = merged.setdefault(k, {**lead.model_dump(exclude={"evidence"}), "domain": dom, "evidence": []})
        slot["evidence"] += ev

    # one source page can't supply more than 3 leads
    per_source: Counter = Counter()
    kept = []
    for lead in merged.values():
        srcs = {_norm(e["source_url"]) for e in lead["evidence"]}
        if len(srcs) == 1 and per_source[next(iter(srcs))] >= 3:
            dropped["more than 3 leads from one page"] += 1
            continue
        for s in srcs:
            per_source[s] += 1
        signals = sorted({e["signal"] for e in lead["evidence"]})
        dated = [e["age_days"] for e in lead["evidence"] if e["age_days"] is not None]
        strength = sum(weights[s] for s in signals) + (5 if dated and min(dated) <= 30 else 0) \
            - (5 if not dated else 0)
        kept.append({**lead, "signals": signals, "strength": strength,
                     "newest_days": min(dated) if dated else None})
    kept.sort(key=lambda x: (-len(x["signals"]), -x["strength"]))
    return kept, dropped


def discover(target: str, cfg: dict, *, days: int = 90, max_leads: int = 15, where: str | None = None,
             extra: str | None = None, signals: list[str] | None = None, progress=None) -> dict:
    signals = [s for s in (signals or cfg["signals"]) if s in cfg["signals"] and s != "recency"]
    known_names, known_domains = _known(target, cfg)
    seen: set[str] = set()
    t0 = datetime.now(timezone.utc)
    result, final, uses = claude_code.run_structured(
        _prompt(cfg, days=days, max_leads=max_leads, where=where, extra=extra, signals=signals,
                exclude=sorted(known_names)[:150]),
        DiscoveryResult, tools=["WebSearch", "WebFetch"], progress=progress, timeout=1200, seen_urls=seen)
    kept, dropped = filter_leads(result, seen, cfg, days=days, known_names=known_names, known_domains=known_domains)
    stats = {
        "searches": sum(1 for u in uses if u["name"] == "WebSearch"),
        "fetches": sum(1 for u in uses if u["name"] == "WebFetch"),
        "raw_leads": len(result.leads), "kept": len(kept), "dropped": dict(dropped),
        "seconds": round((datetime.now(timezone.utc) - t0).total_seconds()),
        "est_api_cost_usd": round(final.get("total_cost_usd") or 0, 3),
        "notes": result.notes, "queries": result.queries_tried,
    }
    params = {"days": days, "max_leads": max_leads, "where": where, "extra": extra, "signals": signals}
    run_id = db.save_discovery(target, params, stats, kept)
    return {"run_id": run_id, "leads": kept, "stats": stats}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default=get_active() or "mintive")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--max", type=int, default=15)
    ap.add_argument("--where")
    ap.add_argument("--extra")
    a = ap.parse_args()
    out = discover(a.target, load_config(a.target), days=a.days, max_leads=a.max, where=a.where,
                   extra=a.extra, progress=lambda s: print("  ..", s, flush=True))
    for l in out["leads"]:
        print(f"{l['strength']:>3}  {l['company']:<28} {', '.join(l['signals']):<50} {l['why_now']}")
    print(json.dumps({k: v for k, v in out["stats"].items() if k not in ("queries", "notes")}, indent=1))
