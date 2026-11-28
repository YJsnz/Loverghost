import sqlite3

import pytest

from app.storage.db import migrate, open_database


def test_migration_is_repeatable_and_enables_wal(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert migrate(connection) is True
        assert migrate(connection) is False
        assert connection.execute(
            "SELECT MAX(version) AS version FROM schema_migrations"
        ).fetchone()["version"] == 10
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
        ).fetchone()[0] == 10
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
        ).fetchone()[0] == 10
        assert connection.execute(
            "SELECT restore_quarantined,restore_source FROM runtime_controls WHERE id=1"
        ).fetchone()[:] == (0, None)
        assert migrate(connection) is False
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
