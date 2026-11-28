from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.main import create_app
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-安全长度abc"
CONVERSATION = "primary"


def _initialized_database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _login(client: TestClient) -> str:
    response = client.post("/v1/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_chat_api_requires_session_and_csrf(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)

    with TestClient(create_app(db_path=database)) as client:
        payload = {"conversation_id": CONVERSATION, "text": "合成聊天消息"}
        unauthorized = client.post(
            "/v1/chat/messages",
            json=payload,
            headers={"Idempotency-Key": "csrf-check-1"},
        )
        assert unauthorized.status_code == 401

        csrf_token = _login(client)
        forbidden = client.post(
            "/v1/chat/messages",
            json=payload,
            headers={"Idempotency-Key": "csrf-check-1"},
        )
        assert forbidden.status_code == 403

        accepted = client.post(
            "/v1/chat/messages",
            json=payload,
            headers={
                "Idempotency-Key": "csrf-check-1",
                "X-CSRF-Token": csrf_token,
            },
        )
        assert accepted.status_code == 202


def test_mock_chat_e2e_is_idempotent_visible_and_persistent(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialized_database(database)
    with TestClient(create_app(db_path=database)) as first:
        csrf_token = _login(first)
        request = {
            "conversation_id": CONVERSATION,
            "text": "请回复这条合成消息",
        }
        headers = {
            "Idempotency-Key": "chat-e2e-001",
            "X-CSRF-Token": csrf_token,
        }

        submitted = first.post("/v1/chat/messages", json=request, headers=headers)
        assert submitted.status_code == 202
        accepted = submitted.json()
        duplicate = first.post("/v1/chat/messages", json=request, headers=headers)
        assert duplicate.status_code == 202
        assert duplicate.json()["event_id"] == accepted["event_id"]
        assert duplicate.json()["message_id"] == accepted["message_id"]

        conflict = first.post(
            "/v1/chat/messages",
            json={**request, "text": "不同的合成消息"},
            headers=headers,
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "idempotency_conflict"

        event_status = None
        for _ in range(50):
            event_status = first.get(f"/v1/chat/events/{accepted['event_id']}")
            if event_status.json().get("status") in {"done", "dead"}:
                break
            time.sleep(0.02)
        assert event_status is not None
        assert event_status.status_code == 200
        assert event_status.json()["status"] == "done"

        history = first.get(
            "/v1/chat/messages",
            params={"conversation_id": CONVERSATION},
        )
        assert history.status_code == 200
        assert [item["role"] for item in history.json()["messages"]] == ["user", "assistant"]
        assert all(item["event_status"] == "done" for item in history.json()["messages"])
        assert history.json()["messages"][1]["content"] == "[Mock 回复] 已收到：请回复这条合成消息"
        saved_cookies = {
            name: first.cookies.get(name)
            for name in ("lifeagent_session", "lifeagent_csrf")
        }

    with TestClient(create_app(db_path=database), cookies=saved_cookies) as restarted:
        restored = restarted.get(
            "/v1/chat/messages",
            params={"conversation_id": CONVERSATION},
        )
        assert restored.status_code == 200
        assert len(restored.json()["messages"]) == 2
        assert restarted.get(
            f"/v1/chat/events/{accepted['event_id']}"
        ).json()["status"] == "done"
