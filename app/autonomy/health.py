from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any


def _utc_text(now: datetime) -> str:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("worker health timestamps must be timezone-aware")
    return now.astimezone(timezone.utc).isoformat(timespec="seconds")


def read_autonomy_health(connection: sqlite3.Connection) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT state,started_at,tick_in_progress,last_tick_started_at,last_tick_succeeded_at,last_error_code,"
        "last_error_at,consecutive_failures,start_count,total_ticks,updated_at "
        "FROM autonomy_worker_health WHERE worker_name='autonomy'"
    ).fetchone()
    return None if row is None else dict(row)


def record_session_started(connection: sqlite3.Connection, *, now: datetime) -> dict[str, Any]:
    timestamp = _utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "INSERT INTO autonomy_worker_health(worker_name,state,started_at,updated_at) "
            "VALUES ('autonomy','running',?,?) "
            "ON CONFLICT(worker_name) DO UPDATE SET started_at=excluded.started_at,"
            "state=CASE WHEN autonomy_worker_health.state='running' "
            "OR autonomy_worker_health.tick_in_progress=1 "
            "OR autonomy_worker_health.consecutive_failures>0 "
            "THEN 'degraded' ELSE 'running' END,"
            "last_error_code=CASE WHEN autonomy_worker_health.state='running' "
            "OR autonomy_worker_health.tick_in_progress=1 "
            "THEN 'unexpected_error' ELSE autonomy_worker_health.last_error_code END,"
            "last_error_at=CASE WHEN autonomy_worker_health.state='running' "
            "OR autonomy_worker_health.tick_in_progress=1 "
            "THEN excluded.started_at ELSE autonomy_worker_health.last_error_at END,"
            "consecutive_failures=autonomy_worker_health.consecutive_failures+CASE "
            "WHEN autonomy_worker_health.state='running' "
            "OR autonomy_worker_health.tick_in_progress=1 THEN 1 ELSE 0 END,"
            "tick_in_progress=0,"
            "start_count=autonomy_worker_health.start_count+1,updated_at=excluded.updated_at",
            (timestamp, timestamp),
        )
        result = read_autonomy_health(connection)
        assert result is not None
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def record_tick_started(connection: sqlite3.Connection, *, now: datetime) -> None:
    timestamp = _utc_text(now)
    connection.execute(
        "UPDATE autonomy_worker_health SET state='running',last_tick_started_at=?,"
        "tick_in_progress=1,total_ticks=total_ticks+1,updated_at=? WHERE worker_name='autonomy'",
        (timestamp, timestamp),
    )


def record_tick_succeeded(connection: sqlite3.Connection, *, now: datetime) -> None:
    timestamp = _utc_text(now)
    connection.execute(
        "UPDATE autonomy_worker_health SET state='running',last_tick_succeeded_at=?,"
        "tick_in_progress=0,consecutive_failures=0,updated_at=? WHERE worker_name='autonomy'",
        (timestamp, timestamp),
    )


def record_tick_failed(
    connection: sqlite3.Connection, *, error_code: str, now: datetime
) -> None:
    timestamp = _utc_text(now)
    connection.execute(
        "UPDATE autonomy_worker_health SET state='degraded',last_error_code=?,last_error_at=?,"
        "tick_in_progress=0,consecutive_failures=consecutive_failures+1,updated_at=? "
        "WHERE worker_name='autonomy'",
        (error_code, timestamp, timestamp),
    )


def record_session_stopped(connection: sqlite3.Connection, *, now: datetime) -> None:
    timestamp = _utc_text(now)
    connection.execute(
        "UPDATE autonomy_worker_health SET state='stopped',updated_at=? "
        "WHERE worker_name='autonomy'",
        (timestamp,),
    )
