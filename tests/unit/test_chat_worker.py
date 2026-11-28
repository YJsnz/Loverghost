from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.chat.store import enqueue_message, get_event_status
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.storage.db import migrate, open_database


class FailingProvider:
    async def generate(self, request):
        raise RuntimeError("synthetic provider failure")


class InvalidProvider:
    async def generate(self, request):
        return {
            "text": "synthetic reply",
            "provider": "mock",
            "model": "mock-v1",
            "status": "ok",
            "usage": {},
            "unexpected": "field",
        }


def _enqueue(database, now, key="worker-request"):
    connection = open_database(database)
    try:
        migrate(connection)
        return enqueue_message(
            connection,
            conversation_id="primary",
            text="请回应这条合成消息",
            idempotency_key=key,
            now=now,
        )
    finally:
        connection.close()


def test_mock_worker_completes_event_and_persists_zero_cost_call(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    event = _enqueue(database, now)
    worker = ChatWorker(database, FakeClock(now))

    assert asyncio.run(worker.run_once()) is True

    connection = open_database(database)
    try:
        assert get_event_status(connection, event.event_id) == {
            "event_id": event.event_id,
            "status": "done",
            "error_code": None,
        }
        messages = list(
            connection.execute(
                "SELECT role,content,delivery_status FROM messages "
                "WHERE event_id=? ORDER BY role",
                (event.event_id,),
            )
        )
        assert [(row["role"], row["delivery_status"]) for row in messages] == [
            ("assistant", "available"),
            ("user", "received"),
        ]
        assert messages[0]["content"] == "[Mock 回复] 已收到：请回应这条合成消息"
        call = connection.execute(
            "SELECT provider,model,status,reserved_micro,actual_micro,usage_json "
            "FROM model_calls WHERE event_id=?",
            (event.event_id,),
        ).fetchone()
        assert call["provider"] == "mock"
        assert call["model"] == "mock-v1"
        assert call["status"] == "settled"
        assert call["reserved_micro"] == call["actual_micro"] == 0
        assert '"mode":"mock"' in call["usage_json"]
    finally:
        connection.close()


def test_provider_failures_retry_with_backoff_then_become_visible(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    event = _enqueue(database, now)
    clock = FakeClock(now)
    worker = ChatWorker(
        database,
        clock,
        provider=FailingProvider(),
        timeout_seconds=1,
        max_retries=1,
        lease_seconds=3,
    )

    assert asyncio.run(worker.run_once()) is True
    connection = open_database(database)
    try:
        status = get_event_status(connection, event.event_id)
        assert status["status"] == "pending"
        assert status["error_code"] == "provider_error"
        assert connection.execute(
            "SELECT attempts FROM events WHERE id=?", (event.event_id,)
        ).fetchone()[0] == 1
    finally:
        connection.close()

    assert asyncio.run(worker.run_once()) is False
    clock.advance(seconds=1)
    assert asyncio.run(worker.run_once()) is True
    connection = open_database(database)
    try:
        status = get_event_status(connection, event.event_id)
        assert status["status"] == "dead"
        assert status["error_code"] == "provider_error"
        assert connection.execute(
            "SELECT attempts FROM events WHERE id=?", (event.event_id,)
        ).fetchone()[0] == 2
    finally:
        connection.close()


def test_worker_reclaims_expired_lease_and_rejects_invalid_provider_schema(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    event = _enqueue(database, now)
    connection = open_database(database)
    try:
        connection.execute(
            "UPDATE events SET status='processing',attempts=1,lease_token='expired',"
            "lease_until='2025-12-31T23:59:00.000000+00:00' WHERE id=?",
            (event.event_id,),
        )
    finally:
        connection.close()

    worker = ChatWorker(database, FakeClock(now))
    assert asyncio.run(worker.run_once()) is True
    connection = open_database(database)
    try:
        assert get_event_status(connection, event.event_id)["status"] == "done"
    finally:
        connection.close()

    invalid_event = _enqueue(database, now.replace(second=1), "invalid-provider-request")
    invalid_worker = ChatWorker(
        database,
        FakeClock(now.replace(second=1)),
        provider=InvalidProvider(),
        timeout_seconds=1,
        max_retries=0,
        lease_seconds=2,
    )
    assert asyncio.run(invalid_worker.run_once()) is True
    connection = open_database(database)
    try:
        status = get_event_status(connection, invalid_event.event_id)
        assert status["status"] == "dead"
        assert status["error_code"] == "invalid_provider_result"
    finally:
        connection.close()
