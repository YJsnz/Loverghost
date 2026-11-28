from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from calendar import monthrange
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.memory.store import utc_text


WORLD_EVENT_NAMESPACE = UUID("e34f5d07-2da3-48ac-9c3f-59cc9d931630")
_EVENT_EXPLICIT = re.compile(
    r"^(?:请)?记住[：:,，\s]*(?:(?P<correction>更正|改期)[：:,，\s]*)?"
    r"(?:我的)?(?P<title>[\u3400-\u9fffA-Za-z0-9]{2,40}?)"
    r"(?:日期|时间)?(?P<link>是|在|为|改为|改到)"
    r"(?P<date>20\d{2}(?:[-/]\d{1,2}(?:[-/]\d{1,2})?|年\d{1,2}月(?:\d{1,2}日?)?))$"
)
_EVENT_DATE_UNKNOWN = re.compile(
    r"^(?:请)?记住[：:,，\s]*(?:(?P<correction>更正|改期)[：:,，\s]*)?"
    r"(?:我的)?(?P<title>[\u3400-\u9fffA-Za-z0-9]{2,40}?)(?:日期|时间)"
    r"(?:尚未确定|还没定|还未确定|未定)$"
)


class WorldEventConflict(ValueError):
    pass


class WorldEventNotFound(LookupError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _date_precision(value: str) -> tuple[str, str]:
    value = value.strip().rstrip("。.!！")
    if "年" in value:
        year_text, remainder = value.split("年", 1)
        year = int(year_text)
        if "月" not in remainder:
            raise ValueError("month is required")
        month_text, day_text = remainder.split("月", 1)
        month = int(month_text)
        day_text = day_text.removesuffix("日")
        if day_text:
            event_date = date(year, month, int(day_text))
            return event_date.isoformat(), "date"
        date(year, month, 1)
        return f"{year:04d}-{month:02d}", "month"
    separator = "-" if "-" in value else "/"
    parts = value.split(separator)
    if len(parts) not in {2, 3}:
        raise ValueError("date must include at least a month")
    year, month = int(parts[0]), int(parts[1])
    if len(parts) == 3:
        return date(year, month, int(parts[2])).isoformat(), "date"
    date(year, month, 1)
    return f"{year:04d}-{month:02d}", "month"


def parse_explicit_world_event(text: str) -> dict[str, Any] | None:
    normalized = text.strip()
    if any(term in normalized for term in ("大概", "大约", "左右", "前后", "可能", "估计")):
        return None
    match = _EVENT_EXPLICIT.fullmatch(normalized)
    if match is None:
        unknown_match = _EVENT_DATE_UNKNOWN.fullmatch(normalized)
        if unknown_match is None:
            return None
        title = unknown_match.group("title").strip()
        if any(term in title for term in ("密码", "验证码", "身份证", "银行卡", "住址", "手机号")):
            return None
        return {
            "title": title,
            "start_at": None,
            "time_precision": "unknown",
            "correction": bool(unknown_match.group("correction")),
        }
    try:
        start_at, precision = _date_precision(match.group("date"))
    except ValueError:
        return None
    title = match.group("title").strip()
    if any(term in title for term in ("密码", "验证码", "身份证", "银行卡", "住址", "手机号")):
        return None
    return {
        "title": title,
        "start_at": start_at,
        "time_precision": precision,
        "correction": bool(match.group("correction") or match.group("link").startswith("改")),
    }


def validate_date_value(value: str | None, precision: str) -> str | None:
    if precision == "unknown":
        if value is not None:
            raise ValueError("unknown date precision cannot include a date")
        return None
    if value is None:
        raise ValueError("date is required for a known precision")
    if precision == "date":
        return date.fromisoformat(value).isoformat()
    if precision == "month":
        if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", value):
            raise ValueError("month must use YYYY-MM format")
        return value
    raise ValueError("only date and month precision are supported")


def _event_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "status": row["status"],
        "start_at": row["start_at"],
        "end_at": row["end_at"],
        "time_precision": row["time_precision"],
        "timezone": row["timezone"],
        "evidence": json.loads(row["evidence_json"]),
        "confidence": row["confidence"],
        "revision": row["revision"],
        "superseded_by": row["superseded_by"],
        "updated_at": row["updated_at"],
    }


def _is_overdue(event: dict[str, Any], now: datetime) -> bool:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("world event timestamps must be timezone-aware")
    if event["status"] not in {"planned", "ongoing"}:
        return False
    event_date = event["end_at"] or event["start_at"]
    if not event_date:
        return False
    local_date = now.astimezone(ZoneInfo(event["timezone"])).date()
    if event["time_precision"] == "month":
        year, month = (int(part) for part in event_date.split("-"))
        final_day = date(year, month, monthrange(year, month)[1])
        return local_date > final_day
    return event_date < local_date.isoformat()


def _insert_event(
    connection: sqlite3.Connection,
    *,
    event_id: str,
    title: str,
    start_at: str | None,
    end_at: str | None,
    time_precision: str,
    timezone_name: str,
    source_event_id: str | None,
    now: datetime,
    status: str = "planned",
    evidence_extra: dict[str, Any] | None = None,
) -> None:
    if not title or len(title) > 120:
        raise ValueError("event title is invalid")
    start = validate_date_value(start_at, time_precision)
    end = validate_date_value(end_at, time_precision) if end_at else None
    if end is not None and end < start:
        raise ValueError("event end is before its start")
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("event timezone is unavailable") from exc
    if source_event_id:
        source = connection.execute(
            "SELECT error_code FROM events WHERE id=?", (source_event_id,)
        ).fetchone()
        if source is None or source["error_code"] == "deleted":
            raise ValueError("event source is unavailable")
        evidence = [{"source_event_id": source_event_id, "kind": "explicit_user_statement"}]
    else:
        evidence = [{"kind": "administrator_entry"}]
    if evidence_extra:
        evidence.append(evidence_extra)
    connection.execute(
        "INSERT OR IGNORE INTO world_events(id,title,status,start_at,end_at,time_precision,"
        "timezone,evidence_json,confidence,revision,updated_at) "
        "VALUES (?,?,?, ?,?,?, ?,?,1.0,1,?)",
        (
            event_id,
            title,
            status,
            start,
            end,
            time_precision,
            timezone_name,
            _canonical(evidence),
            utc_text(now),
        ),
    )
    if source_event_id:
        connection.execute(
            "INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('event',?,'world_event',?)",
            (source_event_id, event_id),
        )


def record_explicit_chat_event(
    connection: sqlite3.Connection,
    *,
    source_event_id: str,
    text: str,
    timezone_name: str,
    now: datetime,
) -> str | None:
    parsed = parse_explicit_world_event(text)
    if parsed is None:
        return None
    title = parsed["title"]
    event_id = str(
        uuid5(
            WORLD_EVENT_NAMESPACE,
            f"{source_event_id}:{title}:{parsed['start_at']}:{parsed['time_precision']}",
        )
    )
    existing = connection.execute(
        "SELECT id,start_at,status,time_precision FROM world_events WHERE title=? "
        "AND status IN ('planned','ongoing','unknown') "
        "ORDER BY updated_at DESC LIMIT 1",
        (title,),
    ).fetchone()
    if (
        existing is not None
        and existing["start_at"] == parsed["start_at"]
        and existing["time_precision"] == parsed["time_precision"]
    ):
        return existing["id"]
    _insert_event(
        connection,
        event_id=event_id,
        title=title,
        start_at=parsed["start_at"],
        end_at=None,
        time_precision=parsed["time_precision"],
        timezone_name=timezone_name,
        source_event_id=source_event_id,
        now=now,
        status="unknown" if parsed["time_precision"] == "unknown" else "planned",
    )
    connection.execute(
        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
        "created_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            str(uuid4()),
            "system",
            "world_event.recorded",
            "world_event",
            event_id,
            source_event_id,
            "success",
            utc_text(now),
        ),
    )
    if existing is not None and parsed["correction"]:
        connection.execute(
            "UPDATE world_events SET status='cancelled',superseded_by=?,revision=revision+1,"
            "updated_at=? WHERE id=? AND status IN ('planned','ongoing','unknown')",
            (event_id, utc_text(now), existing["id"]),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "system",
                "world_event.corrected",
                "world_event",
                existing["id"],
                str(uuid4()),
                "success",
                utc_text(now),
            ),
        )
    return event_id


def create_world_event(
    connection: sqlite3.Connection,
    *,
    title: str,
    start_at: str | None,
    end_at: str | None,
    time_precision: str,
    timezone_name: str,
    source_event_id: str | None,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    validate_date_value(start_at, time_precision)
    request = {
        "title": title,
        "start_at": start_at,
        "end_at": end_at,
        "time_precision": time_precision,
        "timezone": timezone_name,
        "source_event_id": source_event_id,
    }
    request_json = _canonical(request)
    request_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        prior = connection.execute(
            "SELECT request_hash,event_id FROM world_event_requests WHERE idempotency_key_hash=?",
            (key_hash,),
        ).fetchone()
        if prior is not None:
            if prior["request_hash"] != request_hash:
                raise WorldEventConflict("idempotency key was reused for another event")
            connection.commit()
            row = connection.execute(
                "SELECT * FROM world_events WHERE id=?", (prior["event_id"],)
            ).fetchone()
            result = _event_from_row(row)
            result["overdue"] = _is_overdue(result, now)
            return result
        event_id = str(uuid4())
        _insert_event(
            connection,
            event_id=event_id,
            title=title,
            start_at=start_at,
            end_at=end_at,
            time_precision=time_precision,
            timezone_name=timezone_name,
            source_event_id=source_event_id,
            now=now,
            status="unknown" if time_precision == "unknown" else "planned",
        )
        connection.execute(
            "INSERT INTO world_event_requests(idempotency_key_hash,request_hash,event_id,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, event_id, utc_text(now)),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "world_event.created",
                "world_event",
                event_id,
                str(uuid4()),
                "success",
                utc_text(now),
            ),
        )
        connection.commit()
        result = _event_from_row(
            connection.execute("SELECT * FROM world_events WHERE id=?", (event_id,)).fetchone()
        )
        result["overdue"] = _is_overdue(result, now)
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def _cancel_event_followups(
    connection: sqlite3.Connection, *, event_id: str, timestamp: str
) -> None:
    rows = connection.execute(
        "SELECT id,scope_json FROM intentions "
        "WHERE status IN ('proposed','ready','running','waiting','blocked','paused')"
    ).fetchall()
    for row in rows:
        try:
            scope = json.loads(row["scope_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(scope, dict) or scope.get("world_event_id") != event_id:
            continue
        changed = connection.execute(
            "UPDATE intentions SET status='cancelled',next_run_at=NULL,lease_token=NULL,"
            "lease_until=NULL,revision=revision+1,updated_at=? WHERE id=? "
            "AND status IN ('proposed','ready','running','waiting','blocked','paused')",
            (timestamp, row["id"]),
        ).rowcount
        if not changed:
            continue
        connection.execute(
            "UPDATE outbox SET status='cancelled',next_run_at=NULL,lease_token=NULL,"
            "lease_until=NULL,updated_at=? WHERE status='pending' AND action_id IN "
            "(SELECT id FROM actions WHERE intention_id=?)",
            (timestamp, row["id"]),
        )


def correct_world_event(
    connection: sqlite3.Connection,
    *,
    event_id: str,
    revision: int,
    title: str,
    start_at: str | None,
    end_at: str | None,
    time_precision: str,
    timezone_name: str,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128 or revision < 1:
        raise ValueError("invalid correction request")
    title = title.strip()
    if not title or len(title) > 120:
        raise ValueError("event title is invalid")
    validate_date_value(start_at, time_precision)
    if end_at is not None:
        validate_date_value(end_at, time_precision)
        if start_at is None or end_at < start_at:
            raise ValueError("event end is before its start")

    request_json = _canonical(
        {
            "event_id": event_id,
            "revision": revision,
            "title": title,
            "start_at": start_at,
            "end_at": end_at,
            "time_precision": time_precision,
            "timezone": timezone_name,
        }
    )
    request_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        prior = connection.execute(
            "SELECT request_hash,event_id FROM world_event_requests WHERE idempotency_key_hash=?",
            (key_hash,),
        ).fetchone()
        if prior is not None:
            if prior["request_hash"] != request_hash:
                raise WorldEventConflict("idempotency key was reused for another correction")
            row = connection.execute(
                "SELECT * FROM world_events WHERE id=?", (prior["event_id"],)
            ).fetchone()
            if row is None:
                raise WorldEventNotFound(prior["event_id"])
            connection.commit()
            result = _event_from_row(row)
            result["overdue"] = _is_overdue(result, now)
            return result

        previous = connection.execute(
            "SELECT * FROM world_events WHERE id=?", (event_id,)
        ).fetchone()
        if previous is None:
            raise WorldEventNotFound(event_id)
        if previous["revision"] != revision:
            raise WorldEventConflict("world event revision changed")
        if previous["superseded_by"] is not None or previous["status"] not in {
            "planned",
            "ongoing",
            "unknown",
        }:
            raise WorldEventConflict("only a current editable event can be corrected")

        replacement_id = str(uuid4())
        replacement_status = (
            "unknown"
            if time_precision == "unknown"
            else "ongoing"
            if previous["status"] == "ongoing"
            else "planned"
        )
        _insert_event(
            connection,
            event_id=replacement_id,
            title=title,
            start_at=start_at,
            end_at=end_at,
            time_precision=time_precision,
            timezone_name=timezone_name,
            source_event_id=None,
            now=now,
            status=replacement_status,
            evidence_extra={
                "kind": "administrator_correction",
                "supersedes_event_id": event_id,
            },
        )
        connection.execute(
            "UPDATE world_events SET status='cancelled',superseded_by=?,revision=revision+1,"
            "updated_at=? WHERE id=? AND revision=?",
            (replacement_id, timestamp, event_id, revision),
        )
        _cancel_event_followups(
            connection, event_id=event_id, timestamp=timestamp
        )
        connection.execute(
            "INSERT INTO world_event_requests(idempotency_key_hash,request_hash,event_id,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, replacement_id, timestamp),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "world_event.corrected",
                "world_event",
                event_id,
                replacement_id,
                "success",
                timestamp,
            ),
        )
        connection.commit()
        result = _event_from_row(
            connection.execute(
                "SELECT * FROM world_events WHERE id=?", (replacement_id,)
            ).fetchone()
        )
        result["overdue"] = _is_overdue(result, now)
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def update_world_event_status(
    connection: sqlite3.Connection,
    *,
    event_id: str,
    status: str,
    revision: int,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    allowed_statuses = {"planned", "ongoing", "completed", "cancelled", "unknown"}
    if status not in allowed_statuses or revision < 1:
        raise ValueError("invalid world event status change")
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    request_json = _canonical(
        {"event_id": event_id, "status": status, "revision": revision}
    )
    request_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        prior = connection.execute(
            "SELECT request_hash,event_id FROM world_event_requests WHERE idempotency_key_hash=?",
            (key_hash,),
        ).fetchone()
        if prior is not None:
            if prior["request_hash"] != request_hash:
                raise WorldEventConflict("idempotency key was reused for another change")
            row = connection.execute(
                "SELECT * FROM world_events WHERE id=?", (prior["event_id"],)
            ).fetchone()
            if row is None:
                raise WorldEventNotFound(event_id)
            connection.commit()
            result = _event_from_row(row)
            result["overdue"] = _is_overdue(result, now)
            return result

        row = connection.execute(
            "SELECT * FROM world_events WHERE id=?", (event_id,)
        ).fetchone()
        if row is None:
            raise WorldEventNotFound(event_id)
        if row["revision"] != revision:
            raise WorldEventConflict("world event revision changed")
        if row["superseded_by"] is not None and status != "cancelled":
            raise WorldEventConflict("superseded world events cannot become current")

        timestamp = utc_text(now)
        if row["status"] != status:
            connection.execute(
                "UPDATE world_events SET status=?,revision=revision+1,updated_at=? "
                "WHERE id=? AND revision=?",
                (status, timestamp, event_id, revision),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,"
                "result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()),
                    "admin",
                    "world_event.status_changed",
                    "world_event",
                    event_id,
                    str(uuid4()),
                    "success",
                    timestamp,
                ),
            )
        connection.execute(
            "INSERT INTO world_event_requests(idempotency_key_hash,request_hash,event_id,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, event_id, timestamp),
        )
        connection.commit()
        result = _event_from_row(
            connection.execute("SELECT * FROM world_events WHERE id=?", (event_id,)).fetchone()
        )
        result["overdue"] = _is_overdue(result, now)
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def list_world_events(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    include_cancelled: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    clause = "" if include_cancelled else "WHERE status!='cancelled'"
    rows = connection.execute(
        "SELECT * FROM world_events "
        + clause
        + " ORDER BY CASE WHEN start_at IS NULL THEN 1 ELSE 0 END,start_at,id LIMIT ?",
        (limit,),
    )
    events = [_event_from_row(row) for row in rows]
    for event in events:
        event["overdue"] = _is_overdue(event, now)
    return events


def get_world_event(
    connection: sqlite3.Connection,
    *,
    event_id: str,
    now: datetime,
) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM world_events WHERE id=?", (event_id,)).fetchone()
    if row is None:
        raise WorldEventNotFound(event_id)
    event = _event_from_row(row)
    event["overdue"] = _is_overdue(event, now)
    return event


def retrieve_world_context(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    limit: int = 8,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT * FROM world_events WHERE status IN ('planned','ongoing') "
        "ORDER BY CASE WHEN status='ongoing' THEN 0 WHEN start_at>=? THEN 1 "
        "WHEN start_at IS NULL THEN 2 ELSE 3 END, "
        "abs(julianday(start_at)-julianday(?)),id LIMIT ?",
        (now.date().isoformat(), now.date().isoformat(), limit),
    )
    result = []
    for row in rows:
        item = _event_from_row(row)
        item.pop("updated_at", None)
        item["overdue"] = _is_overdue(item, now)
        result.append(item)
    return result
