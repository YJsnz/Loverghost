from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.memory.store import _is_memory_recall_query, _search_tokens, utc_text
from app.storage.deletion_journal import (
    append_record,
    journal_path_for_connection,
    make_record,
)

_REDACTED_REQUEST_HASH = "0" * 64
_LIFE_RECORD_QUERY_STOPWORDS = {
    "今天",
    "昨天",
    "最近",
    "之前",
    "现在",
    "刚才",
    "什么",
    "怎么",
    "为什么",
    "记得",
    "告诉",
    "关于",
    "事情",
    "一下",
    "可以",
    "能不能",
    "我最近",
    "你记",
    "记得我",
}


class LifeRecordNotFound(LookupError):
    pass


class LifeRecordConflict(ValueError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _public(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "entry_date": row["entry_date"],
        "timezone": row["timezone"],
        "title": row["title"],
        "content": row["content"],
        "conversation_use_enabled": bool(row["conversation_use_enabled"]),
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _validate_entry(
    *, entry_date: str, timezone_name: str, title: str, content: str
) -> tuple[str, str, str, str]:
    try:
        parsed_date = date.fromisoformat(entry_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("entry_date must use YYYY-MM-DD") from exc
    if parsed_date.isoformat() != entry_date:
        raise ValueError("entry_date must use YYYY-MM-DD")
    try:
        ZoneInfo(timezone_name)
    except (TypeError, ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("timezone must be a valid IANA timezone") from exc
    normalized_title = title.strip()
    normalized_content = content.strip()
    if len(normalized_title) > 120 or len(normalized_content) not in range(1, 2001):
        raise ValueError("life record title or content is outside supported limits")
    return parsed_date.isoformat(), timezone_name, normalized_title, normalized_content


def _request_hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _key_hash(idempotency_key: str) -> bytes:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    return hashlib.sha256(idempotency_key.encode("utf-8")).digest()


def _replay(
    connection: sqlite3.Connection,
    *,
    key_hash: bytes,
    request_hash: str,
    operation: str,
    record_id: str | None = None,
) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT request_hash,operation,record_id FROM life_record_requests "
        "WHERE idempotency_key_hash=?",
        (key_hash,),
    ).fetchone()
    if row is None:
        return None
    if (
        row["request_hash"] != request_hash
        or row["operation"] != operation
        or (record_id is not None and row["record_id"] != record_id)
    ):
        raise LifeRecordConflict("idempotency key was reused for a different life record request")
    if operation == "delete":
        return {"id": row["record_id"], "deleted": True}
    record = connection.execute(
        "SELECT * FROM life_records WHERE id=?", (row["record_id"],)
    ).fetchone()
    if record is None:
        raise LifeRecordNotFound(row["record_id"])
    return _public(record)


def _record_request(
    connection: sqlite3.Connection,
    *,
    key_hash: bytes,
    request_hash: str,
    operation: str,
    record_id: str,
    now_text: str,
) -> None:
    connection.execute(
        "INSERT INTO life_record_requests(idempotency_key_hash,request_hash,operation,record_id,created_at) "
        "VALUES (?,?,?,?,?)",
        (key_hash, request_hash, operation, record_id, now_text),
    )


def list_life_records(
    connection: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if (start_date is None) != (end_date is None):
        raise ValueError("start_date and end_date must be provided together")
    parameters: list[Any] = []
    where = ""
    if start_date is not None and end_date is not None:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
        if start.isoformat() != start_date or end.isoformat() != end_date or end < start:
            raise ValueError("invalid life record date range")
        where = "WHERE entry_date>=? AND entry_date<=?"
        parameters.extend((start_date, end_date))
    rows = connection.execute(
        f"SELECT * FROM life_records {where} ORDER BY entry_date DESC,created_at DESC,id LIMIT ?",
        (*parameters, limit),
    )
    return [_public(row) for row in rows]


def get_life_record(connection: sqlite3.Connection, *, record_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM life_records WHERE id=?", (record_id,)).fetchone()
    if row is None:
        raise LifeRecordNotFound(record_id)
    return _public(row)


def retrieve_conversation_life_records(
    connection: sqlite3.Connection,
    *,
    query: str,
    max_hits: int = 3,
    max_characters: int = 2400,
    include_unapproved_records: bool = False,
) -> list[dict[str, str]]:
    """Return relevant life records within the caller's explicit access scope."""
    if not 1 <= max_hits <= 100 or max_characters < 1:
        raise ValueError("invalid conversation record limits")
    if type(include_unapproved_records) is not bool:
        raise ValueError("include_unapproved_records must be a boolean")
    if not isinstance(query, str) or not query.strip():
        return []

    recall_query = _is_memory_recall_query(query)
    query_tokens = {
        token
        for token in _search_tokens(query)
        if len(token) > 1 and token not in _LIFE_RECORD_QUERY_STOPWORDS
    }
    if not query_tokens and not recall_query:
        return []

    permission_clause = "" if include_unapproved_records else "WHERE conversation_use_enabled=1 "
    row_limit = "" if include_unapproved_records else "LIMIT 100"
    rows = list(connection.execute(
        "SELECT id,entry_date,title,content,updated_at FROM life_records "
        + permission_clause
        + "ORDER BY entry_date DESC,updated_at DESC,id DESC "
        + row_limit
    ))
    if not recall_query:
        ranked: list[tuple[float, str, str, str, sqlite3.Row]] = []
        for row in rows:
            record_tokens = set(_search_tokens(f"{row['title']} {row['content']}"))
            matches = query_tokens & record_tokens
            if matches:
                relevance = len(matches) / len(query_tokens)
                ranked.append(
                    (relevance, row["entry_date"], row["updated_at"], row["id"], row)
                )
        rows = [item[4] for item in sorted(ranked, reverse=True)[:max_hits]]
    else:
        rows = rows[:max_hits]

    selected: list[dict[str, str]] = []
    used_characters = 0
    for row in rows:
        item = {
            "source_id": row["id"],
            "entry_date": row["entry_date"],
            "title": row["title"],
            "content": row["content"],
        }
        size = len(_canonical(item))
        if used_characters + size > max_characters:
            continue
        selected.append(item)
        used_characters += size
    return selected


def create_life_record(
    connection: sqlite3.Connection,
    *,
    entry_date: str,
    timezone_name: str,
    title: str,
    content: str,
    conversation_use_enabled: bool = False,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if type(conversation_use_enabled) is not bool:
        raise ValueError("conversation_use_enabled must be a boolean")
    entry_date, timezone_name, title, content = _validate_entry(
        entry_date=entry_date, timezone_name=timezone_name, title=title, content=content
    )
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("clock must return a timezone-aware timestamp")
    key_hash = _key_hash(idempotency_key)
    request_hash = _request_hash({
        "entry_date": entry_date,
        "timezone": timezone_name,
        "title": title,
        "content": content,
        "conversation_use_enabled": conversation_use_enabled,
    })
    now_text = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="create",
        )
        if replay is not None:
            connection.commit()
            return replay
        record_id = str(uuid4())
        connection.execute(
            "INSERT INTO life_records(id,entry_date,timezone,title,content,conversation_use_enabled,"
            "revision,created_at,updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
            (
                record_id,
                entry_date,
                timezone_name,
                title,
                content,
                int(conversation_use_enabled),
                now_text,
                now_text,
            ),
        )
        _record_request(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="create",
            record_id=record_id,
            now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "life_record.created", "life_record", record_id, str(uuid4()), "success", now_text),
        )
        result = get_life_record(connection, record_id=record_id)
        connection.commit()
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def update_life_record(
    connection: sqlite3.Connection,
    *,
    record_id: str,
    revision: int,
    entry_date: str,
    timezone_name: str,
    title: str,
    content: str,
    idempotency_key: str,
    now: datetime,
    conversation_use_enabled: bool | None = None,
) -> dict[str, Any]:
    if revision < 1 or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("invalid revision or clock")
    entry_date, timezone_name, title, content = _validate_entry(
        entry_date=entry_date, timezone_name=timezone_name, title=title, content=content
    )
    if conversation_use_enabled is not None and type(conversation_use_enabled) is not bool:
        raise ValueError("conversation_use_enabled must be a boolean")
    key_hash = _key_hash(idempotency_key)
    request_hash = _request_hash({
        "id": record_id,
        "revision": revision,
        "entry_date": entry_date,
        "timezone": timezone_name,
        "title": title,
        "content": content,
        "conversation_use_enabled": conversation_use_enabled,
    })
    now_text = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="update",
            record_id=record_id,
        )
        if replay is not None:
            connection.commit()
            return replay
        row = connection.execute(
            "SELECT revision,conversation_use_enabled FROM life_records WHERE id=?",
            (record_id,),
        ).fetchone()
        if row is None:
            raise LifeRecordNotFound(record_id)
        if row["revision"] != revision:
            raise LifeRecordConflict("life record revision changed")
        connection.execute(
            "UPDATE life_records SET entry_date=?,timezone=?,title=?,content=?,conversation_use_enabled=?,"
            "revision=revision+1,updated_at=? WHERE id=? AND revision=?",
            (
                entry_date,
                timezone_name,
                title,
                content,
                int(row["conversation_use_enabled"])
                if conversation_use_enabled is None
                else int(conversation_use_enabled),
                now_text,
                record_id,
                revision,
            ),
        )
        _record_request(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="update",
            record_id=record_id,
            now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "life_record.updated", "life_record", record_id, str(uuid4()), "success", now_text),
        )
        result = get_life_record(connection, record_id=record_id)
        connection.commit()
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def delete_life_record(
    connection: sqlite3.Connection,
    *,
    record_id: str,
    revision: int,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if revision < 1 or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("invalid revision or clock")
    key_hash = _key_hash(idempotency_key)
    request_hash = _request_hash({"id": record_id, "revision": revision})
    now_text = utc_text(now)
    effective_journal_path = journal_path_for_connection(connection)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="delete",
            record_id=record_id,
        )
        if replay is not None:
            connection.commit()
            return replay
        row = connection.execute(
            "SELECT revision FROM life_records WHERE id=?", (record_id,)
        ).fetchone()
        if row is None:
            raise LifeRecordNotFound(record_id)
        if row["revision"] != revision:
            raise LifeRecordConflict("life record revision changed")
        connection.execute("DELETE FROM life_records WHERE id=?", (record_id,))
        # Remove old body fingerprints as part of the same privacy deletion.
        connection.execute(
            "UPDATE life_record_requests SET request_hash=?,operation='redacted' "
            "WHERE record_id=?",
            (_REDACTED_REQUEST_HASH, record_id),
        )
        _record_request(
            connection,
            key_hash=key_hash,
            request_hash=request_hash,
            operation="delete",
            record_id=record_id,
            now_text=now_text,
        )
        deletion_id = str(uuid4())
        connection.execute(
            "INSERT INTO deletion_log(id,scope_hash,object_refs_json,created_at) VALUES (?,?,?,?)",
            (
                deletion_id,
                _request_hash({"life_records": [record_id]}),
                _canonical({"life_records": [record_id]}),
                now_text,
            ),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "life_record.deleted", "life_record", record_id, str(uuid4()), "success", now_text),
        )
        if effective_journal_path is not None:
            append_record(
                effective_journal_path,
                make_record(
                    deletion_id=deletion_id,
                    created_at=now_text,
                    life_record_ids=[record_id],
                ),
            )
        connection.commit()
        return {"id": record_id, "deleted": True}
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise

