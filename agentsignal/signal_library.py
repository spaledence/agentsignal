"""Library of common B2B / SaaS buying signals, plus helpers to turn a picked list into config.

Each signal is written so a researcher can verify it on the public web (job posts, press,
eng blogs, LinkedIn, filings), with "does not count" rules that keep the scoring honest.
"""
import re

# kind: "positive" adds points, "negative" subtracts. weight: positives = relative importance 1-10;
# negatives = penalty in points.
LIBRARY: dict[str, dict] = {
    # ---- Money & growth ----
    "recent_funding": {
        "label": "Raised a round recently", "category": "Money & growth", "kind": "positive", "weight": 6,
        "why": "New capital gets spent on tools and headcount within 6-12 months; budgets are open.",
        "examples": ["press release or Crunchbase/TechCrunch post announcing a Seed-Series D round",
                     "founder LinkedIn post announcing the raise"],
        "does_not_count": ["rounds older than 18 months", "rumored or unconfirmed raises"],
    },
    "headcount_growth": {
        "label": "Hiring fast / headcount growth", "category": "Money & growth", "kind": "positive", "weight": 5,
        "why": "Fast-growing teams outgrow spreadsheets and homegrown tools; new hires need tooling.",
        "examples": ["10+ open roles on the careers page", "public statement about doubling the team",
                     "LinkedIn headcount growth called out in press"],
        "does_not_count": ["a single evergreen job post"],
    },
    "ipo_or_enterprise_readiness": {
        "label": "Preparing for IPO / going upmarket", "category": "Money & growth", "kind": "positive", "weight": 5,
        "why": "IPO prep and enterprise deals force investment in controls, security, finance and reporting.",
        "examples": ["hiring a public-company CFO, SOX or internal audit roles",
                     "hiring enterprise AEs, launching SSO/SCIM or an enterprise plan"],
        "does_not_count": ["analyst speculation about an IPO"],
    },
    "ma_activity": {
        "label": "Acquired a company / merged", "category": "Money & growth", "kind": "positive", "weight": 4,
        "why": "Integrating an acquisition means consolidating systems, data and teams.",
        "examples": ["announced acquisition in the last 12 months"],
        "does_not_count": ["the company itself being acquired (see negative signals)"],
    },
    # ---- People ----
    "new_executive": {
        "label": "New leader in the buying function", "category": "People", "kind": "positive", "weight": 8,
        "why": "New execs re-evaluate the stack in their first 90-180 days and have a mandate to change things.",
        "examples": ["new VP/Head/C-level announced on LinkedIn or in press in the buyer's function"],
        "does_not_count": ["leaders in unrelated functions", "promotions with no change of mandate"],
    },
    "hiring_buyer_team": {
        "label": "Hiring in the team that buys from you", "category": "People", "kind": "positive", "weight": 7,
        "why": "Open roles in the buying team show budget and an active initiative.",
        "examples": ["job posts for the persona that would own your product",
                     "first hire in a new function (e.g. first RevOps, data or security hire)"],
        "does_not_count": ["roles in unrelated teams"],
    },
    "job_post_mentions_problem": {
        "label": "Job posts describe the problem you solve", "category": "People", "kind": "positive", "weight": 8,
        "why": "A job post that names the pain (or your category) is the company telling you what it's working on.",
        "examples": ["job description says they will 'build', 'migrate', 'scale' or 'own' the thing you sell",
                     "job post lists your product category or a competitor as a required skill"],
        "does_not_count": ["generic boilerplate that only mentions the category in passing"],
    },
    # ---- Tech & product ----
    "complementary_tech": {
        "label": "Uses a tool you integrate with", "category": "Tech & product", "kind": "positive", "weight": 5,
        "why": "Companies on a complementary stack are easier to sell to and faster to onboard.",
        "examples": ["job posts, eng blog or integrations page naming a tool you integrate with"],
        "does_not_count": ["a single engineer's personal project"],
    },
    "uses_legacy_or_competitor": {
        "label": "Uses a legacy tool you replace", "category": "Tech & product", "kind": "positive", "weight": 5,
        "why": "Displacement deals: they already have the budget line and know the problem.",
        "examples": ["job posts or case studies naming an older or competing tool in your category"],
        "does_not_count": ["a recent (under 12 months) multi-year commitment to that tool"],
    },
    "platform_migration": {
        "label": "Migrating platforms (cloud, data, CRM)", "category": "Tech & product", "kind": "positive", "weight": 6,
        "why": "Migrations reopen every adjacent tooling decision.",
        "examples": ["eng blog or job post about moving to a new cloud, warehouse, CRM or ERP"],
        "does_not_count": ["migrations completed more than 12 months ago"],
    },
    "product_launch": {
        "label": "Launched a new product or line", "category": "Tech & product", "kind": "positive", "weight": 4,
        "why": "New products need new GTM, infrastructure, analytics and support tooling.",
        "examples": ["launch blog post, Product Hunt launch, press release"],
        "does_not_count": ["minor feature releases or changelog entries"],
    },
    "ai_initiative": {
        "label": "Building with AI / LLMs in production", "category": "Tech & product", "kind": "positive", "weight": 6,
        "why": "AI projects create new needs for data, evaluation, security, cost and governance tooling.",
        "examples": ["eng blog on shipping LLM features", "hiring AI/ML engineers for a named product",
                     "company-wide rollout of ChatGPT Enterprise, Claude or Copilot"],
        "does_not_count": ["marketing copy saying 'AI-powered' with no detail"],
    },
    "public_pain": {
        "label": "Publicly talking about the pain", "category": "Tech & product", "kind": "positive", "weight": 7,
        "why": "Outage postmortems, scaling posts and conference talks about a problem signal active pain.",
        "examples": ["postmortem or status-page incident", "eng blog or talk about scaling problems you solve",
                     "leader posting about the problem on LinkedIn/X"],
        "does_not_count": ["complaints from customers about unrelated issues"],
    },
    "community_engagement": {
        "label": "Engaging with your category", "category": "Tech & product", "kind": "positive", "weight": 4,
        "why": "People who star repos, speak, or post about your category are already researching it.",
        "examples": ["employees speaking at category events", "GitHub activity on related open-source projects",
                     "attending or sponsoring your category's conferences"],
        "does_not_count": ["one-off likes or follows"],
    },
    # ---- Market & compliance ----
    "market_expansion": {
        "label": "Expanding to new markets / offices", "category": "Market & compliance", "kind": "positive", "weight": 4,
        "why": "New regions and offices bring new compliance, localization, hiring and tooling needs.",
        "examples": ["opening a NYC, London or EU office", "launch in a new country or vertical"],
        "does_not_count": ["sales reps hired remotely in a new region with no announced expansion"],
    },
    "compliance_pressure": {
        "label": "Compliance or security push", "category": "Market & compliance", "kind": "positive", "weight": 5,
        "why": "SOC 2, HIPAA, ISO 27001, GDPR or new regulation creates deadlines and budget.",
        "examples": ["pursuing or announcing SOC 2/ISO/HIPAA", "trust page launched", "hiring GRC or compliance roles"],
        "does_not_count": ["a long-standing certification with no new activity"],
    },
    "gtm_change": {
        "label": "Changing go-to-market motion", "category": "Market & compliance", "kind": "positive", "weight": 4,
        "why": "Launching self-serve/PLG, new pricing or a partner program means new tooling and data needs.",
        "examples": ["new pricing page or free tier", "launching a partner/marketplace program",
                     "hiring a first growth or PLG lead"],
        "does_not_count": ["small price changes"],
    },
    # ---- Negative ----
    "layoffs_or_freeze": {
        "label": "Layoffs or hiring freeze", "category": "Negative signals", "kind": "negative", "weight": 15,
        "why": "Budgets are being cut; new tool purchases get frozen.",
        "examples": ["layoffs.fyi entry, press about layoffs, announced hiring freeze in the last 12 months"],
        "does_not_count": ["small reorganizations with no headcount reduction"],
    },
    "recently_signed_competitor": {
        "label": "Just signed with a competitor", "category": "Negative signals", "kind": "negative", "weight": 20,
        "why": "A fresh contract with a competitor locks them in for a year or more.",
        "examples": ["competitor case study or press release naming them in the last 12 months"],
        "does_not_count": ["using a competitor's free tier", "old case studies (over 2 years)"],
    },
    "built_in_house": {
        "label": "Built it in-house", "category": "Negative signals", "kind": "negative", "weight": 15,
        "why": "If they built their own version, build-vs-buy is already decided.",
        "examples": ["eng blog describing an internal system that does what your product does"],
        "does_not_count": ["internal tools that only partly overlap", "hiring to evaluate vendors"],
    },
    "acquired_or_winding_down": {
        "label": "Acquired or winding down", "category": "Negative signals", "kind": "negative", "weight": 25,
        "why": "Buying decisions move to the parent company or stop entirely.",
        "examples": ["announced acquisition of the company", "shutdown or sunset announcement"],
        "does_not_count": [],
    },
}

CATEGORIES = list(dict.fromkeys(s["category"] for s in LIBRARY.values()))


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "custom_signal"


def rows_from_config(cfg: dict) -> list[dict]:
    """Flatten a config's signals into editable rows (recency is handled separately)."""
    rows = []
    for k, s in cfg.get("signals", {}).items():
        if k == "recency":
            continue
        rows.append({"key": k, "kind": "positive", "weight": s.get("weight", 15), "why": s.get("why", ""),
                     "examples": s.get("examples", []), "does_not_count": s.get("does_not_count", [])})
    for k, s in cfg.get("negative_signals", {}).items():
        rows.append({"key": k, "kind": "negative", "weight": s.get("penalty", 15), "why": s.get("why", ""),
                     "examples": s.get("examples", []), "does_not_count": s.get("does_not_count", [])})
    return rows


def row_from_library(key: str) -> dict:
    s = LIBRARY[key]
    # library weights are 1-10 importance; positives map onto the ~points scale (x3) used by configs
    w = s["weight"] * 3 if s["kind"] == "positive" else s["weight"]
    return {"key": key, "kind": s["kind"], "weight": w, "why": s["why"],
            "examples": list(s["examples"]), "does_not_count": list(s["does_not_count"])}


def apply_rows(cfg: dict, rows: list[dict], recency_weight: int = 10) -> dict:
    """Return a copy of cfg with signals replaced by `rows`.

    Positive weights are relative importance; they are scaled so positives + recency = 100.
    Negative weights are used as-is as point penalties.
    """
    pos = [r for r in rows if r["kind"] == "positive" and r["weight"] > 0]
    neg = [r for r in rows if r["kind"] == "negative" and r["weight"] > 0]
    total = sum(r["weight"] for r in pos) or 1
    budget = 100 - recency_weight
    # largest-remainder rounding so positive points sum to exactly `budget`
    raw = [r["weight"] * budget / total for r in pos]
    pts = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - pts[i], reverse=True)[:budget - sum(pts)]:
        pts[i] += 1
    signals = {}
    for r, p in zip(pos, pts):
        signals[r["key"]] = {"weight": p, "why": r["why"],
                             "examples": r["examples"], "does_not_count": r["does_not_count"]}
    signals["recency"] = {"weight": recency_weight, "why": "Fresh signals = active project = better timing.",
                          "rule": "full points if strongest signal is < 90 days old, half if < 180 days, else 0"}
    out = dict(cfg)
    out["signals"] = signals
    out["negative_signals"] = {r["key"]: {"penalty": int(r["weight"]), "why": r["why"], "examples": r["examples"],
                                          "does_not_count": r["does_not_count"]} for r in neg}
    return out


def blank_config(name: str, one_liner: str, *, buyer_titles: list[str], pain: str,
                 industries: list[str], min_employees: int | None, max_employees: int | None,
                 existing_customers: list[str], competitors: list[str], rows: list[dict]) -> dict:
    """A complete target config built from a short form (no Claude call needed)."""
    cfg = {
        "company": {"name": name, "one_liner": one_liner, "existing_customers": existing_customers,
                    "competitor_description": f"they sell a product that competes with {name}"},
        "research": {"where_to_look": "their careers/job posts, engineering blog, press releases, "
                                      "LinkedIn posts from leaders, GitHub, and news from the last 12 months"},
        "abm": {"tone": "a helpful peer who did their homework, concise and specific"},
        "icp": {"firmographics": {"min_employees": min_employees, "max_employees": max_employees,
                                  "industries_priority": industries},
                "competitors": competitors,
                "hard_disqualifiers": [f"existing {name} customer", f"sells a product that competes with {name}"]},
        "tiers": {"A": 70, "B": 45},
        "quality_gate": {"min_sourced_signals_for_outreach": 2, "max_signal_age_days": 365,
                         "stale_signal_age_days": 730},
        "personas": {"buyer": {"titles": buyer_titles or ["Head of the buying team"], "pain": pain,
                               "angle": f"How {name} solves this, tied to the specific signal found.",
                               "channels_hypothesis": ["LinkedIn", "email"]}},
    }
    return apply_rows(cfg, rows)
