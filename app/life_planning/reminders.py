from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from app.autonomy.intentions import _notification_usage
from app.autonomy.policy import NotificationContext, notification_gate
from app.autonomy.preferences import current_profile_revision
from app.memory.store import utc_text


REMINDER_NAMESPACE = UUID("39d0b5e2-0bf3-4b15-89dd-f669811c4a2e")
CATEGORY = "calendar_reminder"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def create_calendar_reminder(
    connection: sqlite3.Connection,
    *,
    planned_item_id: str,
    item_revision: int,
    event_at: str,
    reminder_before_minutes: int,
    now: datetime,
) -> str:
    """Persist an explicitly confirmed reminder; does not send it."""
    event_time = datetime.fromisoformat(event_at)
    if event_time.tzinfo is None or event_time.utcoffset() is None:
        raise ValueError("calendar reminder event time must be timezone-aware")
    if item_revision < 1 or not 0 <= reminder_before_minutes <= 10_080:
        raise ValueError("calendar reminder parameters are invalid")
    reminder_id = str(uuid5(REMINDER_NAMESPACE, f"{planned_item_id}:{item_revision}"))
    due_at = event_time - timedelta(minutes=reminder_before_minutes)
    expires_at = event_time + timedelta(minutes=15)
    connection.execute(
        "INSERT OR IGNORE INTO life_calendar_reminders(id,planned_item_id,item_revision,due_at,"
        "expires_at,status,created_at,updated_at) VALUES (?,?,?,?,?,'scheduled',?,?)",
        (
            reminder_id,
            planned_item_id,
            item_revision,
            utc_text(due_at),
            utc_text(expires_at),
            utc_text(now),
            utc_text(now),
        ),
    )
    return reminder_id


def _reminder_text(item: sqlite3.Row, *, timezone_name: str) -> str:
    value = item["starts_at"] or item["due_at"]
    local_time = datetime.fromisoformat(value).astimezone(ZoneInfo(timezone_name))
    if item["entry_type"] == "appointment":
        line = f"提醒你一下：「{item['title']}」将在 {local_time:%m月%d日 %H:%M} 开始。"
    else:
        line = f"提醒你一下：「{item['title']}」的截止时间是 {local_time:%m月%d日 %H:%M}。"
    if item["location"]:
        line += f"地点：{item['location']}。"
    return line


def prepare_due_calendar_reminders(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    autonomy_enabled: bool,
    allowed_categories: tuple[str, ...],
    wechat_proactive_enabled: bool,
    timezone_name: str,
    quiet_start: str,
    quiet_end: str,
    max_messages_daily: int,
    minimum_interval_minutes: int,
    expected_profile_revision: int | None = None,
    limit: int = 20,
) -> int:
    """Queue due reminders only after all local permission and timing gates pass."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("calendar reminder clock must be timezone-aware")
    if not autonomy_enabled or not wechat_proactive_enabled or CATEGORY not in allowed_categories:
        return 0
    now_text = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (
            expected_profile_revision is not None
            and current_profile_revision(connection) != expected_profile_revision
        ):
            connection.rollback()
            return 0

        connection.execute(
            "UPDATE life_calendar_reminders SET status=(SELECT CASE outbox.status "
            "WHEN 'sent' THEN 'sent' WHEN 'failed' THEN 'failed' WHEN 'unknown' THEN 'unknown' "
            "WHEN 'cancelled' THEN 'cancelled' END FROM outbox WHERE outbox.id=life_calendar_reminders.outbox_id), "
            "updated_at=? WHERE status='queued' AND outbox_id IN "
            "(SELECT id FROM outbox WHERE status IN ('sent','failed','unknown','cancelled'))",
            (now_text,),
        )

        stale = list(connection.execute(
            "SELECT r.id,r.outbox_id FROM life_calendar_reminders AS r "
            "JOIN planned_life_items AS i ON i.id=r.planned_item_id "
            "WHERE r.status IN ('scheduled','queued') "
            "AND (i.status!='confirmed' OR i.revision!=r.item_revision)"
        ))
        for row in stale:
            if row["outbox_id"]:
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? "
                    "WHERE id=? AND status='pending'",
                    (now_text, row["outbox_id"]),
                )
            connection.execute(
                "UPDATE life_calendar_reminders SET status='cancelled',updated_at=? WHERE id=?",
                (now_text, row["id"]),
            )

        connection.execute(
            "UPDATE life_calendar_reminders SET status='expired',updated_at=? "
            "WHERE status='scheduled' AND expires_at<=?",
            (now_text, now_text),
        )
        blocked = connection.execute(
            "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (CATEGORY,)
        ).fetchone() is not None
        due = list(connection.execute(
            "SELECT r.id,r.planned_item_id,r.item_revision,r.expires_at,i.title,i.entry_type,"
            "i.starts_at,i.due_at,i.timezone_name,i.location FROM life_calendar_reminders AS r "
            "JOIN planned_life_items AS i ON i.id=r.planned_item_id "
            "WHERE r.status='scheduled' AND r.due_at<=? AND r.expires_at>? "
            "AND i.status='confirmed' AND i.revision=r.item_revision "
            "ORDER BY r.due_at,r.id LIMIT ?",
            (now_text, now_text, limit),
        ))
        queued = 0
        for row in due:
            daily_sent, minutes_since_last = _notification_usage(
                connection,
                now=now,
                timezone_name=timezone_name,
                include_pending=True,
                channel="personal_wechat",
            )
            gate = notification_gate(
                now,
                NotificationContext(
                    autonomy_enabled=True,
                    category_allowed=True,
                    category_stopped=blocked,
                    quiet_start=quiet_start,
                    quiet_end=quiet_end,
                    timezone=timezone_name,
                    daily_sent=daily_sent,
                    max_daily=max_messages_daily,
                    minutes_since_last=minutes_since_last,
                    minimum_interval_minutes=minimum_interval_minutes,
                    budget_available_micro=0,
                    estimated_cost_micro=0,
                    expires_at=datetime.fromisoformat(row["expires_at"]),
                ),
            )
            if gate != "allowed":
                continue

            action_id = str(uuid5(REMINDER_NAMESPACE, f"action:{row['id']}"))
            outbox_id = str(uuid5(REMINDER_NAMESPACE, f"outbox:{row['id']}"))
            message = _reminder_text(row, timezone_name=timezone_name)
            decision = {
                "category": CATEGORY,
                "reason_code": "confirmed_calendar_reminder_due",
                "outcome": "queued_for_personal_wechat",
                "calendar_reminder_id": row["id"],
                "goal_executed": False,
                "message_sent": False,
            }
            connection.execute(
                "INSERT OR IGNORE INTO actions(id,kind,score,reason_code,evidence_json,decision_json,"
                "status,expires_at,created_at) VALUES (?,'notify',1.0,?,?,?,'pending',?,?)",
                (
                    action_id,
                    "confirmed_calendar_reminder_due",
                    _canonical([row["planned_item_id"]]),
                    _canonical(decision),
                    row["expires_at"],
                    now_text,
                ),
            )
            connection.execute(
                "INSERT OR IGNORE INTO outbox(id,action_id,channel,target_ref,payload_json,status,"
                "expires_at,created_at,updated_at) VALUES (?,?,'personal_wechat','owner',?,"
                "'pending',?,?,?)",
                (
                    outbox_id,
                    action_id,
                    _canonical({"category": CATEGORY, "text": message}),
                    row["expires_at"],
                    now_text,
                    now_text,
                ),
            )
            connection.execute(
                "UPDATE life_calendar_reminders SET status='queued',outbox_id=?,updated_at=? "
                "WHERE id=? AND status='scheduled'",
                (outbox_id, now_text, row["id"]),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()), "scheduler", "calendar_reminder.queued", "calendar_reminder",
                    row["id"], row["planned_item_id"], "pending", now_text,
                ),
            )
            queued += 1
        connection.commit()
        return queued
    except Exception:
        connection.rollback()
        raise

