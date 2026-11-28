import json
from datetime import datetime, timedelta, timezone

import pytest

from app.chat.store import (
    IdempotencyConflict,
    InvalidCursor,
    enqueue_message,
    get_assistant_reply,
    get_event_status,
    list_messages,
    recover_unknown_deliveries,
    update_delivery_status,
)
from app.storage.db import migrate, open_database


def test_enqueue_is_atomic_idempotent_and_rejects_key_reuse(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = enqueue_message(
            connection,
            conversation_id="primary",
            text="合成聊天内容",
            idempotency_key="request-1",
            now=now,
        )
        duplicate = enqueue_message(
            connection,
            conversation_id="primary",
            text="合成聊天内容",
            idempotency_key="request-1",
            now=now + timedelta(seconds=1),
        )

        assert first.created is True
        assert duplicate.created is False
        assert duplicate.event_id == first.event_id
        assert duplicate.message_id == first.message_id
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1
        payload = json.loads(
            connection.execute("SELECT payload_json FROM events").fetchone()[0]
        )
        assert set(payload) == {"conversation_id", "sender_ref", "channel", "text"}

        with pytest.raises(IdempotencyConflict):
            enqueue_message(
                connection,
                conversation_id="primary",
                text="不同的合成内容",
                idempotency_key="request-1",
                now=now,
            )
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1
    finally:
        connection.close()


def test_personal_wechat_source_is_isolated_and_reply_delivery_is_persisted(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        event = enqueue_message(
            connection,
            conversation_id="personal-wechat",
            text="合成微信消息",
            idempotency_key="same-event-id",
            now=now,
            source="personal_wechat",
            channel="personal_wechat",
            sender_ref="owner",
        )
        duplicate = enqueue_message(
            connection,
            conversation_id="personal-wechat",
            text="合成微信消息",
            idempotency_key="same-event-id",
            now=now,
            source="personal_wechat",
            channel="personal_wechat",
            sender_ref="owner",
        )

        assert event.created is True
        assert duplicate.created is False
        assert get_event_status(connection, event.event_id) is None
        assert get_event_status(
            connection, event.event_id, source="personal_wechat"
        ) == {
            "event_id": event.event_id,
            "status": "pending",
            "error_code": None,
        }
        user = connection.execute(
            "SELECT channel FROM messages WHERE event_id=? AND role='user'",
            (event.event_id,),
        ).fetchone()
        assert user["channel"] == "personal_wechat"

        connection.execute(
            "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,"
            "created_at,delivery_status) VALUES ('reply-id',?,'personal-wechat',"
            "'assistant','personal_wechat','合成回复',?,'available')",
            (event.event_id, now.isoformat()),
        )
        assert get_assistant_reply(
            connection, event.event_id, source="personal_wechat"
        ) == {
            "message_id": "reply-id",
            "content": "合成回复",
            "delivery_status": "available",
        }
        assert update_delivery_status(connection, "reply-id", status="sending") is True
        assert update_delivery_status(connection, "reply-id", status="sent") is True
        assert update_delivery_status(connection, "reply-id", status="unknown") is False
    finally:
        connection.close()


def test_message_history_cursor_pages_without_duplicates(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for index in range(4):
            enqueue_message(
                connection,
                conversation_id="primary",
                text=f"第 {index + 1} 条合成消息",
                idempotency_key=f"request-{index}",
                now=now + timedelta(seconds=index),
            )

        latest, cursor = list_messages(
            connection,
            conversation_id="primary",
            limit=2,
        )
        older, older_cursor = list_messages(
            connection,
            conversation_id="primary",
            limit=2,
            cursor=cursor,
        )

        assert [row["content"] for row in latest] == [
            "第 3 条合成消息",
            "第 4 条合成消息",
        ]
        assert cursor is not None
        assert [row["content"] for row in older] == [
            "第 1 条合成消息",
            "第 2 条合成消息",
        ]
        assert older_cursor is None
    finally:
        connection.close()


def test_message_history_rejects_invalid_cursor(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        with pytest.raises(InvalidCursor):
            list_messages(
                connection,
                conversation_id="primary",
                cursor="not-a-valid-cursor",
            )
    finally:
        connection.close()


def test_interrupted_personal_wechat_sends_recover_as_unknown(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        connection.execute(
            "INSERT INTO messages(id,conversation_id,role,channel,content,created_at,"
            "delivery_status) VALUES ('reply-id','personal-wechat','assistant',"
            "'personal_wechat','合成回复','2026-01-01T00:00:00+00:00','sending')"
        )
        connection.commit()

        assert recover_unknown_deliveries(connection, channel="personal_wechat") == 1
        status = connection.execute(
            "SELECT delivery_status FROM messages WHERE id='reply-id'"
        ).fetchone()[0]
        assert status == "unknown"
    finally:
        connection.close()
