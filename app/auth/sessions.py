from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any


SESSION_MAX_AGE_SECONDS = 12 * 60 * 60
SESSION_TOKEN_BYTES = 32
CSRF_TOKEN_BYTES = 32


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("session timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def issue_session(
    connection: sqlite3.Connection,
    now: datetime,
    max_age_seconds: int = SESSION_MAX_AGE_SECONDS,
) -> tuple[str, str]:
    if max_age_seconds <= 0:
        raise ValueError("session lifetime must be positive")
    created_at = _utc_text(now)
    expires_at = _utc_text(now + timedelta(seconds=max_age_seconds))
    session_token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    csrf_token = secrets.token_urlsafe(CSRF_TOKEN_BYTES)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO auth_sessions(token_hash, csrf_hash, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_token_hash(session_token), _token_hash(csrf_token), created_at, expires_at),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return session_token, csrf_token


def find_active_session(
    connection: sqlite3.Connection,
    session_token: str | None,
    now: datetime,
) -> sqlite3.Row | None:
    if not session_token or len(session_token) > 128:
        return None
    return connection.execute(
        "SELECT token_hash, csrf_hash, created_at, expires_at "
        "FROM auth_sessions "
        "WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ?",
        (_token_hash(session_token), _utc_text(now)),
    ).fetchone()


def csrf_matches(
    session: Any,
    csrf_cookie: str | None,
    csrf_header: str | None,
) -> bool:
    if (
        not csrf_cookie
        or not csrf_header
        or len(csrf_cookie) > 128
        or len(csrf_header) > 128
        or not hmac.compare_digest(csrf_cookie, csrf_header)
    ):
        return False
    return hmac.compare_digest(_token_hash(csrf_header), session["csrf_hash"])


def revoke_session(
    connection: sqlite3.Connection,
    session_token: str,
    now: datetime,
) -> bool:
    revoked_at = _utc_text(now)
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            "UPDATE auth_sessions SET revoked_at = ? "
            "WHERE token_hash = ? AND revoked_at IS NULL",
            (revoked_at, _token_hash(session_token)),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return cursor.rowcount == 1
