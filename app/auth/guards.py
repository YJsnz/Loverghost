from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime

from fastapi import Request
from fastapi.responses import JSONResponse

from app.auth.constants import CSRF_COOKIE, SESSION_COOKIE
from app.auth.sessions import csrf_matches, find_active_session


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "correlation_id": str(uuid.uuid4()),
            }
        },
        headers={"Cache-Control": "no-store"},
    )


def auth_storage_ready(connection: sqlite3.Connection) -> bool:
    names = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('admin_accounts', 'auth_sessions')"
        )
    }
    return names == {"admin_accounts", "auth_sessions"}


def require_session(
    connection: sqlite3.Connection,
    request: Request,
    now: datetime,
) -> sqlite3.Row | JSONResponse:
    if not auth_storage_ready(connection):
        return error_response(503, "auth_not_initialized", "认证存储尚未初始化")
    session = find_active_session(connection, request.cookies.get(SESSION_COOKIE), now)
    if session is None:
        return error_response(401, "unauthorized", "请先登录")
    return session


def request_csrf_is_valid(session: sqlite3.Row, request: Request) -> bool:
    return csrf_matches(
        session,
        request.cookies.get(CSRF_COOKIE),
        request.headers.get("X-CSRF-Token"),
    )
