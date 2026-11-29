from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo


_SNAPSHOT_PREFIX = "development_consolidation:"
_MAX_DAILY_EXPERIENCES = 1000


class _ExperienceLimitExceeded(Exception):
    pass


def _utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _valid_evidence(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list) or len(value) > 16:
        return []
    evidence: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        kind, identifier = item.get("kind"), item.get("id")
        if (
            isinstance(kind, str) and kind.strip() and len(kind.strip()) <= 80
            and isinstance(identifier, str) and identifier.strip() and len(identifier.strip()) <= 160
        ):
            evidence.append({"kind": kind.strip(), "id": identifier.strip()})
    return evidence


def _source_records(
    connection: sqlite3.Connection,
    *,
    start: str,
    end: str,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT e.id,e.features_json,e.outcome_json,u.id AS tool_run_id,u.status AS tool_status,"
        "u.result_ref,u.evidence_json FROM experiences e "
        "JOIN tool_runs u ON u.id=json_extract(e.outcome_json,'$.tool_run_id') "
        "WHERE e.created_at>=? AND e.created_at<? ORDER BY e.created_at,e.id LIMIT ?",
        (start, end, _MAX_DAILY_EXPERIENCES + 1),
    ).fetchall()
    if len(rows) > _MAX_DAILY_EXPERIENCES:
        raise _ExperienceLimitExceeded

    records: list[dict[str, Any]] = []
    for row in rows:
        try:
            features = json.loads(row["features_json"])
            outcome = json.loads(row["outcome_json"])
            raw_evidence = json.loads(row["evidence_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(features, dict) or not isinstance(outcome, dict):
            continue
        task_id = features.get("learning_task_id")
        tool_run_id = outcome.get("tool_run_id")
        result = outcome.get("outcome")
        if (
            not isinstance(task_id, str)
            or not task_id
            or tool_run_id != row["tool_run_id"]
            or result not in {"succeeded", "failed"}
            or row["tool_status"] != result
        ):
            continue
        attempt = connection.execute(
            "SELECT task_id,outcome FROM learning_task_attempts WHERE tool_run_id=?",
            (tool_run_id,),
        ).fetchone()
        if attempt is None or attempt["task_id"] != task_id or attempt["outcome"] != result:
            continue
        evidence = _valid_evidence(raw_evidence)
        if result == "succeeded" and (not isinstance(row["result_ref"], str) or not row["result_ref"].strip() or not evidence):
            continue
        records.append(
            {
                "experience_id": row["id"],
                "learning_task_id": task_id,
                "tool_run_id": tool_run_id,
                "outcome": result,
                "evidence": evidence,
            }
        )
    return records


def consolidate_previous_local_day(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    timezone_name: str,
    local_time: str,
    enabled: bool,
) -> dict[str, Any]:
    """Persist a source-linked, deterministic summary of yesterday's learning activity."""
    if not enabled:
        return {"status": "disabled"}
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("consolidation time must be timezone-aware")
    zone = ZoneInfo(timezone_name)
    schedule = time.fromisoformat(local_time)
    if schedule.second or schedule.microsecond or schedule.tzinfo is not None:
        raise ValueError("consolidation local time must use HH:MM")
    local_now = now.astimezone(zone)
    if local_now.timetz().replace(tzinfo=None) < schedule:
        return {"status": "not_due"}

    target_day = local_now.date() - timedelta(days=1)
    return _consolidate_local_day(connection, now=now, zone=zone, target_day=target_day)


def consolidate_due_days(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    timezone_name: str,
    local_time: str,
    enabled: bool,
    max_days_per_tick: int = 7,
) -> dict[str, Any]:
    """Catch up missing local days in bounded, restart-safe batches after the daily cutoff."""
    if not enabled:
        return {"status": "disabled"}
    if max_days_per_tick < 1:
        raise ValueError("max_days_per_tick must be positive")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("consolidation time must be timezone-aware")
    zone = ZoneInfo(timezone_name)
    schedule = time.fromisoformat(local_time)
    if schedule.second or schedule.microsecond or schedule.tzinfo is not None:
        raise ValueError("consolidation local time must use HH:MM")
    local_now = now.astimezone(zone)
    if local_now.timetz().replace(tzinfo=None) < schedule:
        return {"status": "not_due"}

    yesterday = local_now.date() - timedelta(days=1)
    zone_prefix = f"{_SNAPSHOT_PREFIX}{zone.key}:"
    existing_days = []
    for row in connection.execute(
        "SELECT name FROM state_snapshots WHERE substr(name,1,?)=?",
        (len(zone_prefix), zone_prefix),
    ):
        try:
            existing_days.append(date.fromisoformat(row["name"][len(zone_prefix):]))
        except ValueError:
            continue

    if not existing_days:
        due_days = [yesterday]
    else:
        next_day = max(existing_days) + timedelta(days=1)
        due_count = max(0, (yesterday - next_day).days + 1)
        due_days = [next_day + timedelta(days=index) for index in range(min(due_count, max_days_per_tick))]
    if not due_days:
        latest = connection.execute(
            "SELECT state_json FROM state_snapshots WHERE name=?",
            (f"{zone_prefix}{yesterday.isoformat()}",),
        ).fetchone()
        return json.loads(latest["state_json"]) if latest else {"status": "up_to_date"}

    summary = {"status": "up_to_date"}
    for target_day in due_days:
        summary = _consolidate_local_day(connection, now=now, zone=zone, target_day=target_day)
    return summary


def _consolidate_local_day(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    zone: ZoneInfo,
    target_day: date,
) -> dict[str, Any]:
    start_local = datetime.combine(target_day, time.min, zone)
    end_local = datetime.combine(target_day + timedelta(days=1), time.min, zone)
    start, end = _utc_text(start_local), _utc_text(end_local)
    snapshot_name = f"{_SNAPSHOT_PREFIX}{zone.key}:{target_day.isoformat()}"

    connection.execute("BEGIN IMMEDIATE")
    try:
        existing = connection.execute(
            "SELECT state_json FROM state_snapshots WHERE name=?", (snapshot_name,)
        ).fetchone()
        if existing is not None:
            connection.commit()
            return json.loads(existing["state_json"])

        try:
            records = _source_records(connection, start=start, end=end)
        except _ExperienceLimitExceeded:
            records = []
            status = "limit_exceeded"
        else:
            status = "completed" if records else "empty"
        succeeded = sum(record["outcome"] == "succeeded" for record in records)
        summary = {
            "status": status,
            "local_date": target_day.isoformat(),
            "timezone": zone.key,
            "experience_count": len(records),
            "succeeded_count": succeeded,
            "failed_count": len(records) - succeeded,
            "records": records,
            "generated_at": _utc_text(now),
            "source_type": "verified_learning_tool_runs",
            "daily_experience_limit": _MAX_DAILY_EXPERIENCES,
        }
        state_json = json.dumps(summary, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        connection.execute(
            "INSERT INTO state_snapshots(name,revision,state_json,updated_at) VALUES (?,1,?,?)",
            (snapshot_name, state_json, _utc_text(now)),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()), "system", "development.daily_consolidated",
                "development_consolidation", snapshot_name, snapshot_name,
                summary["status"], _utc_text(now),
            ),
        )
        connection.commit()
        return summary
    except Exception:
        connection.rollback()
        raise


def latest_consolidation(connection: sqlite3.Connection) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT state_json FROM state_snapshots WHERE substr(name,1,?)=? "
        "ORDER BY updated_at DESC,name DESC LIMIT 1",
        (len(_SNAPSHOT_PREFIX), _SNAPSHOT_PREFIX),
    ).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row["state_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def invalidate_consolidations(
    connection: sqlite3.Connection,
    *,
    tool_run_id: str | None = None,
) -> int:
    """Drop summaries linked to a withdrawn run; without an ID clear the derived cache."""
    if tool_run_id is None:
        return connection.execute(
            "DELETE FROM state_snapshots WHERE substr(name,1,?)=?",
            (len(_SNAPSHOT_PREFIX), _SNAPSHOT_PREFIX),
        ).rowcount
    rows = list(connection.execute(
        "SELECT name,state_json FROM state_snapshots WHERE substr(name,1,?)=?",
        (len(_SNAPSHOT_PREFIX), _SNAPSHOT_PREFIX),
    ))
    invalid_from: list[tuple[str, date]] = []
    names: set[str] = set()
    for row in rows:
        try:
            summary = json.loads(row["state_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        records = summary.get("records") if isinstance(summary, dict) else None
        if isinstance(records, list) and any(
            isinstance(record, dict) and record.get("tool_run_id") == tool_run_id
            for record in records
        ):
            suffix = row["name"][len(_SNAPSHOT_PREFIX):]
            try:
                timezone_name, local_date = suffix.rsplit(":", 1)
                invalid_from.append((f"{_SNAPSHOT_PREFIX}{timezone_name}:", date.fromisoformat(local_date)))
            except ValueError:
                names.add(row["name"])
    for row in rows:
        suffix = row["name"][len(_SNAPSHOT_PREFIX):]
        try:
            timezone_name, local_date = suffix.rsplit(":", 1)
            parsed_date = date.fromisoformat(local_date)
        except ValueError:
            continue
        if any(row["name"].startswith(prefix) and parsed_date >= affected_date
               for prefix, affected_date in invalid_from):
            names.add(row["name"])
    if not names:
        return 0
    connection.executemany("DELETE FROM state_snapshots WHERE name=?", ((name,) for name in sorted(names)))
    return len(names)
