import sqlite3
from datetime import datetime, timezone

import pytest

from app.storage.db import SCHEMA_VERSION, migrate, open_database


def test_migration_is_repeatable_and_enables_wal(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert migrate(connection) is True
        assert migrate(connection) is False
        assert connection.execute(
            "SELECT MAX(version) AS version FROM schema_migrations"
        ).fetchone()["version"] == SCHEMA_VERSION
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_sessions'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='deletion_previews'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_event_requests'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='intention_requests'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='public_sources'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='life_status_history'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='life_records'"
        ).fetchone() is not None
        assert connection.execute(
            "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
        ).fetchone()[0] == 0
        admin_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(admin_accounts)")
        }
        assert admin_columns == {
            "id",
            "password_salt",
            "password_hash",
            "created_at",
            "updated_at",
        }

        connection.execute(
            "INSERT INTO admin_accounts VALUES (?, ?, ?, ?, ?)",
            ("admin", b"s" * 16, b"h" * 32, "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO auth_sessions VALUES (?, ?, ?, ?, NULL)",
            (b"t" * 32, b"c" * 32, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO auth_sessions VALUES (?, ?, ?, ?, NULL)",
                (b"x", b"c" * 32, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"),
            )
    finally:
        connection.close()


def test_migration_rolls_back_all_schema_changes_on_failure(tmp_path) -> None:
    schema_path = tmp_path / "broken.sql"
    schema_path.write_text(
        "CREATE TABLE partial_change(id INTEGER);\nINVALID SQL;\n",
        encoding="utf-8",
    )
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            migrate(connection, schema_path)
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='partial_change'"
        ).fetchone() is None
    finally:
        connection.close()


def test_migration_upgrades_existing_schema_version(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        assert migrate(connection, target_version=1) is True
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == 1

        assert migrate(connection) is True
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == SCHEMA_VERSION
    finally:
        connection.close()


def test_learning_competition_migration_preserves_decisions_and_links_task(tmp_path) -> None:
    from app.growth.learning import create_learning_task

    connection = open_database(tmp_path / "learning-decision-migration.db")
    now = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    try:
        migrate(connection, target_version=17)
        connection.execute(
            "INSERT INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
            "VALUES ('old-reminder',NULL,'intention_reminder','legacy_decision',?)",
            (now.isoformat(),),
        )
        assert migrate(connection) is True
        assert tuple(connection.execute(
            "SELECT action,reason_code FROM cognitive_decisions WHERE id='old-reminder'"
        ).fetchone()) == ("intention_reminder", "legacy_decision")

        task = create_learning_task(
            connection,
            goal="合成迁移任务",
            goal_value=0.8,
            knowledge_gap=0.7,
            loss_previous=0.0,
            loss_recent=0.0,
            estimated_cost_micro=100,
            idempotency_key="migration-learning-task",
            now=now,
        )
        connection.execute(
            "INSERT INTO cognitive_decisions(id,thought_id,learning_task_id,action,reason_code,created_at) "
            "VALUES ('learning-choice',NULL,?,'learning_practice','selected',?)",
            (task["id"], now.isoformat()),
        )
        connection.execute(
            "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,evidence_json,created_at,updated_at) "
            "VALUES ('care-source','近期安排','motivation.care','关心安排','{}',2,'proposed','[]',?,?)",
            (now.isoformat(), now.isoformat()),
        )
        connection.execute(
            "INSERT INTO cognitive_decisions(id,thought_id,intention_id,action,reason_code,created_at) "
            "VALUES ('followup-choice',NULL,'care-source','world_followup','selected',?)",
            (now.isoformat(),),
        )
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute("DELETE FROM learning_tasks WHERE id=?", (task["id"],))
        connection.execute("DELETE FROM intentions WHERE id='care-source'")
        assert connection.execute(
            "SELECT COUNT(*) FROM cognitive_decisions WHERE id IN ('learning-choice','followup-choice')"
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_migration_upgrades_version_8_runtime_controls(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent-v8.db")
    try:
        migrate(connection, target_version=8)
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='runtime_controls'"
        ).fetchone() is None
        assert migrate(connection) is True
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == SCHEMA_VERSION
        assert connection.execute(
            "SELECT restore_quarantined,restore_source FROM runtime_controls WHERE id=1"
        ).fetchone()[:] == (0, None)
        assert migrate(connection) is False
    finally:
        connection.close()


def test_life_record_chat_consent_migration_defaults_existing_records_to_denied(tmp_path) -> None:
    connection = open_database(tmp_path / "life-record-consent-migration.db")
    try:
        migrate(connection, target_version=16)
        connection.execute(
            "INSERT INTO life_records(id,entry_date,timezone,title,content,revision,created_at,updated_at) "
            "VALUES ('legacy-record','2026-11-29','Asia/Hong_Kong','旧记录','合成正文',1,?,?)",
            ("2026-11-29T00:00:00+00:00", "2026-11-29T00:00:00+00:00"),
        )
        assert migrate(connection) is True
        assert connection.execute(
            "SELECT conversation_use_enabled FROM life_records WHERE id='legacy-record'"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == SCHEMA_VERSION
    finally:
        connection.close()


def test_migration_rejects_gapped_version_history(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES (2, '2026-01-01T00:00:00Z')"
        )
        with pytest.raises(RuntimeError, match="version gap"):
            migrate(connection)
    finally:
        connection.close()


def test_research_discovery_migration_preserves_legacy_url_tasks(tmp_path) -> None:
    connection = open_database(tmp_path / "research-discovery-migration.db")
    now = "2026-11-29T12:00:00+00:00"
    try:
        migrate(connection, target_version=19)
        connection.execute(
            "INSERT INTO world_events(id,title,status,time_precision,timezone,evidence_json,confidence,updated_at) "
            "VALUES ('discovery-world','合成计划','planned','unknown','UTC','[]',1,?)",
            (now,),
        )
        connection.execute(
            "INSERT INTO thought_pool(id,kind,status,source_world_id,source_revision,priority,note,"
            "next_activation_at,expires_at,created_at,updated_at) "
            "VALUES ('discovery-thought','question','open','discovery-world',1,0.5,'合成问题',?,?,?,?)",
            (now, now, now, now),
        )
        connection.execute(
            "INSERT INTO cognitive_research(id,request_hash,thought_id,question,urls_json,status,created_at,updated_at) "
            "VALUES ('legacy-research','legacy-hash','discovery-thought','旧问题',?,'queued',?,?)",
            ('["https://example.org"]', now, now),
        )
        assert migrate(connection) is True
        assert connection.execute(
            "SELECT source_mode,urls_json FROM cognitive_research WHERE id='legacy-research'"
        ).fetchone()[:] == ("provided_urls", '["https://example.org"]')

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO cognitive_research(id,request_hash,thought_id,question,urls_json,source_mode,status,created_at,updated_at) "
                "VALUES ('invalid-source-mode','invalid-hash','discovery-thought','问题','[]','model_generated','queued',?,?)",
                (now, now),
            )
    finally:
        connection.close()


def test_migration_tracks_existing_world_event_sources(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection, target_version=5)
        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,end_at,time_precision,timezone,"
            "evidence_json,confidence,revision,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                "world-event-1",
                "合成安排",
                "planned",
                "2026-12-15",
                None,
                "date",
                "Asia/Shanghai",
                '[{"kind":"explicit_user_statement","source_event_id":"source-event-1"}]',
                1.0,
                1,
                "2026-05-01T00:00:00+00:00",
            ),
        )
        assert migrate(connection) is True
        row = connection.execute(
            "SELECT parent_type,parent_id,child_type,child_id FROM dependencies"
        ).fetchone()
        assert tuple(row) == ("event", "source-event-1", "world_event", "world-event-1")
    finally:
        connection.close()


def test_life_status_history_baselines_legacy_rows_and_tracks_new_changes(tmp_path) -> None:
    connection = open_database(tmp_path / "life-status-history.db")
    try:
        migrate(connection, target_version=14)
        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,"
            "confidence,revision,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "legacy-event",
                "旧安排",
                "planned",
                "2026-05-01",
                "date",
                "Asia/Shanghai",
                "[]",
                1.0,
                4,
                "2026-04-01T00:00:00+00:00",
            ),
        )
        connection.execute(
            "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,evidence_json,"
            "revision,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                "legacy-intention",
                "旧待办",
                "user",
                "合成目标",
                "{}",
                2,
                "ready",
                "[]",
                3,
                "2026-04-01T00:00:00+00:00",
                "2026-04-02T00:00:00+00:00",
            ),
        )
        migrate(connection)
        baseline_rows = list(
            connection.execute(
                "SELECT subject_type,subject_id,status,revision,record_kind,recorded_at "
                "FROM life_status_history ORDER BY subject_type"
            )
        )
        assert [(row["subject_type"], row["subject_id"], row["status"], row["revision"], row["record_kind"])
                for row in baseline_rows] == [
            ("intention", "legacy-intention", "ready", 3, "baseline"),
            ("world_event", "legacy-event", "planned", 4, "baseline"),
        ]
        assert baseline_rows[0]["recorded_at"] != "2026-04-02T00:00:00+00:00"
        assert baseline_rows[1]["recorded_at"] != "2026-04-01T00:00:00+00:00"

        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,"
            "confidence,revision,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "new-event",
                "新安排",
                "planned",
                "2026-05-02",
                "date",
                "Asia/Shanghai",
                "[]",
                1.0,
                1,
                "2026-05-01T00:00:00+00:00",
            ),
        )
        connection.execute(
            "UPDATE world_events SET status='completed',revision=2,updated_at=? WHERE id=?",
            ("2026-05-02T01:00:00+00:00", "new-event"),
        )
        history = list(
            connection.execute(
                "SELECT previous_status,status,revision,record_kind,recorded_at "
                "FROM life_status_history WHERE subject_id='new-event' ORDER BY recorded_at"
            )
        )
        assert [(row["previous_status"], row["status"], row["revision"], row["record_kind"])
                for row in history] == [
            (None, "planned", 1, "created"),
            ("planned", "completed", 2, "changed"),
        ]
        assert history[1]["recorded_at"] == "2026-05-02T01:00:00+00:00"
    finally:
        connection.close()
