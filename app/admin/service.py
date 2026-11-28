from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


EXPORT_TABLES = (
    "cognitive_research",
    "cognitive_policy",
    "cognitive_feedback_cursor",
    "thought_pool",
    "thought_associations",
    "cognitive_drives",
    "cognitive_decisions",
    "events",
    "messages",
    "memories",
    "memory_fts",
    "memory_suppressions",
    "dependencies",
    "state_snapshots",
    "world_events",
    "life_status_history",
    "life_records",
    "world_event_requests",
    "approvals",
    "intentions",
    "intention_requests",
    "actions",
    "outbox",
    "tool_runs",
    "public_sources",
    "growth_requests",
    "growth_mutation_requests",
    "learning_tasks",
    "learning_task_attempts",
    "skills",
    "experiences",
    "feedback",
    "feedback_requests",
    "autonomy_category_blocks",
    "autonomy_feedback_stats",
    "budget_periods",
    "model_calls",
    "settings",
    "audit_log",
    "deletion_log",
)


class ExportTooLarge(ValueError):
    pass


def _status_counts(connection: sqlite3.Connection, table: str) -> dict[str, int]:
    rows = connection.execute(f"SELECT status,COUNT(*) AS count FROM {table} GROUP BY status")
    return {row["status"]: row["count"] for row in rows}


def get_overview(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    timezone_name: str,
    worker_status: dict[str, bool],
    autonomy_required: bool,
    management_status: dict[str, object],
    effective_daily_budget_micro: int | None = None,
    effective_monthly_budget_micro: int | None = None,
) -> dict[str, object]:
    local_now = now.astimezone(ZoneInfo(timezone_name))
    utc_now = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
    periods = (("day", local_now.date().isoformat()), ("month", local_now.strftime("%Y-%m")))
    budgets: list[dict[str, object]] = []
    for period_type, period_key in periods:
        row = connection.execute(
            "SELECT limit_micro,used_micro,reserved_micro,uncertain_micro FROM budget_periods "
            "WHERE period_type=? AND period_key=?",
            (period_type, period_key),
        ).fetchone()
        configured_limit = (
            effective_daily_budget_micro
            if period_type == "day"
            else effective_monthly_budget_micro
        )
        effective_limit = (
            configured_limit
            if configured_limit is not None
            else row["limit_micro"] if row else 0
        )
        budgets.append({
            "period_type": period_type,
            "period_key": period_key,
            "limit_micro": row["limit_micro"] if row else 0,
            "effective_limit_micro": effective_limit,
            "used_micro": row["used_micro"] if row else 0,
            "reserved_micro": row["reserved_micro"] if row else 0,
            "uncertain_micro": row["uncertain_micro"] if row else 0,
        })
    migration_row = connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    quarantine = connection.execute(
        "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
    ).fetchone()
    healthy = worker_status.get("chat", False) and (
        not autonomy_required or worker_status.get("autonomy", False)
    )
    management = {
        **management_status,
        "active_memory_count": connection.execute(
            "SELECT COUNT(*) FROM memories WHERE status='active' "
            "AND (expires_at IS NULL OR expires_at>?) "
            "AND (valid_from IS NULL OR valid_from<=?) "
            "AND (valid_to IS NULL OR valid_to>?)",
            (utc_now, utc_now, utc_now),
        ).fetchone()[0],
        "active_intention_count": connection.execute(
            "SELECT COUNT(*) FROM intentions WHERE status IN "
            "('proposed','ready','running','waiting','blocked','paused')"
        ).fetchone()[0],
    }
    return {
        "status": "ready" if healthy else "degraded",
        "schema_version": int(migration_row[0] or 0),
        "restore_quarantined": bool(quarantine[0]) if quarantine else False,
        "workers": worker_status,
        "budgets": budgets,
        "events": _status_counts(connection, "events"),
        "outbox": _status_counts(connection, "outbox"),
        "tool_runs": _status_counts(connection, "tool_runs"),
        "model_calls": _status_counts(connection, "model_calls"),
        "management": management,
    }


def list_audit(connection: sqlite3.Connection, limit: int) -> list[dict[str, object]]:
    rows = connection.execute(
        "SELECT id,actor,operation,object_type,object_id,correlation_id,result,created_at "
        "FROM audit_log ORDER BY created_at DESC,id DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in rows]


def build_data_export(
    connection: sqlite3.Connection,
    *,
    generated_at: str,
    schema_version: int,
    max_bytes: int,
) -> bytes:
    parts: list[bytes] = []
    size = 0

    def append(value: bytes) -> None:
        nonlocal size
        size += len(value)
        if size > max_bytes:
            raise ExportTooLarge
        parts.append(value)

    append(b'{"format":"lifeagent.personal-data.v1","generated_at":')
    append(json.dumps(generated_at, ensure_ascii=False).encode("utf-8"))
    append(b',"schema_version":')
    append(str(schema_version).encode("ascii"))
    append(b',"tables":{')
    first_table = True
    for table in EXPORT_TABLES:
        if not first_table:
            append(b",")
        first_table = False
        append(json.dumps(table).encode("ascii"))
        append(b":[")
        columns = [
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})")
            if not (table == "model_calls" and row["name"] == "provider_request_id")
        ]
        column_list = ",".join(f'"{column}"' for column in columns)
        first_row = True
        for row in connection.execute(f"SELECT {column_list} FROM {table}"):
            if not first_row:
                append(b",")
            first_row = False
            record = {
                key: ({"$binary_hex": value.hex()} if isinstance(value, bytes) else value)
                for key, value in dict(row).items()
            }
            append(
                json.dumps(
                    record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
            )
        append(b"]")
    append(b"}}")
    return b"".join(parts)
