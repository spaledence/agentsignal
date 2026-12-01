"""Draft a target config for ANY company: research the company, then write its ICP,
buying signals, weights, personas and exclusions as a config/<slug>.yaml.

Usage:
    python -m agentsignal.configgen "Koah" --url https://koahlabs.com
    python -m agentsignal.configgen "Acme" --url https://acme.com --context job_description.txt
"""
import argparse
import re
from typing import Optional

import yaml
from pydantic import BaseModel, Field

from . import claude_code
from .config import CONFIG_DIR, EXAMPLES_DIR, ROOT


class NamedSignal(BaseModel):
    key: str = Field(description="snake_case identifier, e.g. 'hiring_ml_platform'")
    weight: int = Field(description="Relative importance; weights are normalized to sum to 100 with recency")
    why: str = Field(description="Why this signal predicts the target account needs the product")
    examples: list[str] = Field(description="Concrete, publicly findable forms of this evidence")
    does_not_count: list[str] = Field(description="Look-alikes that should NOT count (prevents false positives)")


class NamedNegativeSignal(BaseModel):
    key: str
    penalty: int = Field(description="Points subtracted, typically 10-25")
    why: str
    examples: list[str]
    does_not_count: list[str]


class NamedPersona(BaseModel):
    key: str
    titles: list[str]
    pain: str
    angle: str
    channels_hypothesis: list[str] = Field(description="Where this buyer actually spends time")


class GeneratedConfig(BaseModel):
    company_name: str
    one_liner: str = Field(description="What the company sells and to whom, in 1-2 plain sentences")
    existing_customers: list[str] = Field(description="Publicly named customers (used as exclusions)")
    competitor_description: str = Field(description="What a competitor of this company sells")
    likely_competitors: list[str] = Field(description="Named competitors found (for the human to confirm)")
    min_employees: Optional[int] = Field(description="Smallest viable account, or null for no floor")
    max_employees: Optional[int] = Field(description="Largest typical account, or null for no ceiling")
    industries_priority: list[str]
    hard_disqualifiers: list[str]
    signals: list[NamedSignal] = Field(description="4-6 positive buying signals, observable on the public web")
    negative_signals: list[NamedNegativeSignal] = Field(description="0-2 signals that reduce fit")
    recency_weight: int = Field(description="Points for fresh evidence, typically 10")
    personas: list[NamedPersona] = Field(description="2-4 buyer personas")
    where_to_look: str = Field(description="Which public sources best reveal these signals for this market")
    abm_tone: str = Field(description="Who is talking to whom, e.g. 'a developer talking to an indie app founder'")
    reasoning: str = Field(description="Short explanation of the ICP choices and what is assumption vs. evidence")
    sources: list[str] = Field(description="URLs used to build this config")


def _prompt(name: str, url: str | None, context: str | None) -> str:
    example = (EXAMPLES_DIR / "mintive.yaml").read_text(encoding="utf-8")
    return f"""You are setting up an account-research engine for {name}{f' ({url})' if url else ''}.
The engine will later research prospective CUSTOMERS of {name} on the public web, score them using the
signals you define, and draft outreach. Your job: define who {name} should sell to and what public
evidence shows a company needs {name}'s product right now.

1. Research {name}: read its website (product, pricing, docs, customers/case studies, blog) and recent
   news. Use WebSearch and WebFetch. Identify what it sells, to whom, the buyer, named customers, and
   competitors.
2. Define the ICP and 4-6 buying signals. Every signal must be something a researcher could find on
   the public web (job posts, eng blogs, GitHub, app stores, Product Hunt, docs, pricing pages, news,
   social posts). Prefer signals of an active, current need over generic traits like "uses AI" or
   "raised funding". Give each signal "does_not_count" rules for common false positives.
3. Add 0-2 negative signals (e.g. they built it in-house, they use a direct competitor).
4. Define 2-4 buyer personas with where they actually show up.

{f'Extra context from the user (e.g. a job description at {name}):{chr(10)}{context}{chr(10)}' if context else ''}
For reference, here is a finished config for a DIFFERENT company. Match its depth and specificity,
not its content:
<example_config>
{example}
</example_config>

Mark clearly in "reasoning" which choices are backed by sources and which are assumptions."""


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def to_yaml_dict(g: GeneratedConfig) -> dict:
    pos_total = sum(max(s.weight, 0) for s in g.signals) or 1
    budget = 100 - g.recency_weight
    signals = {}
    for s in g.signals:
        signals[s.key] = {"weight": round(max(s.weight, 0) * budget / pos_total), "why": s.why,
                          "examples": s.examples, "does_not_count": s.does_not_count}
    signals["recency"] = {"weight": g.recency_weight, "why": "Fresh signals = active project = better timing.",
                          "rule": "full points if strongest signal is < 90 days old, half if < 180 days, else 0"}
    return {
        "company": {"name": g.company_name, "one_liner": g.one_liner,
                    "existing_customers": g.existing_customers,
                    "competitor_description": g.competitor_description},
        "research": {"where_to_look": g.where_to_look},
        "abm": {"tone": g.abm_tone},
        "icp": {"firmographics": {"min_employees": g.min_employees, "max_employees": g.max_employees,
                                  "industries_priority": g.industries_priority},
                "competitors": [],
                "hard_disqualifiers": g.hard_disqualifiers},
        "signals": signals,
        "negative_signals": {n.key: {"penalty": n.penalty, "why": n.why, "examples": n.examples,
                                     "does_not_count": n.does_not_count} for n in g.negative_signals},
        "tiers": {"A": 70, "B": 45},
        "quality_gate": {"min_sourced_signals_for_outreach": 2, "max_signal_age_days": 365,
                         "stale_signal_age_days": 730},
        "personas": {p.key: {"titles": p.titles, "pain": p.pain, "angle": p.angle,
                             "channels_hypothesis": p.channels_hypothesis} for p in g.personas},
    }


def generate(name: str, url: str | None = None, context: str | None = None, progress=None) -> tuple[str, str]:
    """Returns (slug, yaml_text). Does not save; the caller reviews first."""
    g, _, _ = claude_code.run_structured(_prompt(name, url, context), GeneratedConfig,
                                         tools=["WebSearch", "WebFetch"], progress=progress)
    header = (f"# AgentSignal target config: {g.company_name}\n"
              f"# DRAFTED BY CLAUDE. Review before trusting the scores.\n"
              f"# Possible competitors to confirm (add to icp.competitors): {', '.join(g.likely_competitors) or 'none found'}\n"
              f"# Reasoning: {' '.join(g.reasoning.split())}\n"
              f"# Sources: {' '.join(g.sources)}\n\n")
    body = yaml.safe_dump(to_yaml_dict(g), sort_keys=False, allow_unicode=True, width=100)
    return slugify(g.company_name), header + body


def save(slug: str, yaml_text: str) -> str:
    yaml.safe_load(yaml_text)  # refuse to save invalid YAML
    CONFIG_DIR.mkdir(exist_ok=True)
    path = CONFIG_DIR / f"{slug}.yaml"
    path.write_text(yaml_text, encoding="utf-8")
    return str(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--url")
    ap.add_argument("--context", help="path to a text file, e.g. a job description")
    ap.add_argument("--force", action="store_true", help="overwrite an existing config")
    a = ap.parse_args()
    ctx = open(a.context, encoding="utf-8").read() if a.context else None
    slug, text = generate(a.name, a.url, ctx, progress=lambda s: print("  ..", s, flush=True))
    if (CONFIG_DIR / f"{slug}.yaml").exists() and not a.force:
        raise SystemExit(f"config/{slug}.yaml exists; use --force to overwrite")
    print(f"saved -> {save(slug, text)}")
