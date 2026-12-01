import json
import sqlite3
from datetime import datetime, timezone

from .config import ROOT
import os
import shutil

# Your workspace lives in data/agentsignal.db. The read-only demo (demo/, refreshed with
# python -m agentsignal.snapshot) is used when AGENTSIGNAL_DEMO=1, or when this machine can't run
# research at all (no claude CLI, no API credentials) -- e.g. Streamlit Community Cloud.
_LOCAL = ROOT / "data" / "agentsignal.db"
_DEMO = ROOT / "demo" / "agentsignal_demo.db"


def _can_research() -> bool:
    return bool(shutil.which("claude") or shutil.which("ant") or os.environ.get("ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


_use_demo = os.environ.get("AGENTSIGNAL_DEMO") == "1" or (
    not _LOCAL.exists() and _DEMO.exists() and not _can_research())
DB_PATH = os.environ.get("AGENTSIGNAL_DB") or str(_DEMO if _use_demo else _LOCAL)
USING_DEMO = os.path.abspath(DB_PATH) == os.path.abspath(_DEMO)   # hosted demo: browse the snapshot, read-only
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,              -- config name, e.g. 'mintive'
    company TEXT NOT NULL,
    researched_at TEXT NOT NULL,
    record_json TEXT NOT NULL,         -- AccountResearch
    evidence_json TEXT NOT NULL,       -- list[ScoredEvidence]
    score_json TEXT NOT NULL,          -- ScoreResult
    stats_json TEXT NOT NULL,          -- RunStats
    notes TEXT,
    score INTEGER,
    tier TEXT,
    -- manual validation (filled in by a human reviewer)
    human_tier TEXT,
    human_notes TEXT
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def latest_accounts(target: str) -> list[sqlite3.Row]:
    """Most recent research row per company."""
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM accounts WHERE id IN ("
            "  SELECT MAX(id) FROM accounts WHERE target = ?"
            "  GROUP BY lower(coalesce(json_extract(record_json, '$.domain'), company)))"
            " ORDER BY score DESC",
            (target,),
        ).fetchall()


def set_review(row_id: int, human_tier: str | None, human_notes: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE accounts SET human_tier = ?, human_notes = ? WHERE id = ?",
            (human_tier, human_notes, row_id),
        )


def save(target, record, evidence, score, stats, notes) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO accounts (target, company, researched_at, record_json, evidence_json,"
            " score_json, stats_json, notes, score, tier) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                target,
                record.company,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                record.model_dump_json(),
                json.dumps([e.model_dump() for e in evidence]),
                score.model_dump_json(),
                stats.model_dump_json(),
                notes,
                score.score,
                score.tier,
            ),
        )
        return cur.lastrowid


# ---------------- Discovery ----------------
DISCOVERY_SCHEMA = """
CREATE TABLE IF NOT EXISTS discovery_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    created_at TEXT NOT NULL,
    params_json TEXT NOT NULL,
    stats_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    run_id INTEGER NOT NULL,
    company TEXT NOT NULL,
    domain TEXT,
    strength INTEGER,
    lead_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',     -- new | researched | dismissed
    created_at TEXT NOT NULL
);
"""


def _dconnect() -> sqlite3.Connection:
    conn = connect()
    conn.executescript(DISCOVERY_SCHEMA)
    return conn


def save_discovery(target: str, params: dict, stats: dict, leads: list[dict]) -> int:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _dconnect() as conn:
        run_id = conn.execute(
            "INSERT INTO discovery_runs (target, created_at, params_json, stats_json) VALUES (?,?,?,?)",
            (target, now, json.dumps(params), json.dumps(stats))).lastrowid
        conn.executemany(
            "INSERT INTO leads (target, run_id, company, domain, strength, lead_json, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            [(target, run_id, l["company"], l.get("domain"), l["strength"], json.dumps(l), now) for l in leads])
        return run_id


def list_leads(target: str, status: str | None = "new") -> list[sqlite3.Row]:
    with _dconnect() as conn:
        q = "SELECT * FROM leads WHERE target = ?" + (" AND status = ?" if status else "")
        return conn.execute(q + " ORDER BY run_id DESC, id", (target, status) if status else (target,)).fetchall()


def set_lead_status(ids: list[int], status: str) -> None:
    with _dconnect() as conn:
        conn.executemany("UPDATE leads SET status = ? WHERE id = ?", [(status, i) for i in ids])


def last_discovery(target: str) -> sqlite3.Row | None:
    with _dconnect() as conn:
        return conn.execute("SELECT * FROM discovery_runs WHERE target = ? ORDER BY id DESC LIMIT 1",
                            (target,)).fetchone()


def discovery_hit_rate(target: str) -> tuple[int, int]:
    """(researched leads that reached Tier A/B, researched leads) -- is discovery finding real fits?"""
    import re
    key = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
    accts = {}
    for r in latest_accounts(target):
        rec = json.loads(r["record_json"])
        accts[key(rec.get("domain"))] = accts[key(r["company"])] = r["tier"]
    with _dconnect() as conn:
        done = conn.execute("SELECT company, domain FROM leads WHERE target = ? AND status = 'researched'",
                            (target,)).fetchall()
    tiers = [accts.get(key(d["domain"])) or accts.get(key(d["company"])) for d in done]
    tiers = [t for t in tiers if t]
    return sum(t in ("A", "B") for t in tiers), len(tiers)
