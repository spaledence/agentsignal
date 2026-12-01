"""Generate account-based marketing plans for accounts that pass the quality gate.

Usage:
    python -m agentsignal.abm              # all gate-passing accounts without a plan
    python -m agentsignal.abm "Ramp"       # specific accounts
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import tempfile
from typing import Optional

from pydantic import BaseModel, Field

from . import db
from .config import MODEL, PRICE_IN, PRICE_OUT, ROOT, get_active, load_config
from .research import _client, default_backend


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
- Tone: {cfg.get("abm", {}).get("tone") or "plain and specific, peer to peer"}. No hype words, no "I hope this finds you well".
- If the evidence suggests they built their own solution, address build-vs-buy honestly.
- If evidence is thin for a claim, leave it out."""


TABLE = "CREATE TABLE IF NOT EXISTS abm_plans (account_id INTEGER PRIMARY KEY, plan_json TEXT, cost_usd REAL)"


def _via_claude_code(prompt: str) -> tuple[ABMPlan, float]:
    """Headless Claude Code on the Claude subscription. Returns (plan, API-equivalent cost)."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")}
    cmd = [shutil.which("claude"), "-p", prompt, "--output-format", "json", "--no-session-persistence",
           "--model", "opus", "--tools", "", "--json-schema", json.dumps(ABMPlan.model_json_schema())]
    out = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=env, cwd=tempfile.gettempdir(), timeout=600)
    try:
        result = json.loads(out.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Claude Code failed: {(out.stderr or out.stdout)[-500:]}")
    if result.get("is_error") or not result.get("structured_output"):
        raise RuntimeError(f"Claude Code failed: {result.get('result')}")
    return ABMPlan.model_validate(result["structured_output"]), result.get("total_cost_usd") or 0.0


def _via_api(prompt: str) -> tuple[ABMPlan, float]:
    resp = _client().messages.parse(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        messages=[{"role": "user", "content": prompt}],
        output_format=ABMPlan,
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Request declined")
    cost = resp.usage.input_tokens / 1e6 * PRICE_IN + resp.usage.output_tokens / 1e6 * PRICE_OUT
    return resp.parsed_output, cost


def generate_for_row(row, cfg: dict, backend: str | None = None) -> ABMPlan:
    """Generate and save a plan for one account row. Raises if the quality gate isn't met."""
    rec, score = json.loads(row["record_json"]), json.loads(row["score_json"])
    if not score["passes_quality_gate"]:
        raise ValueError(f"{rec['company']}: quality gate not met")
    prompt = _prompt(cfg, rec, json.loads(row["evidence_json"]), score)
    backend = backend or default_backend()
    plan, est_cost = _via_claude_code(prompt) if backend == "claude_code" else _via_api(prompt)
    with db.connect() as conn:
        conn.execute(TABLE)
        conn.execute("INSERT OR REPLACE INTO abm_plans VALUES (?,?,?)",
                     (row["id"], plan.model_dump_json(), round(est_cost, 4)))
    return plan


def export_retargeting(target: str) -> str | None:
    """Write domains of accounts whose plan says to retarget them to a CSV for LinkedIn matched audiences."""
    audience = []
    for r in db.latest_accounts(target):
        plan = get_plan(r["id"])
        rec = json.loads(r["record_json"])
        if plan and plan["retargeting_audience"] and rec.get("domain"):
            audience.append({"company": rec["company"], "domain": rec["domain"]})
    if not audience:
        return None
    out = ROOT / "data" / f"{target}_retargeting_audience.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["company", "domain"])
        w.writeheader()
        w.writerows(audience)
    return str(out)


def get_plan(account_id: int) -> Optional[dict]:
    with db.connect() as conn:
        conn.execute(TABLE)
        r = conn.execute("SELECT plan_json FROM abm_plans WHERE account_id = ?", (account_id,)).fetchone()
    return json.loads(r[0]) if r else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("companies", nargs="*", help="default: every gate-passing account without a plan")
    ap.add_argument("--target", default=get_active() or "mintive", help="profile name (default: the active one)")
    ap.add_argument("--backend", choices=["claude_code", "api"], default=default_backend())
    a = ap.parse_args()
    cfg = load_config(a.target)
    wanted = {c.lower() for c in a.companies}
    for r in db.latest_accounts(a.target):
        rec = json.loads(r["record_json"])
        if wanted and rec["company"].lower() not in wanted:
            continue
        if not wanted and (get_plan(r["id"]) or not json.loads(r["score_json"])["passes_quality_gate"]):
            continue
        try:
            plan = generate_for_row(r, cfg, a.backend)
            print(f"plan: {rec['company']} -> {plan.primary_persona}: {plan.email_sequence[0].subject}", flush=True)
        except (ValueError, RuntimeError) as e:
            print(f"skip: {e}", flush=True)
    out = export_retargeting(a.target)
    if out:
        print(f"retargeting list -> {out}")


if __name__ == "__main__":
    main()
