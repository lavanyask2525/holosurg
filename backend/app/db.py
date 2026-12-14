"""Tiny SQLite persistence layer for studies (swap for PostgreSQL via the same interface)."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from .config import DB_PATH

_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _lock, _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS studies (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                message TEXT,
                modality TEXT,
                meta TEXT
            )"""
        )


def create_study(study_id: str, label: str) -> None:
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO studies (id, label, created_at, status, progress, message) VALUES (?,?,?,?,?,?)",
            (study_id, label, datetime.now(timezone.utc).isoformat(), "queued", 0, "Queued"),
        )


def update_study(study_id: str, **fields) -> None:
    if "meta" in fields and not isinstance(fields["meta"], str):
        fields["meta"] = json.dumps(fields["meta"])
    cols = ", ".join(f"{k}=?" for k in fields)
    with _lock, _conn() as c:
        c.execute(f"UPDATE studies SET {cols} WHERE id=?", (*fields.values(), study_id))


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    d["meta"] = json.loads(d["meta"]) if d.get("meta") else None
    return d


def get_study(study_id: str) -> dict | None:
    with _lock, _conn() as c:
        return _row(c.execute("SELECT * FROM studies WHERE id=?", (study_id,)).fetchone())


def list_studies() -> list[dict]:
    with _lock, _conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM studies ORDER BY created_at DESC").fetchall()]


def delete_study(study_id: str) -> None:
    with _lock, _conn() as c:
        c.execute("DELETE FROM studies WHERE id=?", (study_id,))
