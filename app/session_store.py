"""SQLite session storage: exactly 3 tables (sessions, interactions, reports).

No audio is stored. No real names. In simulator mode the user is always
``sim-user``; in real mode the caller passes a phone hash (never the number).
Emails and phone-looking digit sequences are anonymized before saving.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(\+\d{1,3}[\s\-]?)?(\(?\d{3}\)?[\s\-]?)\d{3}[\s\-]?\d{4}\b")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id         TEXT PRIMARY KEY,
    mode       TEXT NOT NULL,
    category   TEXT,
    level      TEXT,
    profile    TEXT,
    user_id    TEXT NOT NULL DEFAULT 'sim-user',
    status     TEXT NOT NULL DEFAULT 'open',
    seed       INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS interactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL REFERENCES sessions(id),
    turn_no      INTEGER NOT NULL,
    speaker      TEXT NOT NULL,
    text         TEXT NOT NULL,
    tool_calls   TEXT NOT NULL DEFAULT '[]',
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id),
    report     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def anonymize_text(text: str) -> str:
    text = _EMAIL_RE.sub("[email]", text)
    return _PHONE_RE.sub("[phone]", text)


class SessionStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False + lock: FastAPI runs sync endpoints in a
        # threadpool, so the shared connection must be usable across threads.
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "SessionStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- sessions --------------------------------------------------------
    def create_session(self, mode: str, category: str | None = None,
                       level: str | None = None, profile: str | None = None,
                       user_id: str = "sim-user", seed: int | None = None) -> str:
        session_id = uuid.uuid4().hex
        now = _now()
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO sessions (id, mode, category, level, profile,"
                " user_id, status, seed, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
                (session_id, mode, category, level, profile, user_id, seed, now, now))
        return session_id

    def get_session(self, session_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def close_session(self, session_id: str, status: str = "closed") -> None:
        with self._lock, self.conn:
            self.conn.execute(
                "UPDATE sessions SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now(), session_id))

    # -- interactions ----------------------------------------------------
    def save_interaction(self, session_id: str, turn_no: int, speaker: str,
                         text: str, tool_calls: list | None = None) -> int:
        with self._lock, self.conn:
            cur = self.conn.execute(
                "INSERT INTO interactions (session_id, turn_no, speaker, text,"
                " tool_calls, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, turn_no, speaker, anonymize_text(text),
                 json.dumps(tool_calls or [], ensure_ascii=False), _now()))
            self.conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (_now(), session_id))
        return int(cur.lastrowid)

    def list_interactions(self, session_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM interactions WHERE session_id = ? ORDER BY turn_no, id",
            (session_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tool_calls"] = json.loads(d["tool_calls"])
            out.append(d)
        return out

    # -- reports ----------------------------------------------------------
    def save_report(self, session_id: str, report: dict) -> None:
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO reports (session_id, report, created_at)"
                " VALUES (?, ?, ?)",
                (session_id, json.dumps(report, ensure_ascii=False), _now()))

    def get_report(self, session_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT report FROM reports WHERE session_id = ?",
            (session_id,)).fetchone()
        return json.loads(row["report"]) if row else None
