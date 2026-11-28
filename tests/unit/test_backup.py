from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.auth.sessions import issue_session
from app.clock import FakeClock
from app.growth.sources import delete_public_source
from app.life_records import delete_life_record
from app.main import create_app
from app.memory.deletion import confirm_deletion, preview_deletion
from app.memory.store import propose_memory
from app.storage.backup import (
    BackupError,
    create_encrypted_backup,
    restore_encrypted_backup,
)
from app.storage.db import SCHEMA_VERSION, migrate, open_database
from app.storage.deletion_journal import journal_path, validate_record


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
PASSPHRASE = "合成备份口令-只用于本地测试"


def _seed_database(database) -> None:
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, "合成管理员密码-本地备份测试")
        connection.execute(
            "INSERT INTO events(id,kind,source,dedupe_key,occurred_at,received_at,correlation_id,"
            "payload_json,status) VALUES ('source-event','chat.message','web','dedupe-1',?,?,"
            "'correlation-1','{\"text\":\"应删除的合成私聊\"}','done')",
            (NOW.isoformat(), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,created_at,delivery_status) "
            "VALUES ('source-message','source-event','primary','user','web','应删除的合成私聊',?,'sent')",
            (NOW.isoformat(),),
        )
        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,"
            "confidence,revision,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "source-world-event",
                "应删除的合成安排",
                "planned",
                "2026-11-30",
                "date",
                "Asia/Shanghai",
                '[{"kind":"explicit_user_statement","source_event_id":"source-event"}]',
                1.0,
                1,
                NOW.isoformat(),
            ),
        )
        connection.execute(
            "INSERT INTO life_records(id,entry_date,timezone,title,content,revision,created_at,updated_at) "
            "VALUES ('life-record-to-delete','2026-11-28','Asia/Shanghai','私人合成记录',?,1,?,?)",
            ("必须从恢复数据中彻底删除的合成日常记录", NOW.isoformat(), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO life_record_requests(idempotency_key_hash,request_hash,operation,record_id,created_at) "
            "VALUES (?,?, 'create','life-record-to-delete',?)",
            (b"r" * 32, "a" * 64, NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('event','source-event','world_event','source-world-event')"
        )
        propose_memory(
            connection,
            memory_type="profile",
            subject="user",
            predicate="preference",
            object_value={"value": "只存在于需删除数据中的偏好"},
            source_event_id="source-event",
            explicit=True,
            confidence=1.0,
            importance=0.5,
            now=NOW,
            memory_id="memory-to-delete",
        )
        connection.execute(
            "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,evidence_json,started_at) "
            "VALUES ('source-tool-run','public_read','1','args-hash','succeeded','[]',?)",
            (NOW.isoformat(),),
        )
        connection.execute(
            "INSERT INTO public_sources(id,source_url,title,excerpt,content_sha256,tool_run_id,fetched_at) "
            "VALUES ('source-to-delete','https://example.invalid/synthetic','合成资料','需删除摘录',?,'source-tool-run',?)",
            (hashlib.sha256(b"synthetic").hexdigest(), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO actions(id,event_id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('action-pending','source-event','notify','test','[]','{}','pending',?),"
            "('action-sending','source-event','notify','test','[]','{}','sending',?)",
            (NOW.isoformat(), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
            "VALUES ('outbox-pending','action-pending','web','primary','{\"text\":\"待发送隐私内容\"}',"
            "'pending',?,?),('outbox-sending','action-sending','web','primary','{\"text\":\"发送状态未知内容\"}',"
            "'sending',?,?)",
            (NOW.isoformat(), NOW.isoformat(), NOW.isoformat(), NOW.isoformat()),
        )
        issue_session(connection, NOW)
    finally:
        connection.close()


def _delete_after_backup(database) -> None:
    connection = open_database(database)
    try:
        preview = preview_deletion(
            connection,
            memory_id="memory-to-delete",
            include_sources=True,
            now=NOW,
        )
        confirm_deletion(
            connection,
            preview_token=preview["preview_token"],
            idempotency_key="delete-source-conversation",
            now=NOW,
            journal_path=journal_path(database),
        )
        delete_public_source(
            connection,
            source_id="source-to-delete",
            now=NOW,
            journal_path=journal_path(database),
        )
        delete_life_record(
            connection,
            record_id="life-record-to-delete",
            revision=1,
            idempotency_key="delete-synthetic-life-record",
            now=NOW,
        )
    finally:
        connection.close()


def test_t16_encrypted_restore_replays_deletions_and_quarantines_autonomy(tmp_path) -> None:
    database = tmp_path / "source.db"
    backup = tmp_path / "lifeagent-backup.lgb"
    restored = tmp_path / "restored" / "lifeagent.db"
    _seed_database(database)

    result = create_encrypted_backup(database, backup, passphrase=PASSPHRASE)
    assert result["schema_version"] == SCHEMA_VERSION
    assert result["status"] == "created"
    encrypted_contents = backup.read_bytes()
    assert encrypted_contents.startswith(b"LGAES001")
    assert "应删除的合成私聊".encode("utf-8") not in encrypted_contents
    _delete_after_backup(database)
    deletion_text = journal_path(database).read_text(encoding="utf-8")
    assert "life-record-to-delete" in deletion_text
    assert "必须从恢复数据中彻底删除的合成日常记录" not in deletion_text

    restored_result = restore_encrypted_backup(
        backup,
        restored,
        passphrase=PASSPHRASE,
        newer_deletion_journal=journal_path(database),
    )
    assert restored_result["status"] == "restored_quarantined"
    assert restored_result["replayed_deletions"] == 3
    assert journal_path(restored).is_file()

    connection = open_database(restored)
    try:
        assert connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchone() is None
        assert connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("SELECT COUNT(*) FROM memories WHERE id='memory-to-delete'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM messages WHERE id='source-message'").fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM life_status_history WHERE subject_id='source-world-event'"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM life_records WHERE id='life-record-to-delete'"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT request_hash,operation FROM life_record_requests "
            "WHERE record_id='life-record-to-delete'"
        ).fetchone()[:] == ("0" * 64, "redacted")
        event = connection.execute(
            "SELECT payload_json,status,error_code FROM events WHERE id='source-event'"
        ).fetchone()
        assert tuple(event) == ('{"redacted":true}', "dead", "deleted")
        assert connection.execute("SELECT COUNT(*) FROM public_sources WHERE id='source-to-delete'").fetchone()[0] == 0
        assert tuple(
            connection.execute("SELECT status,result_ref,evidence_json FROM tool_runs WHERE id='source-tool-run'").fetchone()
        ) == ("redacted", None, "[]")
        assert connection.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0
        assert connection.execute(
            "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='backup.restored' AND result='success'"
        ).fetchone()[0] == 1
        assert tuple(connection.execute("SELECT status,payload_json FROM outbox WHERE id='outbox-pending'").fetchone()) == (
            "cancelled",
            '{"redacted":true}',
        )
        assert tuple(connection.execute("SELECT status,payload_json FROM outbox WHERE id='outbox-sending'").fetchone()) == (
            "unknown",
            '{"redacted":true}',
        )
    finally:
        connection.close()

    from app.settings import load_settings

    base_settings = load_settings()
    settings = base_settings.model_copy(
        update={"autonomy": base_settings.autonomy.model_copy(update={"enabled": True})}
    )
    app = create_app(settings=settings, db_path=restored, clock=FakeClock(NOW))
    with TestClient(app) as client:
        assert app.state.restore_quarantined is True
        assert app.state.autonomy_worker.enabled is False
        assert app.state.autonomy_worker_task is None
        assert client.get("/readyz").json() == {"status": "ready"}


def test_deletion_journal_reads_legacy_v1_records_and_normalizes_to_v2() -> None:
    legacy = {
        "version": 1,
        "deletion_id": "legacy-deletion",
        "created_at": NOW.isoformat(),
        "memory_ids": [],
        "source_event_ids": [],
        "message_ids": [],
        "world_event_ids": [],
        "source_ids": [],
        "tool_run_ids": [],
    }
    normalized = validate_record(legacy)
    assert normalized["version"] == 2
    assert normalized["life_record_ids"] == []


def test_wrong_passphrase_or_tampered_backup_never_creates_restore_target(tmp_path) -> None:
    database = tmp_path / "source.db"
    backup = tmp_path / "encrypted.lgb"
    _seed_database(database)
    create_encrypted_backup(database, backup, passphrase=PASSPHRASE)

    with pytest.raises(BackupError, match="口令错误"):
        restore_encrypted_backup(backup, tmp_path / "wrong.db", passphrase="另一组错误口令-足够长度")
    assert not (tmp_path / "wrong.db").exists()

    contents = bytearray(backup.read_bytes())
    contents[-1] ^= 1
    tampered = tmp_path / "tampered.lgb"
    tampered.write_bytes(contents)
    with pytest.raises(BackupError, match="口令错误"):
        restore_encrypted_backup(tampered, tmp_path / "tampered.db", passphrase=PASSPHRASE)
    assert not (tmp_path / "tampered.db").exists()


def test_backup_rejects_existing_destination_and_short_passphrase(tmp_path) -> None:
    database = tmp_path / "source.db"
    _seed_database(database)
    with pytest.raises(BackupError, match="至少需要"):
        create_encrypted_backup(database, tmp_path / "short.lgb", passphrase="too-short")
    existing = tmp_path / "existing.lgb"
    existing.write_bytes(b"keep")
    with pytest.raises(BackupError, match="已存在"):
        create_encrypted_backup(database, existing, passphrase=PASSPHRASE)
    assert existing.read_bytes() == b"keep"
