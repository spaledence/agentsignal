"""Copy the example profiles' latest research (plus ABM plans and discovery leads) into
demo/agentsignal_demo.db, for the hosted read-only demo. Manual review notes are stripped,
and only profiles that ship in examples/ are included (your own profiles stay private).

    python -m agentsignal.snapshot
"""
import sqlite3

from . import db
from .config import EXAMPLES_DIR, ROOT

DEMO = ROOT / "demo" / "agentsignal_demo.db"


def _copy(src, dst, table: str, where: str, params: tuple, blank: tuple = ()) -> int:
    cols = [c[1] for c in src.execute(f"PRAGMA table_info({table})")]
    rows = src.execute(f"SELECT {','.join(cols)} FROM {table} WHERE {where}", params).fetchall()
    for row in rows:
        row = list(row)
        for b in blank:
            row[cols.index(b)] = None
        dst.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", row)
    return len(rows)


def main():
    targets = sorted(p.stem for p in EXAMPLES_DIR.glob("*.yaml"))
    DEMO.parent.mkdir(exist_ok=True)
    DEMO.unlink(missing_ok=True)
    with sqlite3.connect(db.DB_PATH) as src, sqlite3.connect(DEMO) as dst:
        dst.executescript(db.SCHEMA + db.DISCOVERY_SCHEMA)
        dst.execute("CREATE TABLE IF NOT EXISTS abm_plans (account_id INTEGER PRIMARY KEY, plan_json TEXT, cost_usd REAL)")
        has = lambda t: src.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (t,)).fetchone()
        n_acc = n_runs = n_leads = 0
        for t in targets:
            ids = [r[0] for r in src.execute(
                "SELECT MAX(id) FROM accounts WHERE target = ? "
                "GROUP BY lower(coalesce(json_extract(record_json, '$.domain'), company))", (t,))]
            for i in ids:
                n_acc += _copy(src, dst, "accounts", "id = ?", (i,), blank=("human_notes",))
                if has("abm_plans"):
                    _copy(src, dst, "abm_plans", "account_id = ?", (i,))
            if has("leads"):
                n_runs += _copy(src, dst, "discovery_runs", "target = ?", (t,))
                n_leads += _copy(src, dst, "leads", "target = ?", (t,))
    print(f"{', '.join(targets)}: {n_acc} accounts, {n_runs} discovery runs, {n_leads} leads -> {DEMO}")


if __name__ == "__main__":
    main()
