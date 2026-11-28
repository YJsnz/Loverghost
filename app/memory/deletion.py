from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from app.memory.store import predicate_hash, utc_text


class DeletionNotFound(LookupError):
    pass


class DeletionConflict(ValueError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _collect_scope(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    include_sources: bool,
) -> dict[str, Any]:
    root = connection.execute(
        "SELECT id FROM memories WHERE id=? AND status!='deleted'", (memory_id,)
    ).fetchone()
    if root is None:
        raise DeletionNotFound(memory_id)
    memory_ids = {memory_id}
    while True:
        before = len(memory_ids)
        parents = sorted(memory_ids)
        marks = ",".join("?" for _ in parents)
        rows = connection.execute(
            "SELECT child_id FROM dependencies WHERE parent_type='memory' "
            "AND child_type='memory' AND parent_id IN (" + marks + ")",
            parents,
        )
        memory_ids.update(row[0] for row in rows)
        if include_sources:
            marks = ",".join("?" for _ in sorted(memory_ids))
            event_rows = connection.execute(
                "SELECT DISTINCT source_event_id FROM memories WHERE id IN (" + marks + ") "
                "AND source_event_id IS NOT NULL",
                sorted(memory_ids),
            )
            event_ids = [row[0] for row in event_rows]
            if event_ids:
                event_marks = ",".join("?" for _ in event_ids)
                sourced = connection.execute(
                    "SELECT id FROM memories WHERE source_event_id IN (" + event_marks + ")",
                    event_ids,
                )
                memory_ids.update(row[0] for row in sourced)
        if len(memory_ids) == before:
            break
    ids = sorted(memory_ids)
    marks = ",".join("?" for _ in ids)
    rows = list(
        connection.execute(
            "SELECT id,revision,source_event_id,subject,predicate FROM memories "
            "WHERE id IN (" + marks + ") ORDER BY id",
            ids,
        )
    )
    if len(rows) != len(ids):
        raise DeletionConflict("memory scope changed")
    source_event_ids = sorted({row["source_event_id"] for row in rows if row["source_event_id"]})
    message_ids: list[str] = []
    if include_sources and source_event_ids:
        event_marks = ",".join("?" for _ in source_event_ids)
        message_ids = [
            row[0]
            for row in connection.execute(
                "SELECT id FROM messages WHERE event_id IN (" + event_marks + ") ORDER BY id",
                source_event_ids,
            )
        ]
    return {
        "root_memory_id": memory_id,
        "include_sources": include_sources,
        "memory_revisions": {row["id"]: row["revision"] for row in rows},
        "source_event_ids": source_event_ids,
        "message_ids": message_ids,
        "suppression_hashes": sorted(
            {
                (row["source_event_id"], predicate_hash(row["subject"], row["predicate"]))
                for row in rows
                if row["source_event_id"]
            }
        ),
    }


def preview_deletion(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    include_sources: bool,
    now: datetime,
    ttl_seconds: int = 600,
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        scope = _collect_scope(connection, memory_id=memory_id, include_sources=include_sources)
        scope_json = _canonical(scope)
        scope_hash = _digest(scope_json)
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).digest()
        created_at = utc_text(now)
        expires_at = utc_text(now + timedelta(seconds=ttl_seconds))
        connection.execute(
            "INSERT INTO deletion_previews(token_hash,scope_hash,scope_json,expires_at,status,"
            "created_at) VALUES (?,?,?,?,'available',?)",
            (token_hash, scope_hash, scope_json, expires_at, created_at),
        )
        connection.commit()
        return {
            "preview_token": token,
            "scope_hash": scope_hash,
            "expires_at": expires_at,
            "counts": {
                "memories": len(scope["memory_revisions"]),
                "source_events": len(scope["source_event_ids"])
                if include_sources
                else 0,
                "messages": len(scope["message_ids"]),
            },
            "include_sources": include_sources,
        }
    except Exception:
        connection.rollback()
        raise


def confirm_deletion(
    connection: sqlite3.Connection,
    *,
    preview_token: str,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not preview_token or len(preview_token) > 256:
        raise DeletionNotFound("invalid token")
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    token_hash = hashlib.sha256(preview_token.encode("utf-8")).digest()
    idempotency_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        previous = connection.execute(
            "SELECT result_json FROM deletion_previews WHERE idempotency_key_hash=? "
            "AND status='consumed'",
            (idempotency_hash,),
        ).fetchone()
        if previous is not None:
            connection.commit()
            return json.loads(previous["result_json"])
        preview = connection.execute(
            "SELECT scope_hash,scope_json,expires_at,status FROM deletion_previews "
            "WHERE token_hash=?",
            (token_hash,),
        ).fetchone()
        if preview is None:
            raise DeletionNotFound("preview not found")
        if preview["status"] != "available":
            raise DeletionConflict("preview was already used")
        if preview["expires_at"] <= timestamp:
            connection.execute(
                "UPDATE deletion_previews SET status='expired' WHERE token_hash=?",
                (token_hash,),
            )
            connection.commit()
            raise DeletionConflict("preview expired")
        stored_scope = json.loads(preview["scope_json"])
        current_scope = _collect_scope(
            connection,
            memory_id=stored_scope["root_memory_id"],
            include_sources=stored_scope["include_sources"],
        )
        current_json = _canonical(current_scope)
        if _digest(current_json) != preview["scope_hash"] or current_json != preview["scope_json"]:
            raise DeletionConflict("deletion scope changed; create a new preview")

        memory_revisions = current_scope["memory_revisions"]
        memory_ids = sorted(memory_revisions)
        marks = ",".join("?" for _ in memory_ids)
        rows = list(
            connection.execute(
                "SELECT id,source_event_id,subject,predicate FROM memories WHERE id IN ("
                + marks
                + ")",
                memory_ids,
            )
        )
        for row in rows:
            if row["source_event_id"]:
                connection.execute(
                    "INSERT OR IGNORE INTO memory_suppressions(source_event_id,predicate_hash,"
                    "created_at) VALUES (?,?,?)",
                    (
                        row["source_event_id"],
                        predicate_hash(row["subject"], row["predicate"]),
                        timestamp,
                    ),
                )
        connection.execute(
            "DELETE FROM memory_fts WHERE memory_id IN (" + marks + ")", memory_ids
        )
        connection.execute(
            "DELETE FROM dependencies WHERE (parent_type='memory' AND parent_id IN ("
            + marks
            + ")) OR (child_type='memory' AND child_id IN ("
            + marks
            + "))",
            [*memory_ids, *memory_ids],
        )
        connection.execute("DELETE FROM memories WHERE id IN (" + marks + ")", memory_ids)
        if current_scope["include_sources"]:
            event_ids = current_scope["source_event_ids"]
            if event_ids:
                event_marks = ",".join("?" for _ in event_ids)
                connection.execute(
                    "DELETE FROM messages WHERE event_id IN (" + event_marks + ")", event_ids
                )
                connection.execute(
                    "UPDATE events SET payload_json=?,status='dead',error_code='deleted',"
                    "next_run_at=NULL,lease_token=NULL,lease_until=NULL "
                    "WHERE id IN ("
                    + event_marks
                    + ")",
                    [json.dumps({"redacted": True}, separators=(",", ":")), *event_ids],
                )
        refs = {
            "memories": memory_ids,
            "source_events": current_scope["source_event_ids"]
            if current_scope["include_sources"]
            else [],
            "messages": current_scope["message_ids"],
            "include_sources": current_scope["include_sources"],
        }
        scope_json = _canonical(current_scope)
        scope_hash = _digest(scope_json)
        connection.execute(
            "INSERT INTO deletion_log(id,scope_hash,object_refs_json,created_at) VALUES (?,?,?,?)",
            (str(uuid4()), scope_hash, _canonical(refs), timestamp),
        )
        result = {
            "status": "deleted",
            "counts": {
                "memories": len(memory_ids),
                "source_events": len(refs["source_events"]),
                "messages": len(refs["messages"]),
            },
            "scope_hash": scope_hash,
        }
        connection.execute(
            "UPDATE deletion_previews SET status='consumed',consumed_at=?,"
            "idempotency_key_hash=?,result_json=? WHERE token_hash=? AND status='available'",
            (timestamp, idempotency_hash, _canonical(result), token_hash),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "deletion.confirmed",
                "memory",
                current_scope["root_memory_id"],
                str(uuid4()),
                "success",
                timestamp,
            ),
        )
        connection.commit()
        return result
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
