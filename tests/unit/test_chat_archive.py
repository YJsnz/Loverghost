from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.chat.archive import retrieve_conversation_archive
from app.chat.store import enqueue_message
from app.storage.db import migrate, open_database


def _completed_turn(connection, *, conversation_id: str, text: str, at: datetime) -> str:
    event = enqueue_message(
        connection,
        conversation_id=conversation_id,
        text=text,
        idempotency_key=f"archive-{conversation_id}-{at.isoformat()}",
        now=at,
    )
    timestamp = at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    connection.execute(
        "UPDATE events SET status='done',received_at=?,occurred_at=? WHERE id=?",
        (timestamp, timestamp, event.event_id),
    )
    connection.execute(
        "UPDATE messages SET created_at=? WHERE id=?",
        (timestamp, event.message_id),
    )
    connection.execute(
        "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,created_at,delivery_status) "
        "VALUES (?,?,?,?,?,?,?,'available')",
        (
            f"assistant-{event.message_id}",
            event.event_id,
            conversation_id,
            "assistant",
            "web",
            "当时讨论了操作系统考试复习安排。",
            timestamp,
        ),
    )
    return event.event_id


def test_archive_retrieval_finds_old_relevant_turns_and_keeps_conversation_isolated(tmp_path) -> None:
    database = tmp_path / "archive.db"
    connection = open_database(database)
    try:
        migrate(connection)
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        old_time = now - timedelta(days=180)
        old_event_id = _completed_turn(
            connection,
            conversation_id="primary",
            text="我正在准备操作系统考试，想复习进程调度和内存管理。",
            at=old_time,
        )
        _completed_turn(
            connection,
            conversation_id="other",
            text="我也在准备操作系统考试。",
            at=old_time + timedelta(seconds=1),
        )

        result = retrieve_conversation_archive(
            connection,
            conversation_id="primary",
            event_id="current-event",
            query="之前说的操作系统考试复习安排",
            now=now,
        )

        assert len(result) == 1
        assert result[0]["source_event_id"] == old_event_id
        assert "操作系统考试" in result[0]["user_excerpt"]
        assert "进程调度" in result[0]["user_excerpt"]
        assert "复习安排" in result[0]["assistant_excerpt"]
        connection.execute(
            "UPDATE messages SET deleted_at='deleted' WHERE event_id=?",
            (old_event_id,),
        )
        assert retrieve_conversation_archive(
            connection,
            conversation_id="primary",
            event_id="current-event",
            query="之前说的操作系统考试复习安排",
            now=now,
        ) == []
    finally:
        connection.close()


def test_memory_recall_searches_archive_beyond_recent_history_window(tmp_path) -> None:
    connection = open_database(tmp_path / "recall.db")
    try:
        migrate(connection)
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        old_id = _completed_turn(
            connection,
            conversation_id="primary",
            text="那时我决定周末学习数据结构。",
            at=now - timedelta(days=180),
        )
        recent_id = _completed_turn(
            connection,
            conversation_id="primary",
            text="近期聊天内容不应替代较早的记忆摘要。",
            at=now - timedelta(days=30),
        )
        result = retrieve_conversation_archive(
            connection,
            conversation_id="primary",
            event_id="current-event",
            query="你记得我吗",
            now=now,
        )
        assert [item["source_event_id"] for item in result] == [recent_id, old_id]
    finally:
        connection.close()
