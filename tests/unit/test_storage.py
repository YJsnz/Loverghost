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
            "SELECT version FROM schema_migrations"
        ).fetchone()["version"] == 1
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
