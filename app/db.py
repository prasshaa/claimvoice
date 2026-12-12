"""SQLite persistence: one JSON document per case plus an append-only audit table.

The database lives in $DATA_DIR (default ./data, /srv/data in Docker, mounted as a volume),
so cases, uploads and the audit trail survive restarts.
"""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import os
import sqlite3
import threading
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
UPLOADS = DATA_DIR / "uploads"
_lock = threading.RLock()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime | None = None) -> str:
    return (t or now()).astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def parse(s: str | None) -> dt.datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        t = dt.datetime.fromisoformat(s.strip())
    except ValueError:   # a bad stored value must never break a whole case view
        return None
    return t if t.tzinfo else t.replace(tzinfo=IST)   # a bare date / naive time is hospital (IST) time


def ist(s: str | None) -> str:
    t = parse(s)
    return t.astimezone(IST).strftime("%d %b %Y, %H:%M IST") if t else ""


def _conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA_DIR / "claimvoice.db", check_same_thread=False)
    c.execute("CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, doc TEXT NOT NULL, updated TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, at TEXT, role TEXT,"
              " actor TEXT, action TEXT, detail TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    return c


_db: sqlite3.Connection | None = None


def db() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = _conn()
    return _db


def get(cid: str) -> dict | None:
    with _lock:
        r = db().execute("SELECT doc FROM cases WHERE id=?", (cid,)).fetchone()
    return json.loads(r[0]) if r else None


def all_cases() -> list[dict]:
    with _lock:
        rows = db().execute("SELECT doc FROM cases ORDER BY id").fetchall()
    return [json.loads(r[0]) for r in rows]


ACTOR: contextvars.ContextVar = contextvars.ContextVar("cv_actor", default=None)   # {"name", "role"} of the request's user (for hand-off notices)


def put(case: dict) -> dict:
    try:   # hand-off notices for the other roles (never blocks a save)
        from . import journey
        journey.sync(case)
    except Exception:  # noqa: BLE001
        pass
    case["_rev"] = int(case.get("_rev") or 0) + 1  # lets "undo" refuse if someone changed the case since
    with _lock:
        db().execute("INSERT OR REPLACE INTO cases (id, doc, updated) VALUES (?,?,?)", (case["id"], json.dumps(case), iso()))
        db().commit()
    return case


def audit(cid: str | None, role: str, actor: str, action: str, detail: str = "", at: str | None = None) -> None:
    with _lock:
        db().execute("INSERT INTO audit (case_id, at, role, actor, action, detail) VALUES (?,?,?,?,?,?)",
                     (cid, at or iso(), role, actor, action, detail[:2000]))
        db().commit()


def audit_for(cid: str | None = None, limit: int = 300) -> list[dict]:
    with _lock:
        if cid:
            rows = db().execute("SELECT case_id, at, role, actor, action, detail FROM audit WHERE case_id=? ORDER BY at DESC, seq DESC LIMIT ?", (cid, limit)).fetchall()
        else:
            rows = db().execute("SELECT case_id, at, role, actor, action, detail FROM audit ORDER BY at DESC, seq DESC LIMIT ?", (limit,)).fetchall()
    return [{"case_id": r[0], "at": r[1], "at_ist": ist(r[1]), "role": r[2], "actor": r[3], "action": r[4], "detail": r[5]} for r in rows]


def meta_del(k: str) -> None:
    with _lock:
        db().execute("DELETE FROM meta WHERE k=?", (k,)); db().commit()


def meta(k: str, v: str | None = None) -> str | None:
    with _lock:
        if v is not None:
            db().execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?,?)", (k, v)); db().commit(); return v
        r = db().execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r[0] if r else None


def wipe() -> None:
    with _lock:
        db().execute("DELETE FROM cases"); db().execute("DELETE FROM audit"); db().execute("DELETE FROM meta"); db().commit()
    for f in UPLOADS.glob("*"):
        try:
            f.unlink()
        except OSError:
            pass
