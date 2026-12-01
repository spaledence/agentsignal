import json
import sqlite3
from datetime import datetime, timezone

from .config import ROOT

DB_PATH = ROOT / "data" / "agentsignal.db"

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
