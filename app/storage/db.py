from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 1
DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "spec" / "schema.sql"


def open_database(path: str | Path) -> sqlite3.Connection:
    db_path = str(path)
    if db_path != ":memory:":
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(db_path, timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    if db_path != ":memory:":
        connection.execute("PRAGMA journal_mode = WAL")
    return connection


def migrate(
    connection: sqlite3.Connection,
    schema_path: str | Path = DEFAULT_SCHEMA_PATH,
) -> bool:
    """Apply the initial idempotent schema; return True only when it was applied."""
    has_migrations = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if has_migrations:
        applied = connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?",
            (SCHEMA_VERSION,),
        ).fetchone()
        if applied:
            return False
        raise RuntimeError("schema_migrations exists without the supported schema version")

    schema = Path(schema_path).read_text(encoding="utf-8")
    try:
        connection.executescript(f"BEGIN IMMEDIATE;\n{schema}")
        applied_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        connection.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, applied_at),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return True
