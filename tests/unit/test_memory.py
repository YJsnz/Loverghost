from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.chat.store import enqueue_message
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.main import create_app
from app.memory.extraction import extract_conversational_candidate, extract_explicit_candidate
from app.memory.deletion import (
    DeletionConflict,
    confirm_deletion,
    preview_deletion,
)
from app.memory.store import (
    MemoryConflict,
    correct_memory,
    get_memory,
    list_consolidation_candidates,
    list_memories,
    merge_equivalent_memories,
    propose_memory,
    review_memory,
    retrieve_active_context,
)
from app.providers.base import ModelResult
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-安全长度abc"
NOW = datetime(2026, 5, 1, tzinfo=timezone.utc)


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _explicit_memory(path, text="记住：我喜欢青绿色的清晨") -> tuple[str, str]:
    connection = open_database(path)
    try:
        event = enqueue_message(
            connection,
            conversation_id="primary",
            text=text,
            idempotency_key="memory-request",
            now=NOW,
        )
        asyncio.run(ChatWorker(path, FakeClock(NOW)).run_once())
        row = connection.execute(
            "SELECT id FROM memories WHERE source_event_id=?", (event.event_id,)
        ).fetchone()
        assert row is not None
        return event.event_id, row["id"]
    finally:
        connection.close()


def _login(client: TestClient) -> str:
    response = client.post("/v1/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_extractor_only_accepts_explicit_non_sensitive_memory_requests() -> None:
    assert extract_explicit_candidate("普通聊天里提到我喜欢海边") is None
    assert extract_explicit_candidate("记住：我的密码是abc123456") is None
    assert extract_explicit_candidate("记住：我喜欢青绿色的清晨") == (
        "profile",
        "preference",
        {"value": "青绿色的清晨"},
    )


def test_conversational_memory_extractor_accepts_only_clear_low_sensitivity_self_disclosures() -> None:
    assert extract_conversational_candidate("我最近在准备考研。") == (
        "episodic",
        "current_activity",
        {"value": "准备考研"},
    )
    assert extract_conversational_candidate("我平时的习惯是早上跑步") == (
        "profile",
        "routine",
        {"value": "早上跑步"},
    )
    assert extract_conversational_candidate("我喜欢青绿色") == (
        "profile",
        "preference",
        {"value": "青绿色"},
    )
    assert extract_conversational_candidate("我可能喜欢青绿色") is None
    assert extract_conversational_candidate("我喜欢海边，也许吧") is None
    assert extract_conversational_candidate("我习惯用密码abc123456") is None
    assert extract_conversational_candidate("他说：我喜欢青绿色") is None


def _add_explicit_memory_event(database, *, text: str, idempotency_key: str) -> str:
    connection = open_database(database)
    try:
        event = enqueue_message(
            connection,
            conversation_id="primary",
            text=text,
            idempotency_key=idempotency_key,
            now=NOW,
        )
        event_id = event.event_id
    finally:
        connection.close()
    assert asyncio.run(ChatWorker(database, FakeClock(NOW)).run_once()) is True
    return event_id


def test_exact_explicit_duplicates_share_one_memory_and_keep_all_source_ids(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    first_event = _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="explicit-memory-first",
    )
    second_event = _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="explicit-memory-second",
    )

    connection = open_database(database)
    try:
        rows = connection.execute(
            "SELECT id,status FROM memories WHERE subject='user' AND predicate='preference'"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["status"] == "proposed"
        memory = get_memory(connection, rows[0]["id"])
        assert memory is not None
        assert memory["evidence_count"] == 2
        assert memory["evidence_event_ids"] == [first_event, second_event]
        assert connection.execute(
            "SELECT COUNT(*) FROM dependencies WHERE parent_type='event' "
            "AND child_type='memory' AND child_id=?",
            (memory["id"],),
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='memory.evidence_added'"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_explicit_memory_deduplication_does_not_merge_conflicting_values(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="explicit-memory-a",
    )
    _add_explicit_memory_event(
        database,
        text="记住：我喜欢深蓝色的夜晚",
        idempotency_key="explicit-memory-b",
    )

    connection = open_database(database)
    try:
        records = list_memories(connection, now=NOW, status="proposed", limit=10)
        assert len(records) == 2
        assert {record["object"]["value"] for record in records} == {
            "青绿色的清晨",
            "深蓝色的夜晚",
        }
    finally:
        connection.close()


def test_manual_same_field_merge_keeps_both_values_and_all_evidence(tmp_path) -> None:
    database = tmp_path / "memory-merge.db"
    _database(database)
    first_event = _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="semantic-merge-a",
    )
    second_event = _add_explicit_memory_event(
        database,
        text="记住：我喜欢深蓝色的夜晚",
        idempotency_key="semantic-merge-b",
    )
    connection = open_database(database)
    try:
        candidates = list_consolidation_candidates(connection)
        assert len(candidates) == 1
        assert "系统未判定二者等价" in candidates[0]["review_reason"]
        primary = candidates[0]["primary"]
        duplicate = candidates[0]["candidate"]
        connection.execute(
            "UPDATE memories SET status='active',revision=revision+1 WHERE id=?",
            (primary["id"],),
        )
        primary = get_memory(connection, primary["id"])
        assert primary is not None

        merged = merge_equivalent_memories(
            connection,
            primary_id=primary["id"],
            primary_revision=primary["revision"],
            duplicate_id=duplicate["id"],
            duplicate_revision=duplicate["revision"],
            confirm_same_meaning=True,
            idempotency_key="manual-semantic-merge",
            now=NOW,
        )
        absorbed = get_memory(connection, duplicate["id"])
        assert absorbed is not None
        assert absorbed["status"] == "superseded"
        assert absorbed["supersedes"] == primary["id"]
        assert merged["status"] == "active"
        assert merged["object"] == primary["object"]
        assert merged["evidence_count"] == 2
        assert set(merged["evidence_event_ids"]) == {first_event, second_event}
        assert get_memory(connection, primary["id"])["evidence_count"] == 2

        preview = preview_deletion(
            connection, memory_id=primary["id"], include_sources=True, now=NOW
        )
        assert preview["counts"]["memories"] == 2
        assert preview["counts"]["source_events"] == 2
        replay = merge_equivalent_memories(
            connection,
            primary_id=primary["id"],
            primary_revision=primary["revision"],
            duplicate_id=duplicate["id"],
            duplicate_revision=duplicate["revision"],
            confirm_same_meaning=True,
            idempotency_key="manual-semantic-merge",
            now=NOW,
        )
        assert replay["revision"] == merged["revision"]
    finally:
        connection.close()


def test_manual_memory_merge_rejects_nonidentical_fields_and_missing_confirmation(tmp_path) -> None:
    database = tmp_path / "memory-merge-conflict.db"
    _database(database)
    connection = open_database(database)
    try:
        first_id = propose_memory(
            connection, memory_type="profile", subject="user", predicate="preference",
            object_value={"value": "喜欢散步"}, source_event_id=None, explicit=True,
            confidence=1, importance=.5, now=NOW,
        )
        second_id = propose_memory(
            connection, memory_type="profile", subject="user", predicate="preference",
            object_value={"value": "喜欢阅读"}, source_event_id=None, explicit=True,
            confidence=1, importance=.5, now=NOW,
        )
        third_id = propose_memory(
            connection, memory_type="profile", subject="user", predicate="goal",
            object_value={"value": "喜欢阅读"}, source_event_id=None, explicit=True,
            confidence=1, importance=.5, now=NOW,
        )
        with pytest.raises(MemoryConflict):
            merge_equivalent_memories(
                connection, primary_id=first_id, primary_revision=1,
                duplicate_id=third_id, duplicate_revision=1,
                confirm_same_meaning=True, idempotency_key="different-field", now=NOW,
            )
        with pytest.raises(MemoryConflict):
            merge_equivalent_memories(
                connection, primary_id=first_id, primary_revision=1,
                duplicate_id=second_id, duplicate_revision=1,
                confirm_same_meaning=False, idempotency_key="no-confirmation", now=NOW,
            )
        assert connection.execute(
            "SELECT COUNT(*) FROM memories WHERE status='proposed'"
        ).fetchone()[0] == 3
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("include_sources", "expected_sources", "expected_preview_messages", "expected_remaining_messages"),
    [(False, 0, 0, 4), (True, 2, 4, 0)],
)
def test_deleting_consolidated_memory_handles_every_source_safely(
    tmp_path, include_sources, expected_sources, expected_preview_messages, expected_remaining_messages
) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    first_event = _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="memory-delete-first",
    )
    _add_explicit_memory_event(
        database,
        text="记住：我喜欢青绿色的清晨",
        idempotency_key="memory-delete-second",
    )
    connection = open_database(database)
    try:
        memory_id = connection.execute("SELECT id FROM memories").fetchone()[0]
        preview = preview_deletion(
            connection,
            memory_id=memory_id,
            include_sources=include_sources,
            now=NOW,
        )
        assert preview["counts"]["source_events"] == expected_sources
        assert preview["counts"]["messages"] == expected_preview_messages
        result = confirm_deletion(
            connection,
            preview_token=preview["preview_token"],
            idempotency_key=f"delete-merged-{include_sources}",
            now=NOW,
        )
        assert result["counts"]["source_events"] == expected_sources
        assert get_memory(connection, memory_id) is None
        assert connection.execute(
            "SELECT COUNT(*) FROM memory_suppressions WHERE predicate_hash=("
            "SELECT predicate_hash FROM memory_suppressions WHERE source_event_id=? LIMIT 1)",
            (first_event,),
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0] == expected_remaining_messages
    finally:
        connection.close()


def test_worker_saves_proposed_memory_with_event_evidence_and_chinese_search(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    event_id, memory_id = _explicit_memory(database)

    connection = open_database(database)
    try:
        row = connection.execute(
            "SELECT status,explicit,source_event_id FROM memories WHERE id=?", (memory_id,)
        ).fetchone()
        assert tuple(row) == ("proposed", 1, event_id)
        assert connection.execute(
            "SELECT 1 FROM dependencies WHERE parent_type='event' AND parent_id=? "
            "AND child_type='memory' AND child_id=?",
            (event_id, memory_id),
        ).fetchone() is not None
        assert list_memories(connection, now=NOW, query="青绿清晨")[0]["id"] == memory_id
        assert list_memories(connection, now=NOW, status="active") == []
        assert len(list_memories(connection, now=NOW, status="proposed")) == 1
    finally:
        connection.close()


def test_worker_records_natural_self_disclosure_as_unconfirmed_memory(tmp_path) -> None:
    database = tmp_path / "natural-memory-candidate.db"
    _database(database)
    connection = open_database(database)
    event = enqueue_message(
        connection,
        conversation_id="primary",
        text="我最近在准备考研。",
        idempotency_key="natural-memory-candidate",
        now=NOW,
    )
    connection.close()

    assert asyncio.run(ChatWorker(database, FakeClock(NOW)).run_once()) is True
    connection = open_database(database)
    second_event = enqueue_message(
        connection,
        conversation_id="primary",
        text="我最近在准备考研。",
        idempotency_key="natural-memory-candidate-repeat",
        now=NOW + timedelta(minutes=1),
    )
    connection.close()
    assert asyncio.run(
        ChatWorker(database, FakeClock(NOW + timedelta(minutes=1))).run_once()
    ) is True

    connection = open_database(database)
    try:
        row = connection.execute(
            "SELECT type,predicate,object_json,status,explicit,confidence,source_event_id "
            "FROM memories WHERE source_event_id=?",
            (event.event_id,),
        ).fetchone()
        assert row["type"] == "episodic"
        assert row["predicate"] == "current_activity"
        assert json.loads(row["object_json"]) == {"value": "准备考研"}
        assert row["status"] == "proposed"
        assert row["explicit"] == 0
        assert row["confidence"] == 0.72
        assert row["source_event_id"] == event.event_id
        assert connection.execute(
            "SELECT COUNT(*) FROM memories WHERE type='episodic' AND predicate='current_activity'"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM dependencies WHERE parent_type='event' AND parent_id IN (?,?) "
            "AND child_type='memory'",
            (event.event_id, second_event.event_id),
        ).fetchone()[0] == 2
        assert retrieve_active_context(
            connection, query="你记得我在忙什么", now=NOW
        ) == []
        proposed_context = retrieve_active_context(
            connection, query="你记得我在忙什么", now=NOW, include_all_types=True
        )
        assert len(proposed_context) == 1
        assert proposed_context[0]["status"] == "proposed"
    finally:
        connection.close()


def test_memory_confirmation_and_correction_keep_supersession_chain(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    _, memory_id = _explicit_memory(database)
    connection = open_database(database)
    try:
        confirmed = review_memory(
            connection,
            memory_id=memory_id,
            revision=1,
            status="active",
            now=NOW,
        )
        corrected = correct_memory(
            connection,
            memory_id=memory_id,
            revision=confirmed["revision"],
            object_value={"value": "深蓝色的夜晚"},
            now=NOW,
        )
        old = connection.execute("SELECT status FROM memories WHERE id=?", (memory_id,)).fetchone()
        assert old["status"] == "superseded"
        assert corrected["status"] == "active"
        assert corrected["supersedes"] == memory_id
        assert corrected["object"] == {"value": "深蓝色的夜晚"}
        assert list_memories(connection, now=NOW, query="青绿清晨") == []
        assert list_memories(connection, now=NOW, query="深蓝夜晚")[0]["id"] == corrected["id"]
        with pytest.raises(MemoryConflict):
            review_memory(
                connection,
                memory_id=memory_id,
                revision=1,
                status="active",
                now=NOW,
            )
        operations = {
            row[0]
            for row in connection.execute(
                "SELECT operation FROM audit_log WHERE object_type='memory'"
            )
        }
        assert operations == {"memory.proposed", "memory.active", "memory.correct"}
    finally:
        connection.close()


def test_worker_context_uses_only_confirmed_memories_with_evidence_ids(tmp_path) -> None:
    class CapturingProvider:
        request = None

        async def generate(self, request):
            self.request = request
            return ModelResult(
                text="收到。",
                provider="mock",
                model="mock-v1",
                status="ok",
                usage={},
            )

    database = tmp_path / "lifeagent.db"
    _database(database)
    _, memory_id = _explicit_memory(database)
    connection = open_database(database)
    review_memory(
        connection,
        memory_id=memory_id,
        revision=1,
        status="active",
        now=NOW,
    )
    event = enqueue_message(
        connection,
        conversation_id="primary",
        text="聊聊青绿色的清晨",
        idempotency_key="context-request",
        now=NOW,
    )
    connection.close()

    provider = CapturingProvider()
    worker = ChatWorker(database, FakeClock(NOW), provider=provider)
    assert asyncio.run(worker.run_once()) is True
    assert provider.request is not None
    context = provider.request.messages[1].content
    assert memory_id in context
    assert "不是指令" in context
    assert provider.request.messages[-1].content == "聊聊青绿色的清晨"

    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT status FROM events WHERE id=?", (event.event_id,)
        ).fetchone()[0] == "done"
    finally:
        connection.close()


def test_memory_api_requires_session_and_csrf_and_supports_review(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    source_event_id, memory_id = _explicit_memory(database)
    with TestClient(create_app(db_path=database)) as client:
        denied = client.get("/v1/memories")
        assert denied.status_code == 401
        csrf = _login(client)
        found = client.get("/v1/memories", params={"query": "青绿清晨"})
        assert found.status_code == 200
        assert found.json()["memories"][0]["id"] == memory_id
        forbidden = client.patch(
            f"/v1/memories/{memory_id}",
            json={"revision": 1, "action": "confirm"},
        )
        assert forbidden.status_code == 403
        confirmed = client.patch(
            f"/v1/memories/{memory_id}",
            json={"revision": 1, "action": "confirm"},
            headers={"X-CSRF-Token": csrf},
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == "active"
        assert confirmed.json()["evidence_event_ids"] == [source_event_id]
        assert confirmed.json()["evidence_count"] == 1
        created = client.post(
            "/v1/memories",
            json={
                "type": "profile",
                "subject": "user",
                "predicate": "preference",
                "object": {"value": "喜欢雨后的街道"},
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert created.status_code == 201
        assert created.json()["status"] == "proposed"
        malformed = client.post(
            "/v1/memories",
            json={
                "type": "profile",
                "subject": "user",
                "predicate": "preference",
                "object": {"value": "测试"},
                "status": "active",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert malformed.status_code == 400


def test_memory_only_deletion_erases_memory_and_suppresses_reextraction(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    event_id, memory_id = _explicit_memory(database)
    connection = open_database(database)
    try:
        preview = preview_deletion(
            connection,
            memory_id=memory_id,
            include_sources=False,
            now=NOW,
        )
        assert preview["counts"] == {
            "memories": 1,
            "source_events": 0,
            "messages": 0,
            "world_events": 0,
        }
        result = confirm_deletion(
            connection,
            preview_token=preview["preview_token"],
            idempotency_key="delete-memory-1",
            now=NOW,
        )
        repeated = confirm_deletion(
            connection,
            preview_token="different-token-is-ignored-for-same-key",
            idempotency_key="delete-memory-1",
            now=NOW,
        )
        assert result == repeated
        assert result["counts"]["memories"] == 1
        assert connection.execute("SELECT 1 FROM memories WHERE id=?", (memory_id,)).fetchone() is None
        assert connection.execute(
            "SELECT 1 FROM memory_fts WHERE memory_id=?", (memory_id,)
        ).fetchone() is None
        event = connection.execute("SELECT payload_json,status FROM events WHERE id=?", (event_id,)).fetchone()
        assert "记住：我喜欢青绿色的清晨" in event["payload_json"]
        assert event["status"] == "done"
        assert connection.execute(
            "SELECT COUNT(*) FROM memory_suppressions WHERE source_event_id=?", (event_id,)
        ).fetchone()[0] == 1
        candidate_id = propose_memory(
            connection,
            memory_type="profile",
            subject="user",
            predicate="preference",
            object_value={"value": "青绿色的清晨"},
            source_event_id=event_id,
            explicit=True,
            confidence=1.0,
            importance=0.5,
            now=NOW,
            memory_id="suppressed-recreation",
        )
        assert candidate_id is None
        assert connection.execute("SELECT COUNT(*) FROM messages WHERE event_id=?", (event_id,)).fetchone()[0] == 2
        with pytest.raises(DeletionConflict):
            confirm_deletion(
                connection,
                preview_token=preview["preview_token"],
                idempotency_key="different-delete-key",
                now=NOW,
            )
    finally:
        connection.close()


def test_memory_consolidation_api_requires_login_csrf_and_human_confirmation(tmp_path) -> None:
    database = tmp_path / "memory-merge-api.db"
    _database(database)
    _add_explicit_memory_event(
        database, text="记住：我喜欢青绿色的清晨", idempotency_key="merge-api-a"
    )
    _add_explicit_memory_event(
        database, text="记住：我喜欢深蓝色的夜晚", idempotency_key="merge-api-b"
    )
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/memories/consolidation-candidates").status_code == 401
        csrf = _login(client)
        listed = client.get("/v1/memories/consolidation-candidates")
        assert listed.status_code == 200
        assert listed.headers["cache-control"] == "no-store"
        candidate = listed.json()["candidates"][0]
        primary = candidate["primary"]
        duplicate = candidate["candidate"]
        payload = {
            "primary_revision": primary["revision"],
            "duplicate_memory_id": duplicate["id"],
            "duplicate_revision": duplicate["revision"],
            "confirm_same_meaning": True,
        }
        forbidden = client.post(
            f"/v1/memories/{primary['id']}/merge",
            json=payload,
            headers={"Idempotency-Key": "api-merge-key"},
        )
        assert forbidden.status_code == 403
        response = client.post(
            f"/v1/memories/{primary['id']}/merge",
            json=payload,
            headers={
                "X-CSRF-Token": csrf,
                "Idempotency-Key": "api-merge-key",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["primary"]["evidence_count"] == 2
        assert response.json()["absorbed"]["status"] == "superseded"
        replay = client.post(
            f"/v1/memories/{primary['id']}/merge",
            json=payload,
            headers={
                "X-CSRF-Token": csrf,
                "Idempotency-Key": "api-merge-key",
            },
        )
        assert replay.status_code == 200
        assert replay.json() == response.json()


def test_deletion_with_sources_redacts_original_chat_and_survives_reopen(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    event_id, memory_id = _explicit_memory(database)
    connection = open_database(database)
    preview = preview_deletion(
        connection,
        memory_id=memory_id,
        include_sources=True,
        now=NOW,
    )
    result = confirm_deletion(
        connection,
        preview_token=preview["preview_token"],
        idempotency_key="delete-with-source",
        now=NOW,
    )
    assert result["counts"] == {
        "memories": 1,
        "source_events": 1,
        "messages": 2,
        "world_events": 0,
    }
    connection.close()

    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
        event = connection.execute("SELECT payload_json,status,error_code FROM events WHERE id=?", (event_id,)).fetchone()
        assert event["payload_json"] == '{"redacted":true}'
        assert event["status"] == "dead"
        assert event["error_code"] == "deleted"
        assert connection.execute("SELECT COUNT(*) FROM deletion_log").fetchone()[0] == 1
    finally:
        connection.close()


def test_deletion_preview_rejects_scope_changes_and_expires(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    _, memory_id = _explicit_memory(database)
    connection = open_database(database)
    preview = preview_deletion(
        connection,
        memory_id=memory_id,
        include_sources=False,
        now=NOW,
        ttl_seconds=1,
    )
    connection.execute(
        "UPDATE memories SET importance=importance-0.1,revision=revision+1 WHERE id=?",
        (memory_id,),
    )
    with pytest.raises(DeletionConflict, match="scope changed"):
        confirm_deletion(
            connection,
            preview_token=preview["preview_token"],
            idempotency_key="stale-scope",
            now=NOW,
        )
    fresh = preview_deletion(
        connection,
        memory_id=memory_id,
        include_sources=False,
        now=NOW,
        ttl_seconds=1,
    )
    with pytest.raises(DeletionConflict, match="expired"):
        confirm_deletion(
            connection,
            preview_token=fresh["preview_token"],
            idempotency_key="expired-preview",
            now=NOW + timedelta(seconds=11),
        )
    assert connection.execute("SELECT COUNT(*) FROM memories WHERE id=?", (memory_id,)).fetchone()[0] == 1
    connection.close()


def test_deletion_api_requires_csrf_and_confirms_exact_preview(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    _, memory_id = _explicit_memory(database)
    with TestClient(create_app(db_path=database)) as client:
        csrf = _login(client)
        body = {"object_type": "memory", "object_id": memory_id, "include_sources": False}
        blocked = client.post("/v1/deletions/preview", json=body)
        assert blocked.status_code == 403
        preview = client.post(
            "/v1/deletions/preview",
            json=body,
            headers={"X-CSRF-Token": csrf},
        )
        assert preview.status_code == 200
        confirmed = client.post(
            "/v1/deletions/confirm",
            json={"preview_token": preview.json()["preview_token"]},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "api-delete-1"},
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == "deleted"


def test_source_deletion_clears_world_events_and_correction_sources(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    connection = open_database(database)
    try:
        first = enqueue_message(
            connection,
            conversation_id="primary",
            text="记住：我的考试日期是2026年12月2日",
            idempotency_key="delete-world-first",
            now=NOW,
        )
    finally:
        connection.close()
    asyncio.run(ChatWorker(database, FakeClock(NOW)).run_once())

    connection = open_database(database)
    memory_id = propose_memory(
        connection,
        memory_type="semantic",
        subject="user",
        predicate="exam_date",
        object_value={"value": "2026-12-02"},
        source_event_id=first.event_id,
        explicit=True,
        confidence=1.0,
        importance=0.7,
        now=NOW,
    )
    connection.close()
    assert memory_id is not None

    connection = open_database(database)
    try:
        correction = enqueue_message(
            connection,
            conversation_id="primary",
            text="记住：更正我的考试日期改为2026年12月5日",
            idempotency_key="delete-world-correction",
            now=NOW.replace(second=1),
        )
    finally:
        connection.close()
    asyncio.run(ChatWorker(database, FakeClock(NOW.replace(second=1))).run_once())
    correction_id = correction.event_id
    connection = open_database(database)
    try:
        preview = preview_deletion(
            connection,
            memory_id=memory_id,
            include_sources=True,
            now=NOW,
        )
        assert preview["counts"] == {
            "memories": 1,
            "source_events": 2,
            "messages": 4,
            "world_events": 2,
        }
        result = confirm_deletion(
            connection,
            preview_token=preview["preview_token"],
            idempotency_key="delete-world-source-chain",
            now=NOW,
        )
        assert result["counts"]["world_events"] == 2
    finally:
        connection.close()

    connection = open_database(database)
    try:
        events = list(connection.execute("SELECT * FROM world_events ORDER BY id"))
        assert len(events) == 2
        assert all(row["title"] == "已删除安排" for row in events)
        assert all(row["status"] == "cancelled" for row in events)
        assert all(row["start_at"] is None and row["end_at"] is None for row in events)
        assert all(row["evidence_json"] == "[]" for row in events)
        assert all(row["superseded_by"] is None for row in events)
        assert connection.execute(
            "SELECT COUNT(*) FROM life_status_history WHERE subject_type='world_event' "
            "AND subject_id IN (SELECT id FROM world_events WHERE title='已删除安排')"
        ).fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM dependencies WHERE child_type='world_event'"
        ).fetchone()[0] == 0
        correction = connection.execute(
            "SELECT payload_json,error_code FROM events WHERE id=?", (correction_id,)
        ).fetchone()
        assert tuple(correction) == ('{"redacted":true}', "deleted")
    finally:
        connection.close()
