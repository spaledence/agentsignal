"""Research and score companies.

Usage:
    python -m agentsignal.run "Ramp" "Block" "Chipotle"
    python -m agentsignal.run --backend api "Some Company"     # force the paid API
"""
import argparse

import anthropic

from .config import get_active, load_config
from .pipeline import research_and_save
from .research import available_backends, default_backend


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("companies", nargs="+")
    ap.add_argument("--target", default=get_active() or "mintive", help="profile name (default: the active one)")
    ap.add_argument("--deep", action="store_true", help="more searches, wider sources")
    ap.add_argument("--backend", choices=available_backends(), default=default_backend())
    args = ap.parse_args()
    cfg = load_config(args.target)
    print(f"backend: {args.backend}", flush=True)

    total_cost = 0.0
    for company in args.companies:
        print(f"\n=== {company} ===", flush=True)
        try:
            row, record, evidence, score, stats = research_and_save(
                company, cfg, args.target, backend=args.backend, depth="deep" if args.deep else "standard",
                progress=lambda s: print(f"  .. {s}", flush=True),
            )
        except (anthropic.APIError, RuntimeError) as e:
            print(f"  FAILED: {e}", flush=True)
            continue
        total_cost += stats.cost_usd

        print(f"  {record.domain} | {record.industry} | ~{record.employee_estimate} employees")
        print(f"  Score {score.score} -> Tier {score.tier}"
              + (f" (DQ: {score.disqualified_reason})" if score.disqualified_reason else "")
              + f" | gate {'PASS' if score.passes_quality_gate else 'fail'}")
        print(f"  Breakdown: { {k: v for k, v in score.breakdown.items() if v} }")
        for e in evidence:
            mark = "ok " if e.verified else "UNVERIFIED"
            print(f"   [{mark}] {e.signal} ({e.published_date}) {e.source_url}")
            print(f"        \"{e.quote[:140]}\"")
        print(f"  {stats.seconds}s | {stats.web_searches} searches | billed ${stats.cost_usd:.3f}"
              f" (API-equivalent ${stats.est_api_cost_usd:.3f}) | row {row}", flush=True)

    print(f"\nTotal billed: ${total_cost:.3f}")


if __name__ == "__main__":
    main()
