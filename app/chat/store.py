from __future__ import annotations

import base64
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from app.autonomy.conversation_followup import cancel_for_new_user_message


class IdempotencyConflict(ValueError):
    pass


class InvalidCursor(ValueError):
    pass


@dataclass(frozen=True)
class EnqueueResult:
    event_id: str
    message_id: str
    status: str
    created: bool


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("message timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def enqueue_message(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    text: str,
    idempotency_key: str,
    now: datetime,
    source: str = "web",
    channel: str = "web",
    sender_ref: str = "admin",
) -> EnqueueResult:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    if not source or len(source) > 64 or not channel or len(channel) > 64:
        raise ValueError("invalid chat source or channel")
    if not sender_ref or len(sender_ref) > 100:
        raise ValueError("invalid sender reference")
    event_id = str(uuid4())
    message_id = str(uuid4())
    correlation_id = str(uuid4())
    timestamp = _utc_text(now)
    payload = {
        "conversation_id": conversation_id,
        "sender_ref": sender_ref,
        "channel": channel,
        "text": text,
    }
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT events.id, events.payload_json, events.status, messages.id AS message_id "
            "FROM events JOIN messages ON messages.event_id=events.id "
            "WHERE events.source=? AND events.dedupe_key=? AND messages.role='user'",
            (source, idempotency_key),
        ).fetchone()
        if existing is not None:
            old_payload = json.loads(existing["payload_json"])
            if (
                old_payload.get("conversation_id") != conversation_id
                or old_payload.get("text") != text
            ):
                raise IdempotencyConflict("idempotency key was already used for another request")
            connection.commit()
            return EnqueueResult(
                event_id=existing["id"],
                message_id=existing["message_id"],
                status=existing["status"],
                created=False,
            )

        connection.execute(
            "INSERT INTO events(id,kind,source,dedupe_key,occurred_at,received_at,"
            "correlation_id,payload_json,status) "
            "VALUES (?, 'message.received', ?, ?, ?, ?, ?, ?, 'pending')",
            (
                event_id,
                source,
                idempotency_key,
                timestamp,
                timestamp,
                correlation_id,
                payload_json,
            ),
        )
        connection.execute(
            "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,"
            "created_at,delivery_status) VALUES (?, ?, ?, 'user', ?, ?, ?, 'received')",
            (message_id, event_id, conversation_id, channel, text, timestamp),
        )
        cancel_for_new_user_message(connection, conversation_id=conversation_id, now=now)
        connection.commit()
        return EnqueueResult(event_id, message_id, "pending", True)
    except Exception:
        connection.rollback()
        raise


def _encode_cursor(created_at: str, message_id: str) -> str:
    raw = f"{created_at}\0{message_id}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    if len(cursor) > 512:
        raise InvalidCursor("cursor is too long")
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_at, message_id = base64.urlsafe_b64decode(padded).decode("utf-8").split("\0", 1)
        if not created_at or not message_id:
            raise ValueError
        return created_at, message_id
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidCursor("cursor is invalid") from exc


def list_messages(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    limit: int = 30,
    cursor: str | None = None,
) -> tuple[list[dict[str, str]], str | None]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    parameters: list[object] = [conversation_id]
    cursor_clause = ""
    if cursor:
        created_at, message_id = _decode_cursor(cursor)
        cursor_clause = (
            "AND (messages.created_at < ? OR "
            "(messages.created_at = ? AND messages.id < ?))"
        )
        parameters.extend([created_at, created_at, message_id])
    parameters.append(limit + 1)
    rows = list(
        connection.execute(
            "SELECT messages.id,messages.role,messages.content,messages.created_at,"
            "messages.delivery_status,messages.event_id,events.status AS event_status,"
            "events.error_code,outbox.action_id,feedback.kind AS feedback_kind "
            "FROM messages LEFT JOIN events ON events.id=messages.event_id "
            "LEFT JOIN outbox ON outbox.message_id=messages.id "
            "LEFT JOIN feedback ON feedback.action_id=outbox.action_id "
            "WHERE messages.conversation_id=? AND messages.deleted_at IS NULL "
            f"{cursor_clause} "
            "ORDER BY messages.created_at DESC,messages.id DESC LIMIT ?",
            parameters,
        )
    )
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = _encode_cursor(page[-1]["created_at"], page[-1]["id"]) if has_more and page else None
    messages = [
        {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
            "delivery_status": row["delivery_status"],
            "event_id": row["event_id"],
            "event_status": row["event_status"],
            "error_code": row["error_code"],
            "action_id": row["action_id"],
            "feedback_kind": row["feedback_kind"],
        }
        for row in reversed(page)
    ]
    return messages, next_cursor


def get_event_status(
    connection: sqlite3.Connection,
    event_id: str,
    *,
    source: str = "web",
) -> dict[str, str | None] | None:
    row = connection.execute(
        "SELECT id,status,error_code FROM events WHERE id=? AND source=?",
        (event_id, source),
    ).fetchone()
    if row is None:
        return None
    return {"event_id": row["id"], "status": row["status"], "error_code": row["error_code"]}


def get_assistant_reply(
    connection: sqlite3.Connection,
    event_id: str,
    *,
    source: str,
) -> dict[str, str] | None:
    row = connection.execute(
        "SELECT messages.id,messages.content,messages.delivery_status "
        "FROM messages JOIN events ON events.id=messages.event_id "
        "WHERE events.id=? AND events.source=? AND messages.role='assistant' "
        "AND messages.deleted_at IS NULL",
        (event_id, source),
    ).fetchone()
    if row is None:
        return None
    return {
        "message_id": row["id"],
        "content": row["content"],
        "delivery_status": row["delivery_status"],
    }


def update_delivery_status(
    connection: sqlite3.Connection,
    message_id: str,
    *,
    status: str,
) -> bool:
    if status not in {"sending", "sent", "failed", "unknown"}:
        raise ValueError("invalid delivery status")
    expected_status = "available" if status == "sending" else "sending"
    cursor = connection.execute(
        "UPDATE messages SET delivery_status=? WHERE id=? AND role='assistant' "
        "AND delivery_status=?",
        (status, message_id, expected_status),
    )
    connection.commit()
    return cursor.rowcount == 1


def recover_unknown_deliveries(
    connection: sqlite3.Connection,
    *,
    channel: str,
) -> int:
    cursor = connection.execute(
        "UPDATE messages SET delivery_status='unknown' "
        "WHERE role='assistant' AND channel=? AND delivery_status='sending'",
        (channel,),
    )
    connection.commit()
    return cursor.rowcount
