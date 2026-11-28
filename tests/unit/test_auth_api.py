from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.auth.sessions import SESSION_MAX_AGE_SECONDS
from app.clock import FakeClock
from app.main import create_app
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-安全长度abc"


def _initialized_database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def test_login_sets_http_only_session_cookie_and_csrf_cookie(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)
    app = create_app(db_path=database)

    with TestClient(app) as client:
        response = client.post("/v1/auth/login", json={"password": PASSWORD})

        assert response.status_code == 200
        body = response.json()
        assert body["authenticated"] is True
        assert body["csrf_token"] == client.cookies.get("lifeagent_csrf")
        assert client.cookies.get("lifeagent_session")
        set_cookies = response.headers.get_list("set-cookie")
        session_cookie = next(value for value in set_cookies if value.startswith("lifeagent_session="))
        csrf_cookie = next(value for value in set_cookies if value.startswith("lifeagent_csrf="))
        assert "httponly" in session_cookie.lower()
        assert "samesite=lax" in session_cookie.lower()
        assert "httponly" not in csrf_cookie.lower()
        assert response.headers["Cache-Control"] == "no-store"

        connection = open_database(database)
        try:
            stored = connection.execute(
                "SELECT token_hash, csrf_hash FROM auth_sessions"
            ).fetchone()
            assert client.cookies.get("lifeagent_session").encode() not in stored["token_hash"]
            assert body["csrf_token"].encode() not in stored["csrf_hash"]
        finally:
            connection.close()


def test_login_session_survives_app_restart_and_logout_requires_csrf(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)
    first = TestClient(create_app(db_path=database))
    login_response = first.post("/v1/auth/login", json={"password": PASSWORD})
    assert login_response.status_code == 200
    saved_cookies = {
        name: first.cookies.get(name)
        for name in ("lifeagent_session", "lifeagent_csrf")
    }
    csrf_token = login_response.json()["csrf_token"]
    first.close()

    with TestClient(create_app(db_path=database), cookies=saved_cookies) as restarted:
        current = restarted.get("/v1/auth/session")
        assert current.status_code == 200
        assert current.json()["csrf_token"] == csrf_token

        denied = restarted.post("/v1/auth/logout")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "csrf_invalid"

        logged_out = restarted.post(
            "/v1/auth/logout",
            headers={"X-CSRF-Token": csrf_token},
        )
        assert logged_out.status_code == 204
        assert restarted.get("/v1/auth/session").status_code == 401


def test_login_errors_are_generic_and_do_not_echo_password(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)
    app = create_app(db_path=database)

    with TestClient(app) as client:
        wrong = client.post("/v1/auth/login", json={"password": "错误但不泄露"})
        assert wrong.status_code == 401
        assert wrong.json()["error"]["message"] == "凭据无效"
        assert wrong.headers.get("set-cookie") is None

        sentinel = "PASSWORD_MUST_NOT_ECHO_" + "x" * 1100
        invalid = client.post("/v1/auth/login", json={"password": sentinel})
        assert invalid.status_code == 400
        assert sentinel not in invalid.text
        assert invalid.json()["error"]["code"] == "invalid_request"


def test_session_expires_and_https_sets_secure_cookies(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    app = create_app(db_path=database, clock=clock)

    with TestClient(app, base_url="https://testserver") as client:
        response = client.post("/v1/auth/login", json={"password": PASSWORD})
        assert response.status_code == 200
        set_cookies = response.headers.get_list("set-cookie")
        assert all("secure" in value.lower() for value in set_cookies)

        clock.advance(seconds=SESSION_MAX_AGE_SECONDS)
        assert client.get("/v1/auth/session").status_code == 401
