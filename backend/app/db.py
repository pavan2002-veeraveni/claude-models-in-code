from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings

# Keep a single connection when DATABASE_URL is sqlite:///:memory: so schema
# and data persist across repository calls within the same process.
_memory_conn: sqlite3.Connection | None = None


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    global _memory_conn
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        raise RuntimeError(
            "This compact build currently requires SQLite. Set DATABASE_URL to sqlite:///./data/topic14.db."
        )
    filename = url.removeprefix("sqlite:///")
    if filename == ":memory:":
        if _memory_conn is None:
            _memory_conn = sqlite3.connect(":memory:", timeout=10, check_same_thread=False)
            _memory_conn.row_factory = sqlite3.Row
        with _memory_conn:
            yield _memory_conn
        return
    Path(filename).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(filename, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def init_db() -> None:
    with _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS runs (
          id TEXT PRIMARY KEY, task TEXT NOT NULL, mode TEXT NOT NULL,
          status TEXT NOT NULL, input_json TEXT NOT NULL, result_json TEXT,
          error TEXT, created_at TEXT NOT NULL, completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS provider_calls (
          id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
          provider TEXT NOT NULL, model TEXT NOT NULL, latency_ms INTEGER NOT NULL,
          input_tokens INTEGER, output_tokens INTEGER, stop_reason TEXT,
          outcome TEXT NOT NULL, FOREIGN KEY(run_id) REFERENCES runs(id)
        );
        CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_calls_run ON provider_calls(run_id);
        """)


def create_run(run_id: str, task: str, mode: str, data: dict[str, Any]) -> None:
    with _connect() as con:
        con.execute("INSERT INTO runs(id,task,mode,status,input_json,created_at) VALUES(?,?,?,?,?,?)",
                    (run_id, task, mode, "running", json.dumps(data), datetime.now(timezone.utc).isoformat()))


def finish_run(run_id: str, result: dict[str, Any], status: str = "completed", error: str | None = None) -> None:
    with _connect() as con:
        con.execute("UPDATE runs SET status=?,result_json=?,error=?,completed_at=? WHERE id=?",
                    (status, json.dumps(result), error, datetime.now(timezone.utc).isoformat(), run_id))


def record_call(run_id: str, call: dict[str, Any]) -> None:
    with _connect() as con:
        con.execute("""INSERT INTO provider_calls(run_id,provider,model,latency_ms,input_tokens,output_tokens,stop_reason,outcome)
          VALUES(?,?,?,?,?,?,?,?)""", (run_id, call["provider"], call["model"], call["latency_ms"],
          call.get("input_tokens"), call.get("output_tokens"), call.get("stop_reason"), call["outcome"]))


def get_run(run_id: str) -> dict[str, Any] | None:
    with _connect() as con:
        row = con.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["input"] = json.loads(item.pop("input_json"))
        result = item.pop("result_json")
        item["result"] = json.loads(result) if result else None
        item["provider_calls"] = [dict(x) for x in con.execute("SELECT * FROM provider_calls WHERE run_id=? ORDER BY id", (run_id,))]
        return item


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    with _connect() as con:
        rows = con.execute("SELECT id,task,mode,status,created_at,completed_at,error FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(x) for x in rows]
