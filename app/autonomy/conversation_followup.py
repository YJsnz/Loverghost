from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from uuid import UUID, uuid5

from app.autonomy.policy import is_quiet_time
from app.autonomy.preferences import get_autonomy_profile
from app.memory.store import utc_text
from app.settings import Settings


CATEGORY = "conversation_followup"
FOLLOWUP_NAMESPACE = UUID("bb07b7b8-a76c-4e49-9a15-16ee68d1187c")
FIRST_DELAY = timedelta(hours=3)
SECOND_DELAY = timedelta(hours=4)
FIRST_EXPIRY_AFTER_DUE = timedelta(hours=12)
SECOND_EXPIRY_AFTER_DUE = timedelta(hours=12)


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _is_question(text: str) -> bool:
    value = text.rstrip()
    closers = "\"'”’」』）)]}"
    while value and value[-1] in closers:
        value = value[:-1].rstrip()
    return value.endswith(("?", "？"))


def _is_authorized(connection: sqlite3.Connection, *, settings: Settings) -> bool:
    if not settings.channels.wechat_enabled or not settings.channels.wechat_proactive_enabled:
        return False
    snapshot = get_autonomy_profile(connection, settings=settings)
    effective = snapshot.effective
    return bool(
        effective.autonomy_enabled
        and effective.wechat_proactive_enabled
        and CATEGORY in effective.allowed_categories
        and CATEGORY in settings.autonomy.allowed_categories
    )


def _has_newer_user_message(
    connection: sqlite3.Connection, *, conversation_id: str, source_created_at: str
) -> bool:
    return connection.execute(
        "SELECT 1 FROM messages WHERE conversation_id=? AND role='user' AND deleted_at IS NULL "
        "AND created_at>? LIMIT 1",
        (conversation_id, source_created_at),
    ).fetchone() is not None


def schedule_after_delivered_question(
    connection: sqlite3.Connection,
    *,
    message_id: str,
    now: datetime,
    settings: Settings,
) -> bool:
    """Persist one first-stage follow-up only for an authorized, delivered WeChat question."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("conversation follow-up needs an aware timestamp")
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        message = connection.execute(
            "SELECT m.id,m.conversation_id,m.content,m.created_at,m.delivery_status,m.deleted_at,"
            "m.channel,e.source FROM messages m LEFT JOIN events e ON e.id=m.event_id WHERE m.id=?",
            (message_id,),
        ).fetchone()
        if (
            message is None
            or message["channel"] != "personal_wechat"
            or message["source"] != "personal_wechat"
            or message["delivery_status"] != "sent"
            or message["deleted_at"] is not None
            or not _is_question(message["content"])
            or _has_newer_user_message(
                connection,
                conversation_id=message["conversation_id"],
                source_created_at=message["created_at"],
            )
            or not _is_authorized(connection, settings=settings)
            or connection.execute(
                "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (CATEGORY,)
            ).fetchone()
            is not None
        ):
            connection.commit()
            return False
        due_at = utc_text(now + FIRST_DELAY)
        expires_at = utc_text(now + FIRST_DELAY + FIRST_EXPIRY_AFTER_DUE)
        followup_id = str(uuid5(FOLLOWUP_NAMESPACE, f"{message_id}:1"))
        cursor = connection.execute(
            "INSERT OR IGNORE INTO conversation_followups"
            "(id,conversation_id,source_message_id,stage,due_at,expires_at,status,created_at,updated_at) "
            "VALUES (?,?,?,1,?,?,'scheduled',?,?)",
            (
                followup_id,
                message["conversation_id"],
                message_id,
                due_at,
                expires_at,
                timestamp,
                timestamp,
            ),
        )
        if cursor.rowcount:
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid5(FOLLOWUP_NAMESPACE, f"audit:{followup_id}:scheduled")),
                    "scheduler",
                    "conversation_followup.scheduled",
                    "conversation_followup",
                    followup_id,
                    message_id,
                    "stage_1_after_3h",
                    timestamp,
                ),
            )
        connection.commit()
        return bool(cursor.rowcount)
    except Exception:
        connection.rollback()
        raise


def cancel_for_new_user_message(
    connection: sqlite3.Connection, *, conversation_id: str, now: datetime
) -> int:
    """Cancel scheduled/queued follow-ups atomically with an incoming user message."""
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversation_followups'"
    ).fetchone()
    if table is None:
        return 0
    timestamp = utc_text(now)
    rows = list(
        connection.execute(
            "SELECT id,outbox_id FROM conversation_followups WHERE conversation_id=? "
            "AND status IN ('scheduled','queued','sending')",
            (conversation_id,),
        )
    )
    for row in rows:
        connection.execute(
            "UPDATE conversation_followups SET status='cancelled',cancel_reason='user_replied',updated_at=? "
            "WHERE id=? AND status IN ('scheduled','queued','sending')",
            (timestamp, row["id"]),
        )
        if row["outbox_id"]:
            pending = connection.execute(
                "SELECT action_id,message_id FROM outbox WHERE id=? AND status='pending'",
                (row["outbox_id"],),
            ).fetchone()
            if pending is not None:
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                    (timestamp, row["outbox_id"]),
                )
                connection.execute(
                    "UPDATE actions SET status='cancelled' WHERE id=? AND status IN ('pending','prepared')",
                    (pending["action_id"],),
                )
                if pending["message_id"]:
                    connection.execute(
                        "UPDATE messages SET delivery_status='cancelled' "
                        "WHERE id=? AND delivery_status='available'",
                        (pending["message_id"],),
                    )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid5(FOLLOWUP_NAMESPACE, f"audit:{row['id']}:user-replied:{timestamp}")),
                "channel",
                "conversation_followup.cancelled",
                "conversation_followup",
                row["id"],
                row["id"],
                "user_replied",
                timestamp,
            ),
        )
    return len(rows)


def _cancel_followup(
    connection: sqlite3.Connection, *, row, reason: str, now_text: str
) -> None:
    connection.execute(
        "UPDATE conversation_followups SET status='cancelled',cancel_reason=?,updated_at=? "
        "WHERE id=? AND status='scheduled'",
        (reason, now_text, row["id"]),
    )
    connection.execute(
        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            str(uuid5(FOLLOWUP_NAMESPACE, f"audit:{row['id']}:{reason}")),
            "scheduler",
            "conversation_followup.cancelled",
            "conversation_followup",
            row["id"],
            row["id"],
            reason,
            now_text,
        ),
    )


def _message_for_stage(stage: int) -> str:
    if stage == 1:
        return "欸，来轻轻探个头～你现在在忙什么呀？有空再回我就好。"
    return "欸，我再探头一下就收工啦～想聊天的时候再来找我就好，我不连着敲门啦。"


def prepare_due_followups(
    connection: sqlite3.Connection, *, now: datetime, settings: Settings
) -> int:
    """Move due, still-relevant stages to the existing owner-only outbound queue."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("conversation follow-up needs an aware timestamp")
    now_text = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        expired = list(
            connection.execute(
                "SELECT f.id,f.outbox_id,o.action_id,o.message_id FROM conversation_followups f "
                "LEFT JOIN outbox o ON o.id=f.outbox_id "
                "WHERE f.status IN ('scheduled','queued') AND f.expires_at<=? LIMIT 100",
                (now_text,),
            )
        )
        for row in expired:
            connection.execute(
                "UPDATE conversation_followups SET status='expired',cancel_reason='followup_expired',updated_at=? "
                "WHERE id=? AND status IN ('scheduled','queued')",
                (now_text, row["id"]),
            )
            if row["outbox_id"]:
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                    (now_text, row["outbox_id"]),
                )
            if row["action_id"]:
                connection.execute(
                    "UPDATE actions SET status='cancelled' WHERE id=? AND status IN ('pending','prepared')",
                    (row["action_id"],),
                )
            if row["message_id"]:
                connection.execute(
                    "UPDATE messages SET delivery_status='cancelled' "
                    "WHERE id=? AND delivery_status='available'",
                    (row["message_id"],),
                )
        due = list(
            connection.execute(
                "SELECT * FROM conversation_followups WHERE status='scheduled' AND due_at<=? "
                "AND expires_at>? ORDER BY due_at,id LIMIT 25",
                (now_text, now_text),
            )
        )
        prepared = 0
        for row in due:
            if not _is_authorized(connection, settings=settings):
                _cancel_followup(connection, row=row, reason="authorization_unavailable", now_text=now_text)
                continue
            blocked = connection.execute(
                "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (CATEGORY,)
            ).fetchone()
            source = connection.execute(
                "SELECT m.created_at,m.deleted_at,m.delivery_status,m.channel,e.source "
                "FROM messages m LEFT JOIN events e ON e.id=m.event_id WHERE m.id=?",
                (row["source_message_id"],),
            ).fetchone()
            if (
                blocked is not None
                or source is None
                or source["deleted_at"] is not None
                or source["delivery_status"] != "sent"
                or source["channel"] != "personal_wechat"
                or source["source"] != "personal_wechat"
                or _has_newer_user_message(
                    connection,
                    conversation_id=row["conversation_id"],
                    source_created_at=source["created_at"],
                )
            ):
                _cancel_followup(connection, row=row, reason="source_no_longer_current", now_text=now_text)
                continue
            if is_quiet_time(
                now,
                timezone=settings.identity.timezone,
                quiet_start=get_autonomy_profile(connection, settings=settings).effective.quiet_start,
                quiet_end=get_autonomy_profile(connection, settings=settings).effective.quiet_end,
            ):
                continue
            outbox_id = str(uuid5(FOLLOWUP_NAMESPACE, f"outbox:{row['id']}"))
            action_id = str(uuid5(FOLLOWUP_NAMESPACE, f"action:{row['id']}"))
            decision = {
                "reason_code": "conversation_pause_followup_due",
                "category": CATEGORY,
                "stage": row["stage"],
                "source_message_id": row["source_message_id"],
                "message_sent": False,
                "goal_executed": False,
            }
            payload = {
                "category": CATEGORY,
                "followup_id": row["id"],
                "stage": row["stage"],
                "text": _message_for_stage(row["stage"]),
            }
            connection.execute(
                "INSERT OR IGNORE INTO actions(id,kind,score,reason_code,evidence_json,decision_json,status,expires_at,created_at) "
                "VALUES (?,'notify',0.5,'conversation_pause_followup_due',?,?,?,?,?)",
                (
                    action_id,
                    _canonical([f"message:{row['source_message_id']}"]),
                    _canonical(decision),
                    "pending",
                    row["expires_at"],
                    now_text,
                ),
            )
            connection.execute(
                "INSERT OR IGNORE INTO outbox(id,action_id,channel,target_ref,payload_json,status,expires_at,created_at,updated_at) "
                "VALUES (?,?, 'personal_wechat','owner',?,'pending',?,?,?)",
                (outbox_id, action_id, _canonical(payload), row["expires_at"], now_text, now_text),
            )
            cursor = connection.execute(
                "UPDATE conversation_followups SET status='queued',outbox_id=?,updated_at=? "
                "WHERE id=? AND status='scheduled'",
                (outbox_id, now_text, row["id"]),
            )
            if cursor.rowcount:
                prepared += 1
                connection.execute(
                    "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (
                        str(uuid5(FOLLOWUP_NAMESPACE, f"audit:{row['id']}:queued")),
                        "scheduler",
                        "conversation_followup.queued",
                        "conversation_followup",
                        row["id"],
                        outbox_id,
                        "success",
                        now_text,
                    ),
                )
        connection.commit()
        return prepared
    except Exception:
        connection.rollback()
        raise


def mark_followup_sending(connection: sqlite3.Connection, *, followup_id: str, now: datetime) -> bool:
    cursor = connection.execute(
        "UPDATE conversation_followups SET status='sending',updated_at=? "
        "WHERE id=? AND status='queued'",
        (utc_text(now), followup_id),
    )
    return cursor.rowcount == 1


def followup_is_current_before_send(
    connection: sqlite3.Connection,
    *,
    followup_id: str,
    now: datetime,
    expected_profile_revision: int | None,
) -> bool:
    """Last local check immediately before invoking the external channel adapter."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute(
            "SELECT f.status,f.conversation_id,f.expires_at,m.created_at,m.deleted_at,m.delivery_status "
            "FROM conversation_followups f JOIN messages m ON m.id=f.source_message_id WHERE f.id=?",
            (followup_id,),
        ).fetchone()
        current_revision = connection.execute(
            "SELECT revision FROM settings WHERE key='autonomy.user_profile.v1'"
        ).fetchone()
        revision = int(current_revision[0]) if current_revision else 0
        valid = bool(
            row is not None
            and row["status"] == "sending"
            and row["deleted_at"] is None
            and row["delivery_status"] == "sent"
            and datetime.fromisoformat(row["expires_at"]) > now
            and connection.execute(
                "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (CATEGORY,)
            ).fetchone() is None
            and not _has_newer_user_message(
                connection,
                conversation_id=row["conversation_id"],
                source_created_at=row["created_at"],
            )
            and (
                expected_profile_revision is None or revision == expected_profile_revision
            )
        )
        if not valid and row is not None:
            connection.execute(
                "UPDATE conversation_followups SET status='cancelled',cancel_reason='pre_send_recheck',updated_at=? "
                "WHERE id=? AND status='sending'",
                (utc_text(now), followup_id),
            )
        connection.commit()
        return valid
    except Exception:
        connection.rollback()
        raise


def mark_followup_result(
    connection: sqlite3.Connection, *, outbox_id: str, status: str, now: datetime
) -> None:
    if status not in {"sent", "failed", "unknown", "cancelled"}:
        raise ValueError("invalid conversation follow-up result")
    timestamp = utc_text(now)
    row = connection.execute(
        "SELECT id,source_message_id,conversation_id,stage,status FROM conversation_followups WHERE outbox_id=?",
        (outbox_id,),
    ).fetchone()
    if row is None or row["status"] != "sending":
        return
    connection.execute(
        "UPDATE conversation_followups SET status=?,sent_at=?,updated_at=? WHERE id=? AND status='sending'",
        (status, timestamp if status == "sent" else None, timestamp, row["id"]),
    )
    if status != "sent" or row["stage"] != 1:
        return
    source = connection.execute(
        "SELECT created_at,deleted_at,delivery_status FROM messages WHERE id=?",
        (row["source_message_id"],),
    ).fetchone()
    if (
        source is None
        or source["deleted_at"] is not None
        or source["delivery_status"] != "sent"
        or _has_newer_user_message(
            connection,
            conversation_id=row["conversation_id"],
            source_created_at=source["created_at"],
        )
    ):
        return
    due_at = utc_text(now + SECOND_DELAY)
    expires_at = utc_text(now + SECOND_DELAY + SECOND_EXPIRY_AFTER_DUE)
    second_id = str(uuid5(FOLLOWUP_NAMESPACE, f"{row['source_message_id']}:2"))
    cursor = connection.execute(
        "INSERT OR IGNORE INTO conversation_followups"
        "(id,conversation_id,source_message_id,stage,due_at,expires_at,status,created_at,updated_at) "
        "VALUES (?,?,?,2,?,?,'scheduled',?,?)",
        (
            second_id,
            row["conversation_id"],
            row["source_message_id"],
            due_at,
            expires_at,
            timestamp,
            timestamp,
        ),
    )
    if cursor.rowcount:
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid5(FOLLOWUP_NAMESPACE, f"audit:{second_id}:scheduled")),
                "scheduler",
                "conversation_followup.scheduled",
                "conversation_followup",
                second_id,
                outbox_id,
                "stage_2_after_4h",
                timestamp,
            ),
        )


def requeue_followup(connection: sqlite3.Connection, *, outbox_id: str, now: datetime) -> None:
    connection.execute(
        "UPDATE conversation_followups SET status='queued',updated_at=? "
        "WHERE outbox_id=? AND status='sending'",
        (utc_text(now), outbox_id),
    )
