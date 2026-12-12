"""Demo-grade login, sessions and doctor sign-off. NOT production auth.

Fixed demo users (password demo123; doctors' sign-off PIN 1234). Sessions are random tokens in SQLite,
sent as an HttpOnly cookie (or a Bearer header for scripts/tests). No password reset, lockout or SSO.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from . import db, seed

DEMO_PASSWORD = "demo123"
DEMO_PIN = "1234"
COOKIE = "cv_session"


def _h(s: str) -> str:
    return hashlib.sha256(("claimvoice-demo:" + s).encode()).hexdigest()


USERS = {
    "dr.rao": {"name": "Dr. Ananya Rao", "role": "doctor", "doctor_key": "rao"},
    "dr.srinivas": {"name": "Dr. K. Srinivas", "role": "doctor", "doctor_key": "srinivas"},
    "dr.prasad": {"name": "Dr. M. Prasad", "role": "doctor", "doctor_key": "prasad"},
    "swathi": {"name": "Swathi (Arogya Mitra)", "role": "desk"},
    "sister.lakshmi": {"name": "Sister Lakshmi (Ward nurse)", "role": "nurse"},
    "admin": {"name": "Hospital admin", "role": "admin"},
}
for _u in USERS.values():
    _u["pw"] = _h(DEMO_PASSWORD)
    if _u["role"] == "doctor":
        _u["pin"] = _h(DEMO_PIN)
        _u["reg_no"] = seed.DOCTORS[_u["doctor_key"]]["doctor_reg"].replace(" (demo)", "")


def _table() -> None:
    db.db().execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT, created TEXT)")


def public(username: str) -> dict:
    u = USERS[username]
    return {"username": username, "name": u["name"], "role": u["role"], "doctor_key": u.get("doctor_key"), "reg_no": u.get("reg_no")}


def login(username: str, password: str) -> tuple[str, dict] | None:
    username = (username or "").strip().lower()
    u = USERS.get(username)
    if not u or not hmac.compare_digest(u["pw"], _h(password or "")):
        return None
    tok = secrets.token_urlsafe(24)
    with db._lock:
        _table()
        db.db().execute("INSERT INTO sessions (token, username, created) VALUES (?,?,?)", (tok, username, db.iso())); db.db().commit()
    return tok, public(username)


def lookup(token: str | None) -> dict | None:
    if not token:
        return None
    with db._lock:
        _table()
        r = db.db().execute("SELECT username FROM sessions WHERE token=?", (token,)).fetchone()
    return public(r[0]) if r and r[0] in USERS else None


def logout(token: str | None) -> None:
    if token:
        with db._lock:
            _table()
            db.db().execute("DELETE FROM sessions WHERE token=?", (token,)); db.db().commit()


def _norm_reg(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("(demo)", ""))


def check_signoff(username: str, name: str, reg_no: str, pin: str) -> str | None:
    """Returns an error message, or None when the sign-off is valid."""
    u = USERS.get(username)
    if not u or u["role"] != "doctor":
        return "Only a doctor can sign off."
    if len((name or "").strip()) < 3:
        return "Type your full name."
    if _norm_reg(reg_no) != _norm_reg(u["reg_no"]):
        return "Registration number doesn't match your profile."
    if not hmac.compare_digest(u["pin"], _h(pin or "")):
        return "Wrong PIN."
    return None
