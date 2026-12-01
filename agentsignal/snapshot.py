"""Copy the latest research per account (and its ABM plans) into demo/agentsignal_demo.db,
for the hosted read-only demo. Manual review notes are stripped.

    python -m agentsignal.snapshot
"""
import sqlite3

from . import db
from .config import ROOT

DEMO = ROOT / "demo" / "agentsignal_demo.db"


def main():
    DEMO.parent.mkdir(exist_ok=True)
    DEMO.unlink(missing_ok=True)
    with sqlite3.connect(db.DB_PATH) as src, sqlite3.connect(DEMO) as dst:
        dst.executescript(db.SCHEMA)
        dst.execute("CREATE TABLE IF NOT EXISTS abm_plans (account_id INTEGER PRIMARY KEY, plan_json TEXT, cost_usd REAL)")
        latest = src.execute(
            "SELECT MAX(id) FROM accounts GROUP BY target, "
            "lower(coalesce(json_extract(record_json, '$.domain'), company))"
        ).fetchall()
        ids = [r[0] for r in latest]
        cols = [c[1] for c in src.execute("PRAGMA table_info(accounts)")]
        for i in ids:
            row = list(src.execute(f"SELECT {','.join(cols)} FROM accounts WHERE id = ?", (i,)).fetchone())
            row[cols.index("human_notes")] = None
            dst.execute(f"INSERT INTO accounts ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", row)
            plan = src.execute("SELECT * FROM abm_plans WHERE account_id = ?", (i,)).fetchone() \
                if src.execute("SELECT name FROM sqlite_master WHERE name='abm_plans'").fetchone() else None
            if plan:
                dst.execute("INSERT INTO abm_plans VALUES (?,?,?)", plan)
    print(f"{len(ids)} accounts -> {DEMO}")


if __name__ == "__main__":
    main()
