"""SQLite index of local runs (``runs/history.sqlite``). The run directories stay the source of truth."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, repository TEXT, baseline TEXT, candidate TEXT, claim TEXT,
    state TEXT, verdict TEXT, attempts INTEGER, selected TEXT, strategy TEXT, updated_at TEXT)"""


def record(run_dir: Path, summary: dict) -> Path:
    db = run_dir.parent / "history.sqlite"
    plan = summary.get("plan") or {}
    attempts = summary.get("attempts", [])
    last = attempts[-1]["attempt"] if attempts else (plan.get("attempts") or [{}])[-1]
    events = summary.get("events") or [{}]
    with sqlite3.connect(db) as conn:
        conn.execute(SCHEMA)
        conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            summary["run_id"], plan.get("repository"), plan.get("baseline"), plan.get("candidate"),
            (plan.get("claim") or {}).get("observable_assertion"), summary.get("state"), summary.get("final_verdict"),
            len(attempts), last.get("selector"), plan.get("primary_strategy"), events[-1].get("timestamp")))
    return db


def list_runs(runs_dir: Path) -> list[dict]:
    db = runs_dir / "history.sqlite"
    if not db.exists():
        return []
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(SCHEMA)
        return [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY updated_at DESC")]
