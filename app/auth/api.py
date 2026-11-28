from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth.passwords import verify_password
from app.auth.sessions import (
    SESSION_MAX_AGE_SECONDS,
    csrf_matches,
    find_active_session,
    issue_session,
    revoke_session,
)
from app.clock import Clock
from app.storage.db import open_database


SESSION_COOKIE = "lifeagent_session"
CSRF_COOKIE = "lifeagent_csrf"


class LoginRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    password: str = Field(min_length=1, max_length=1024)


class SessionResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    authenticated: Literal[True]
    csrf_token: str


def _error(status_code: int, code: str, message: str) -> JSONResponse:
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


def _tables_ready(connection: sqlite3.Connection) -> bool:
    names = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('admin_accounts', 'auth_sessions')"
        )
    }
    return names == {"admin_accounts", "auth_sessions"}


def register_auth_routes(
    app: FastAPI,
    db_path: str | Path,
    clock: Clock,
    secure_cookies: bool | None = None,
) -> None:
    def cookie_secure(request: Request) -> bool:
        if secure_cookies is not None:
            return secure_cookies
        return request.url.scheme == "https"

    def set_session_cookies(
        request: Request,
        response: Response,
        session_token: str,
        csrf_token: str,
    ) -> None:
        secure = cookie_secure(request)
        response.set_cookie(
            SESSION_COOKIE,
            session_token,
            max_age=SESSION_MAX_AGE_SECONDS,
            path="/",
            secure=secure,
            httponly=True,
            samesite="lax",
        )
        response.set_cookie(
            CSRF_COOKIE,
            csrf_token,
            max_age=SESSION_MAX_AGE_SECONDS,
            path="/",
            secure=secure,
            httponly=False,
            samesite="lax",
        )
        response.headers["Cache-Control"] = "no-store"

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Do not echo rejected input; request bodies can contain credentials.
        return _error(400, "invalid_request", "请求数据无效")

    @app.post(
        "/v1/auth/login",
        response_model=SessionResponse,
        summary="管理员登录",
    )
    def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
    ) -> SessionResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            if not _tables_ready(connection):
                return _error(503, "auth_not_initialized", "请先完成数据库迁移和管理员初始化")
            admin = connection.execute(
                "SELECT password_salt, password_hash FROM admin_accounts WHERE id='admin'"
            ).fetchone()
            if admin is None or not verify_password(
                payload.password, admin["password_salt"], admin["password_hash"]
            ):
                return _error(401, "unauthorized", "凭据无效")
            session_token, csrf_token = issue_session(connection, clock.now())
        finally:
            connection.close()

        set_session_cookies(request, response, session_token, csrf_token)
        return SessionResponse(authenticated=True, csrf_token=csrf_token)

    @app.get(
        "/v1/auth/session",
        response_model=SessionResponse,
        summary="读取当前登录状态",
    )
    def current_session(request: Request, response: Response) -> SessionResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            if not _tables_ready(connection):
                return _error(503, "auth_not_initialized", "认证存储尚未初始化")
            session = find_active_session(
                connection,
                request.cookies.get(SESSION_COOKIE),
                clock.now(),
            )
            if session is None:
                return _error(401, "unauthorized", "请先登录")
            csrf_token = request.cookies.get(CSRF_COOKIE)
            if not csrf_matches(session, csrf_token, csrf_token):
                return _error(403, "csrf_invalid", "CSRF 令牌无效，请重新登录")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SessionResponse(authenticated=True, csrf_token=csrf_token)

    @app.post(
        "/v1/auth/logout",
        status_code=204,
        response_model=None,
        summary="管理员登出",
    )
    def logout(request: Request, response: Response) -> Response | JSONResponse | None:
        connection = open_database(db_path)
        try:
            if not _tables_ready(connection):
                return _error(503, "auth_not_initialized", "认证存储尚未初始化")
            session_token = request.cookies.get(SESSION_COOKIE)
            session = find_active_session(connection, session_token, clock.now())
            if session is None:
                return _error(401, "unauthorized", "请先登录")
            if not csrf_matches(
                session,
                request.cookies.get(CSRF_COOKIE),
                request.headers.get("X-CSRF-Token"),
            ):
                return _error(403, "csrf_invalid", "CSRF 令牌无效")
            revoke_session(connection, session_token, clock.now())
        finally:
            connection.close()

        secure = cookie_secure(request)
        response.delete_cookie(
            SESSION_COOKIE,
            path="/",
            secure=secure,
            httponly=True,
            samesite="lax",
        )
        response.delete_cookie(
            CSRF_COOKIE,
            path="/",
            secure=secure,
            httponly=False,
            samesite="lax",
        )
        response.headers["Cache-Control"] = "no-store"
        return None
