"""Re-score every stored account with the CURRENT config, without re-researching.

Use after editing weights, gates or competitor lists in config/<target>.yaml:
    python -m agentsignal.rescore
"""
import argparse
import json

from . import db
from .config import get_active, load_config
from .models import ScoredEvidence
from .scoring import score_account


def rescore(target: str) -> list[tuple[str, int, int, str, str]]:
    cfg = load_config(target)
    changes = []
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM accounts WHERE target = ?", (target,)).fetchall()
        for r in rows:
            rec = json.loads(r["record_json"])
            old = json.loads(r["score_json"])
            ev = [ScoredEvidence(**e) for e in json.loads(r["evidence_json"])]
            new = score_account(
                ev, cfg,
                is_existing_customer=rec.get("is_existing_customer", False),
                is_competitor=rec.get("is_competitor", False),
                employee_estimate=rec.get("employee_estimate"),
                company=rec["company"], domain=rec.get("domain"),
            )
            conn.execute("UPDATE accounts SET score_json = ?, score = ?, tier = ? WHERE id = ?",
                         (new.model_dump_json(), new.score, new.tier, r["id"]))
            changes.append((rec["company"], old["score"], new.score, old["tier"], new.tier))
    return changes


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default=get_active() or "mintive", help="profile name (default: the active one)")
    a = ap.parse_args()
    for company, s0, s1, t0, t1 in rescore(a.target):
        flag = "" if (s0, t0) == (s1, t1) else "  <- changed"
        print(f"{company:28} {s0:>3} {t0:>2}  ->  {s1:>3} {t1:>2}{flag}")
