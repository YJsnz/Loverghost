from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 32
INITIAL_SCHEMA_VERSION = 1
DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "spec" / "schema.sql"
DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
MIGRATIONS = {
    2: DEFAULT_MIGRATIONS_DIR / "0002_auth_sessions.sql",
    3: DEFAULT_MIGRATIONS_DIR / "0003_memory_controls.sql",
    4: DEFAULT_MIGRATIONS_DIR / "0004_idempotent_deletion.sql",
    5: DEFAULT_MIGRATIONS_DIR / "0005_world_event_versions.sql",
    6: DEFAULT_MIGRATIONS_DIR / "0006_world_event_dependencies.sql",
    7: DEFAULT_MIGRATIONS_DIR / "0007_intention_idempotency.sql",
    8: DEFAULT_MIGRATIONS_DIR / "0008_growth_records.sql",
    9: DEFAULT_MIGRATIONS_DIR / "0009_runtime_controls.sql",
    10: DEFAULT_MIGRATIONS_DIR / "0010_cognition.sql",
    11: DEFAULT_MIGRATIONS_DIR / "0011_research.sql",
    12: DEFAULT_MIGRATIONS_DIR / "0012_cognitive_action_arbitration.sql",
    13: DEFAULT_MIGRATIONS_DIR / "0013_research_share_decision.sql",
    14: DEFAULT_MIGRATIONS_DIR / "0014_intention_reminder_competition.sql",
    15: DEFAULT_MIGRATIONS_DIR / "0015_life_status_history.sql",
    16: DEFAULT_MIGRATIONS_DIR / "0016_user_life_records.sql",
    17: DEFAULT_MIGRATIONS_DIR / "0017_life_record_chat_consent.sql",
    18: DEFAULT_MIGRATIONS_DIR / "0018_learning_candidate_competition.sql",
    19: DEFAULT_MIGRATIONS_DIR / "0019_world_followup_competition.sql",
    20: DEFAULT_MIGRATIONS_DIR / "0020_research_source_discovery.sql",
    21: DEFAULT_MIGRATIONS_DIR / "0021_proactive_message_drafts.sql",
    22: DEFAULT_MIGRATIONS_DIR / "0022_emotional_continuity.sql",
    23: DEFAULT_MIGRATIONS_DIR / "0023_research_followup_thoughts.sql",
    24: DEFAULT_MIGRATIONS_DIR / "0024_affective_sources.sql",
    25: DEFAULT_MIGRATIONS_DIR / "0025_skill_practice_records.sql",
    26: DEFAULT_MIGRATIONS_DIR / "0026_autonomy_worker_health.sql",
    27: DEFAULT_MIGRATIONS_DIR / "0027_conversation_followups.sql",
    28: DEFAULT_MIGRATIONS_DIR / "0028_life_planning_proposals.sql",
    29: DEFAULT_MIGRATIONS_DIR / "0029_route_estimate_cache.sql",
    30: DEFAULT_MIGRATIONS_DIR / "0030_calendar_reminders.sql",
    31: DEFAULT_MIGRATIONS_DIR / "0031_source_publication_date.sql",
    32: DEFAULT_MIGRATIONS_DIR / "0032_weekly_digest.sql",
}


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
    migrations: dict[int, str | Path] = MIGRATIONS,
    target_version: int = SCHEMA_VERSION,
) -> bool:
    """Apply each missing migration transactionally; return whether anything changed."""
    if target_version < INITIAL_SCHEMA_VERSION or target_version > SCHEMA_VERSION:
        raise ValueError("target_version is outside the supported schema range")

    migration_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if migration_table:
        applied_versions = [
            row[0]
            for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]
        if not applied_versions:
            raise RuntimeError("schema_migrations exists without an applied version")
        current_version = applied_versions[-1]
        if applied_versions != list(range(1, current_version + 1)):
            raise RuntimeError("schema_migrations contains a version gap")
    else:
        current_version = 0

    if current_version > SCHEMA_VERSION:
        raise RuntimeError("database schema is newer than this application")

    applied_any = False
    for version in range(current_version + 1, target_version + 1):
        if version == INITIAL_SCHEMA_VERSION:
            migration_path = Path(schema_path)
        else:
            try:
                migration_path = Path(migrations[version])
            except KeyError as exc:
                raise RuntimeError(f"missing migration for schema version {version}") from exc
        script = migration_path.read_text(encoding="utf-8")
        try:
            connection.executescript(f"BEGIN IMMEDIATE;\n{script}")
            applied_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            connection.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, applied_at),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        applied_any = True
    return applied_any
