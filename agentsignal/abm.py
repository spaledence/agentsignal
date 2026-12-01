"""Generate account-based marketing plans for accounts that pass the quality gate.

Usage:
    python -m agentsignal.abm              # all gate-passing accounts without a plan
    python -m agentsignal.abm "Ramp"       # specific accounts
"""
import argparse
import csv
import json
from typing import Optional

import anthropic
from pydantic import BaseModel, Field

from . import db
from .config import MODEL, PRICE_IN, PRICE_OUT, ROOT, load_config

from .research import _client


class Email(BaseModel):
    subject: str
    body: str = Field(description="Under 110 words. Plain text, no fluff.")


class ABMPlan(BaseModel):
    primary_persona: str
    target_titles: list[str]
    why_now: str = Field(description="The specific, sourced trigger for reaching out now")
    messaging_angle: str
    email_sequence: list[Email] = Field(description="Exactly 3 emails: opener, value follow-up, breakup")
    linkedin_connection_note: str = Field(description="Under 300 characters")
    linkedin_followup: str
    content_asset: str = Field(description="One technical content piece this account's buyer would actually read")
    retargeting_audience: bool = Field(description="Include domain in LinkedIn matched-audience list")
    channel_notes: str = Field(description="Where this persona is likely reachable and how to adjust tone")
    evidence_used: list[str] = Field(description="Source URLs the plan relies on")
    risks: list[str] = Field(description="Reasons this account might not buy; objections to prepare for")


def _prompt(cfg, rec, evidence, score) -> str:
    c = cfg["company"]
    persona = cfg["personas"].get(rec.get("primary_persona") or "", {})
    ev = "\n".join(
        f"- [{e['signal']}] {e['claim']} | \"{e['quote']}\" | {e['source_url']} | {e.get('published_date') or 'undated'}"
        for e in evidence if e["verified"]
    )
    return f"""You are the founding growth marketer at {c['name']}. {c['one_liner']}

Write an account-based outreach plan for {rec['company']} ({rec.get('industry') or 'unknown industry'}).

Account summary: {rec['summary']}
Score: {score['score']}/100, tier {score['tier']}.
Suggested primary persona: {rec.get('primary_persona')} — pain: {persona.get('pain', 'n/a')}; angle: {persona.get('angle', 'n/a')}; channel hypothesis: {persona.get('channels_hypothesis', [])}

Verified evidence (the ONLY facts you may reference about this company):
{ev}

Requirements:
- Every email must open with a specific, verifiable fact from the evidence above, not flattery.
- Talk like an engineer talking to an engineer or security lead. No hype words, no "I hope this finds you well".
- If the evidence suggests they built their own solution, address build-vs-buy honestly.
- If evidence is thin for a claim, leave it out."""


def generate(target: str, companies: list[str] | None) -> None:
    cfg = load_config(target)
    rows = db.latest_accounts(target)
    with db.connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS abm_plans (account_id INTEGER PRIMARY KEY, plan_json TEXT, cost_usd REAL)"
        )
        done = {r[0] for r in conn.execute("SELECT account_id FROM abm_plans")}

    audience = []
    for r in rows:
        rec, score = json.loads(r["record_json"]), json.loads(r["score_json"])
        if companies and rec["company"].lower() not in {c.lower() for c in companies}:
            continue
        if not score["passes_quality_gate"]:
            print(f"skip {rec['company']}: quality gate not met")
            continue
        if r["id"] in done and not companies:
            continue
        evidence = json.loads(r["evidence_json"])
        resp = _client().messages.parse(
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "medium"},
            messages=[{"role": "user", "content": _prompt(cfg, rec, evidence, score)}],
            output_format=ABMPlan,
        )
        if resp.stop_reason == "refusal":
            print(f"declined for {rec['company']}")
            continue
        plan: ABMPlan = resp.parsed_output
        cost = resp.usage.input_tokens / 1e6 * PRICE_IN + resp.usage.output_tokens / 1e6 * PRICE_OUT
        with db.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO abm_plans VALUES (?,?,?)",
                (r["id"], plan.model_dump_json(), round(cost, 4)),
            )
        print(f"plan: {rec['company']} (${cost:.3f}) -> {plan.primary_persona}: {plan.email_sequence[0].subject}")
        if plan.retargeting_audience and rec.get("domain"):
            audience.append({"company": rec["company"], "domain": rec["domain"]})

    if audience:
        out = ROOT / "data" / f"{target}_retargeting_audience.csv"
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["company", "domain"])
            w.writeheader()
            w.writerows(audience)
        print(f"retargeting list -> {out}")


def get_plan(account_id: int) -> Optional[dict]:
    with db.connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS abm_plans (account_id INTEGER PRIMARY KEY, plan_json TEXT, cost_usd REAL)"
        )
        r = conn.execute("SELECT plan_json FROM abm_plans WHERE account_id = ?", (account_id,)).fetchone()
    return json.loads(r[0]) if r else None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("companies", nargs="*")
    ap.add_argument("--target", default="mintive")
    a = ap.parse_args()
    generate(a.target, a.companies or None)
