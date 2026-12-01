from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from app import cli
from app.chat.store import enqueue_message
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.memory.seed_import import (
    SeedImportError,
    import_memory_seed,
    load_memory_seed,
    preview_memory_seed_import,
)
from app.memory.store import _insert_memory, predicate_hash, retrieve_active_context
from app.providers.base import ModelResult
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


def _record(
    record_id: str,
    *,
    memory_type: str = "profile",
    predicate: str = "school",
    text: str = "合成私密正文",
    status: str = "active",
    expires_at: str | None = None,
) -> dict:
    return {
        "id": record_id,
        "type": memory_type,
        "subject": "user",
        "predicate": predicate,
        "object_json": {
            "text": text,
            "category": "identity",
            "origin": "synthetic_test",
            "observed_date": "2026-11-28",
            "source_quality": "historical_summary",
            "verification": "unverified",
        },
        "source_event_id": None,
        "explicit": 0,
        "confidence": 0.8,
        "importance": 0.7,
        "valid_from": None,
        "valid_to": None,
        "expires_at": expires_at,
        "status": status,
        "supersedes": None,
        "sensitivity": "personal",
        "created_at": None,
        "updated_at": None,
        "revision": 1,
    }


def _seed(tmp_path, records: list[dict]):
    path = tmp_path / "seed.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "seed_id": "synthetic-seed-v1",
                "snapshot_date": "2026-11-28",
                "subject": "user",
                "import_policy": "metadata only; never execute",
                "source": "synthetic test data",
                "records": records,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return load_memory_seed(path)


def _database(path):
    connection = open_database(path)
    migrate(connection)
    return connection


def test_preview_reports_aggregate_conflicts_expiry_and_never_returns_memory_text(tmp_path) -> None:
    seed = _seed(
        tmp_path,
        [
            _record("synthetic-001", text="private-value-A"),
            _record("synthetic-002", text="private-value-B", status="proposed"),
            _record(
                "synthetic-003",
                memory_type="episodic",
                predicate="event",
                text="private-value-C",
                expires_at="2025-01-01T00:00:00Z",
            ),
        ],
    )
    connection = _database(tmp_path / "lifeagent.db")
    try:
        report = preview_memory_seed_import(connection, seed, now=NOW)
        serialized = json.dumps(report, ensure_ascii=False)
        assert report["records"]["total"] == 3
        assert report["records"]["planned"] == 3
        assert report["records"]["expired"] == 1
        assert report["records"]["active_downgraded_to_proposed"] == 1
        assert report["conflict_groups"] == [
            {"record_ids": ["synthetic-001", "synthetic-002"], "resolution": "keep_proposed"}
        ]
        assert "private-value" not in serialized
    finally:
        connection.close()


def test_import_is_idempotent_keeps_proposals_and_expired_out_of_retrieval_after_restart(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    connection = _database(database)
    seed = _seed(
        tmp_path,
        [
            _record("synthetic-101", predicate="preference", text="偏好内容", memory_type="profile"),
            _record("synthetic-102", predicate="uncertain", text="未核实内容", status="proposed"),
            _record(
                "synthetic-103",
                memory_type="episodic",
                predicate="old_event",
                text="过期历史",
                expires_at="2025-01-01T00:00:00Z",
            ),
        ],
    )
    first = import_memory_seed(connection, seed, now=NOW)
    second = import_memory_seed(connection, seed, now=NOW)
    assert first["records"]["imported"] == 3
    assert second["records"]["imported"] == 0
    assert second["records"]["existing_protected"] == 3
    connection.close()

    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 3
        rows = {
            row["id"]: row
            for row in connection.execute("SELECT * FROM memories")
        }
        assert rows["synthetic-101"]["explicit"] == 0
        assert rows["synthetic-101"]["source_event_id"] is None
        assert rows["synthetic-101"]["status"] == "active"
        assert rows["synthetic-101"]["sensitivity"] == "personal"
        assert rows["synthetic-101"]["created_at"] == "2026-11-28T12:00:00.000000+00:00"
        assert rows["synthetic-102"]["status"] == "proposed"
        assert rows["synthetic-103"]["expires_at"] == "2025-01-01T00:00:00.000000+00:00"
        assert connection.execute(
            "SELECT COUNT(*) FROM memory_fts WHERE memory_id='synthetic-101'"
        ).fetchone()[0] == 1
        assert len(retrieve_active_context(connection, query="偏好", now=NOW)) == 1
        assert retrieve_active_context(connection, query="未核实", now=NOW) == []
        assert retrieve_active_context(connection, query="过期历史", now=NOW) == []
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='memory.seed_import'"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_imported_seed_memory_reaches_cross_session_chat_context(tmp_path) -> None:
    class CapturingProvider:
        provider = "mock"
        model_id = "mock-v1"

        def __init__(self) -> None:
            self.request = None

        async def generate(self, request):
            self.request = request
            return ModelResult(
                text="我找到了你保存的历史摘要。",
                provider=self.provider,
                model=self.model_id,
                status="ok",
                usage={},
            )

    database = tmp_path / "memory-chat-context.db"
    connection = _database(database)
    seed = _seed(
        tmp_path,
        [_record("synthetic-school-memory", predicate="school", text="合成示例大学")],
    )
    import_memory_seed(connection, seed, now=NOW)
    event = enqueue_message(
        connection,
        conversation_id="primary",
        text="你记得我之前说在哪读书吗？",
        idempotency_key="memory-recall-question",
        now=NOW,
    )
    connection.close()

    provider = CapturingProvider()
    assert asyncio.run(ChatWorker(database, FakeClock(NOW), provider=provider).run_once()) is True
    assert provider.request is not None
    context = "\n".join(message.content for message in provider.request.messages)
    assert "合成示例大学" in context
    assert "synthetic-school-memory" in context
    assert '"recorded_at"' in context
    assert event.event_id not in context


def test_import_respects_deletion_tombstones_and_suppression_hashes(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    seed = _seed(
        tmp_path,
        [
            _record("synthetic-deleted", predicate="deleted_fact"),
            _record("synthetic-suppressed", predicate="suppressed_fact"),
        ],
    )
    connection.execute(
        "INSERT INTO deletion_log(id,scope_hash,object_refs_json,created_at) VALUES (?,?,?,?)",
        ("deletion-1", "hash", json.dumps({"memories": ["synthetic-deleted"]}), "2026-11-28T12:00:00Z"),
    )
    connection.execute(
        "INSERT INTO deletion_log(id,scope_hash,object_refs_json,created_at) VALUES (?,?,?,?)",
        ("deletion-2", "hash", json.dumps({"source_ids": ["removed-source"]}), "2026-11-28T12:00:00Z"),
    )
    connection.execute(
        "INSERT INTO memory_suppressions(source_event_id,predicate_hash,created_at) VALUES (?,?,?)",
        ("real-source-event", predicate_hash("user", "suppressed_fact"), "2026-11-28T12:00:00Z"),
    )
    report = import_memory_seed(connection, seed, now=NOW)
    assert report["records"]["imported"] == 0
    assert report["records"]["deletion_tombstones"] == 1
    assert report["records"]["suppressed"] == 1
    assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
    connection.close()


def test_existing_user_revision_and_conflicting_active_fact_take_precedence(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    _insert_memory(
        connection,
        memory_id="synthetic-protected",
        memory_type="profile",
        subject="user",
        predicate="school",
        object_value={"text": "用户后来更正的内容"},
        source_event_id=None,
        explicit=True,
        confidence=1.0,
        importance=0.9,
        status="active",
        now=NOW,
    )
    connection.execute("UPDATE memories SET revision=7 WHERE id='synthetic-protected'")
    seed = _seed(
        tmp_path,
        [
            _record("synthetic-protected", text="旧导入内容"),
            _record("synthetic-new-conflict", text="另一条学校事实"),
        ],
    )
    report = import_memory_seed(connection, seed, now=NOW)
    assert report["records"]["existing_protected"] == 1
    assert report["records"]["active_downgraded_to_proposed"] == 1
    protected = connection.execute(
        "SELECT object_json,status,revision,explicit FROM memories WHERE id='synthetic-protected'"
    ).fetchone()
    assert json.loads(protected["object_json"]) == {"text": "用户后来更正的内容"}
    assert tuple(protected)[1:] == ("active", 7, 1)
    assert connection.execute(
        "SELECT status FROM memories WHERE id='synthetic-new-conflict'"
    ).fetchone()[0] == "proposed"
    connection.close()


def test_import_rolls_back_all_rows_when_audit_write_fails(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    seed = _seed(
        tmp_path,
        [
            _record("synthetic-rollback-1", predicate="a"),
            _record("synthetic-rollback-2", predicate="b"),
        ],
    )
    connection.execute(
        "CREATE TRIGGER reject_seed_audit BEFORE INSERT ON audit_log "
        "WHEN NEW.operation='memory.seed_import' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
    )
    with pytest.raises(Exception):
        import_memory_seed(connection, seed, now=NOW)
    assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 0
    connection.close()


def test_loader_rejects_duplicate_ids_and_nonzero_explicit_without_echoing_text(tmp_path) -> None:
    path = tmp_path / "invalid.json"
    first = _record("synthetic-invalid", text="do-not-print-this-secret")
    second = _record("synthetic-invalid", text="do-not-print-this-secret")
    payload = {
        "schema_version": 1,
        "seed_id": "synthetic-seed-v1",
        "snapshot_date": "2026-11-28",
        "subject": "user",
        "import_policy": "ignored metadata",
        "source": "synthetic test",
        "records": [first, second],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SeedImportError, match="seed_file_invalid") as error:
        load_memory_seed(path)
    assert "do-not-print-this-secret" not in str(error.value)

    payload["records"] = [dict(first, explicit=1)]
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SeedImportError, match="seed_file_invalid"):
        load_memory_seed(path)

    payload["records"] = [dict(first, expires_at="2026-11-28T12:00:00")]
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SeedImportError, match="seed_file_invalid"):
        load_memory_seed(path)


def test_seed_deleted_status_is_never_reintroduced_as_a_database_row(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    seed = _seed(tmp_path, [_record("synthetic-deleted-status", status="deleted")])
    report = import_memory_seed(connection, seed, now=NOW)
    assert report["records"]["seed_marked_deleted"] == 1
    assert report["records"]["imported"] == 0
    assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
    connection.close()


def test_cli_defaults_to_private_data_dry_run_and_apply_is_explicit(tmp_path, capsys) -> None:
    database = tmp_path / "lifeagent.db"
    connection = _database(database)
    connection.close()
    _seed(tmp_path, [_record("synthetic-cli", predicate="cli_fact", text="do-not-print-this-secret")])
    seed_path = tmp_path / "seed.json"

    assert cli.main(["import-memory-seed", "--file", str(seed_path), "--db", str(database)]) == 0
    dry_run_output = capsys.readouterr().out
    assert '"mode": "dry_run"' in dry_run_output
    assert "do-not-print-this-secret" not in dry_run_output
    connection = open_database(database)
    assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
    connection.close()

    assert cli.main(
        ["import-memory-seed", "--file", str(seed_path), "--db", str(database), "--apply"]
    ) == 0
    applied_output = capsys.readouterr().out
    assert '"mode": "applied"' in applied_output
    assert "do-not-print-this-secret" not in applied_output
    connection = open_database(database)
    assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 1
    connection.close()
