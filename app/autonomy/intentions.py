from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from app.channels.base import OutboundMessage
from app.autonomy.conversation_followup import (
    CATEGORY as CONVERSATION_FOLLOWUP_CATEGORY,
    followup_is_current_before_send,
    mark_followup_result,
    mark_followup_sending,
    requeue_followup,
)
from app.memory.store import utc_text
from app.autonomy.policy import NotificationContext, notification_gate
from app.autonomy.preferences import current_profile_revision
from app.cognition.topic_rules import explicit_profile_topic
from app.emotion.continuity import ToneUpdate, record_source_tone_update


INTENTION_NAMESPACE = UUID("7a8dafd0-5ac8-47b8-a717-f9de8bf7c06d")
OUTBOX_MESSAGE_NAMESPACE = UUID("aa4e7805-e2db-4a37-968e-25ad9f5e9256")
ACTIVE_STATUSES = ("proposed", "ready", "running", "waiting", "blocked", "paused")
TERMINAL_STATUSES = ("succeeded", "failed", "cancelled", "expired")
_TERMINAL_SQL = ",".join(f"'{status}'" for status in TERMINAL_STATUSES)
_SAFE_DELIVERY_ERROR = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")


def _safe_delivery_error_code(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and _SAFE_DELIVERY_ERROR.fullmatch(value):
        return value
    return "channel_error"


class IntentionConflict(ValueError):
    pass


class IntentionNotFound(LookupError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _aware(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return utc_text(parsed)


def _public(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "origin": row["origin"],
        "goal": row["goal"],
        "scope": json.loads(row["scope_json"]),
        "priority": row["priority"],
        "status": row["status"],
        "due_at": row["due_at"],
        "next_run_at": row["next_run_at"],
        "expires_at": row["expires_at"],
        "attempts": row["attempts"],
        "max_attempts": row["max_attempts"],
        "evidence": json.loads(row["evidence_json"]),
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_intentions(
    connection: sqlite3.Connection,
    *,
    include_terminal: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("intention limit is outside supported bounds")
    predicate = "1=1" if include_terminal else f"status NOT IN ({_TERMINAL_SQL})"
    rows = connection.execute(
        f"SELECT * FROM intentions WHERE {predicate} ORDER BY priority DESC,created_at,id LIMIT ?",
        (limit,),
    )
    return [_public(row) for row in rows]


def get_intention(connection: sqlite3.Connection, *, intention_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM intentions WHERE id=?", (intention_id,)).fetchone()
    if row is None:
        raise IntentionNotFound(intention_id)
    return _public(row)


def _replay_request(
    connection: sqlite3.Connection, *, key_hash: bytes, request_hash: str
) -> dict[str, Any] | None:
    prior = connection.execute(
        "SELECT request_hash,result_json FROM intention_requests WHERE idempotency_key_hash=?",
        (key_hash,),
    ).fetchone()
    if prior is None:
        return None
    if prior["request_hash"] != request_hash:
        raise IntentionConflict("idempotency key was reused for another request")
    return json.loads(prior["result_json"])


def create_intention(
    connection: sqlite3.Connection,
    *,
    title: str,
    goal: str,
    scope: dict[str, Any],
    due_at: str | None,
    expires_at: str | None,
    priority: int,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    if not title.strip() or len(title) > 240 or not goal.strip() or len(goal) > 1000:
        raise ValueError("intention title or goal is invalid")
    if not isinstance(scope, dict) or len(scope) > 32 or len(_canonical(scope)) > 4096:
        raise ValueError("intention scope is invalid")
    if not 0 <= priority <= 5:
        raise ValueError("intention priority is invalid")
    due = _aware(due_at, "due_at")
    expiry = _aware(expires_at, "expires_at")
    now_text = utc_text(now)
    if expiry and expiry <= now_text:
        raise ValueError("intention expiry must be in the future")
    if due and expiry and due > expiry:
        raise ValueError("intention due_at must precede expires_at")
    request = {
        "title": title.strip(),
        "goal": goal.strip(),
        "scope": scope,
        "due_at": due,
        "expires_at": expiry,
        "priority": priority,
    }
    request_hash = hashlib.sha256(_canonical(request).encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_request(connection, key_hash=key_hash, request_hash=request_hash)
        if replay is not None:
            connection.commit()
            return replay
        intention_id = str(uuid4())
        connection.execute(
            "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,due_at,"
            "next_run_at,expires_at,attempts,max_attempts,evidence_json,revision,created_at,updated_at) "
            "VALUES (?,?, 'user', ?,?,?,'proposed',?,?,?,0,3,'[]',1,?,?)",
            (
                intention_id,
                request["title"],
                request["goal"],
                _canonical(request["scope"]),
                priority,
                due,
                due,
                expiry,
                now_text,
                now_text,
            ),
        )
        row = connection.execute("SELECT * FROM intentions WHERE id=?", (intention_id,)).fetchone()
        result = _public(row)
        connection.execute(
            "INSERT INTO intention_requests(idempotency_key_hash,request_hash,result_json,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, _canonical(result), now_text),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "intention.created", "intention", intention_id, intention_id, "success", now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def update_user_intention(
    connection: sqlite3.Connection,
    *,
    intention_id: str,
    revision: int,
    title: str,
    goal: str,
    due_at: str | None,
    expires_at: str | None,
    priority: int,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128 or revision < 1:
        raise ValueError("invalid intention update")
    title = title.strip()
    goal = goal.strip()
    if not title or len(title) > 240 or not goal or len(goal) > 1000:
        raise ValueError("intention title or goal is invalid")
    if not 0 <= priority <= 5:
        raise ValueError("intention priority is invalid")
    due = _aware(due_at, "due_at")
    expiry = _aware(expires_at, "expires_at")
    now_text = utc_text(now)
    if due and expiry and due > expiry:
        raise ValueError("intention due_at must precede expires_at")

    request = {
        "id": intention_id,
        "revision": revision,
        "title": title,
        "goal": goal,
        "due_at": due,
        "expires_at": expiry,
        "priority": priority,
    }
    request_hash = hashlib.sha256(_canonical(request).encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_request(connection, key_hash=key_hash, request_hash=request_hash)
        if replay is not None:
            connection.commit()
            return replay
        if expiry and expiry <= now_text:
            raise ValueError("intention expiry must be in the future")
        row = connection.execute(
            "SELECT * FROM intentions WHERE id=?", (intention_id,)
        ).fetchone()
        if row is None:
            raise IntentionNotFound(intention_id)
        if row["origin"] != "user" or row["status"] not in {
            "proposed",
            "ready",
            "paused",
        }:
            raise IntentionConflict("only user-managed proposed, ready or paused items can be edited")
        if row["revision"] != revision:
            raise IntentionConflict("intention revision changed")

        next_run_at = due if row["status"] in {"proposed", "ready"} else None
        connection.execute(
            "UPDATE intentions SET title=?,goal=?,due_at=?,next_run_at=?,expires_at=?,priority=?,"
            "revision=revision+1,updated_at=? WHERE id=? AND revision=?",
            (
                title,
                goal,
                due,
                next_run_at,
                expiry,
                priority,
                now_text,
                intention_id,
                revision,
            ),
        )
        connection.execute(
            "UPDATE outbox SET status='cancelled',next_run_at=NULL,lease_token=NULL,"
            "lease_until=NULL,updated_at=? WHERE status='pending' AND action_id IN "
            "(SELECT id FROM actions WHERE intention_id=?)",
            (now_text, intention_id),
        )
        connection.execute(
            "UPDATE actions SET status='cancelled' WHERE intention_id=? "
            "AND status IN ('pending','prepared') AND NOT EXISTS "
            "(SELECT 1 FROM outbox WHERE outbox.action_id=actions.id AND outbox.status='sending')",
            (intention_id,),
        )
        updated = connection.execute(
            "SELECT * FROM intentions WHERE id=?", (intention_id,)
        ).fetchone()
        result = _public(updated)
        connection.execute(
            "INSERT INTO intention_requests(idempotency_key_hash,request_hash,result_json,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, _canonical(result), now_text),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "intention.updated",
                "intention",
                intention_id,
                str(uuid4()),
                "success",
                now_text,
            ),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def transition_intention(
    connection: sqlite3.Connection,
    *,
    intention_id: str,
    revision: int,
    action: str,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    if action not in {"start", "pause", "resume", "complete", "cancel"} or revision < 1:
        raise ValueError("invalid intention transition")
    now_text = utc_text(now)
    request_hash = hashlib.sha256(
        _canonical({"id": intention_id, "revision": revision, "action": action}).encode("utf-8")
    ).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_request(connection, key_hash=key_hash, request_hash=request_hash)
        if replay is not None:
            connection.commit()
            return replay
        row = connection.execute("SELECT * FROM intentions WHERE id=?", (intention_id,)).fetchone()
        if row is None:
            raise IntentionNotFound(intention_id)
        if row["revision"] != revision:
            raise IntentionConflict("intention revision changed")
        current = row["status"]
        if action == "start" and current == "proposed":
            next_status = "ready"
        elif action == "resume" and current == "paused":
            next_status = "ready"
        elif action == "pause" and current in {"ready", "waiting"}:
            next_status = "paused"
        elif action == "complete" and current in {"ready", "running", "waiting", "blocked", "paused"}:
            next_status = "succeeded"
        elif action == "cancel" and current not in TERMINAL_STATUSES:
            next_status = "cancelled"
        else:
            raise IntentionConflict("transition is not allowed from the current status")
        next_run_at = row["next_run_at"]
        if next_status in {"paused", "cancelled", "succeeded"}:
            next_run_at = None
        if next_status == "succeeded":
            evidence = json.loads(row["evidence_json"])
            evidence.append({"kind": "explicit_user_completion", "confirmed_at": now_text})
            connection.execute(
                "UPDATE intentions SET evidence_json=? WHERE id=?",
                (_canonical(evidence), intention_id),
            )
        elif next_status == "ready" and next_run_at is None and row["due_at"]:
            next_run_at = row["due_at"]
        connection.execute(
            "UPDATE intentions SET status=?,next_run_at=?,lease_token=NULL,lease_until=NULL,"
            "revision=revision+1,updated_at=? WHERE id=? AND revision=?",
            (next_status, next_run_at, now_text, intention_id, revision),
        )
        if next_status in {"paused", "cancelled"}:
            connection.execute(
                "UPDATE outbox SET status='cancelled',updated_at=? WHERE status='pending' "
                "AND action_id IN (SELECT id FROM actions WHERE intention_id=?)",
                (now_text, intention_id),
            )
            connection.execute(
                "UPDATE actions SET status='cancelled' WHERE intention_id=? AND status IN ('pending','prepared')",
                (intention_id,),
            )
        elif next_status == "succeeded":
            connection.execute(
                "UPDATE actions SET status='acknowledged' WHERE intention_id=? AND status='prepared'",
                (intention_id,),
            )
        updated = connection.execute("SELECT * FROM intentions WHERE id=?", (intention_id,)).fetchone()
        result = _public(updated)
        connection.execute(
            "INSERT INTO intention_requests(idempotency_key_hash,request_hash,result_json,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, _canonical(result), now_text),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", f"intention.{action}", "intention", intention_id, str(uuid4()), "success", now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def process_due_intentions(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    autonomy_enabled: bool,
    allowed_categories: tuple[str, ...] = (),
    timezone_name: str = "Asia/Shanghai",
    quiet_start: str = "22:30",
    quiet_end: str = "08:00",
    max_messages_daily: int = 2,
    minimum_interval_minutes: int = 120,
    budget_available_micro: int = 0,
    notify_threshold: float = 0.45,
    expected_profile_revision: int | None = None,
    selected_intention_id: str | None = None,
    wechat_proactive_enabled: bool = False,
    limit: int = 50,
) -> int:
    """Record due internal reminders atomically; never executes goals or sends messages."""
    now_text = utc_text(now)
    if not autonomy_enabled:
        return 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (
            expected_profile_revision is not None
            and current_profile_revision(connection) != expected_profile_revision
        ):
            connection.rollback()
            return 0
        expired = list(
            connection.execute(
                f"SELECT id,status FROM intentions WHERE status NOT IN ({_TERMINAL_SQL}) "
                "AND expires_at IS NOT NULL AND expires_at<=? LIMIT ?",
                (now_text, limit),
            )
        )
        for row in expired:
            connection.execute(
                "UPDATE intentions SET status='expired',next_run_at=NULL,lease_token=NULL,"
                "lease_until=NULL,revision=revision+1,updated_at=? WHERE id=?",
                (now_text, row["id"]),
            )
        if selected_intention_id is None:
            due = list(
                connection.execute(
                    "SELECT id,title,goal,revision,due_at,expires_at,origin,scope_json FROM intentions "
                    "WHERE status='ready' AND next_run_at IS NOT NULL AND next_run_at<=? "
                    "AND (expires_at IS NULL OR expires_at>?) ORDER BY priority DESC,next_run_at,id LIMIT ?",
                    (now_text, now_text, limit),
                )
            )
        else:
            due = list(
                connection.execute(
                    "SELECT id,title,goal,revision,due_at,expires_at,origin,scope_json FROM intentions "
                    "WHERE id=? AND status='ready' AND next_run_at IS NOT NULL AND next_run_at<=? "
                    "AND (expires_at IS NULL OR expires_at>?) LIMIT 1",
                    (selected_intention_id, now_text, now_text),
                )
            )
        for row in due:
            action_id = str(uuid5(INTENTION_NAMESPACE, f"due:{row['id']}:{row['revision']}"))
            is_care_followup = row["origin"] == "motivation.care"
            category = "world_followup" if is_care_followup else "intention_reminder"
            scope = json.loads(row["scope_json"])
            world_event_id = scope.get("world_event_id") if is_care_followup else None
            delivery_channel = (
                "personal_wechat"
                if is_care_followup and wechat_proactive_enabled and isinstance(world_event_id, str)
                else "web"
            )
            target_ref = "owner" if delivery_channel == "personal_wechat" else "primary"
            required_categories = {category}
            if is_care_followup:
                required_categories.add("intention_reminder")
            category_stopped = any(
                connection.execute(
                    "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (required,)
                ).fetchone()
                is not None
                for required in required_categories
            )
            daily_sent, minutes_since_last = _notification_usage(
                connection,
                now=now,
                timezone_name=timezone_name,
                include_pending=True,
                channel=delivery_channel,
            )
            gate_reason = notification_gate(
                now,
                NotificationContext(
                    autonomy_enabled=autonomy_enabled,
                    category_allowed=required_categories.issubset(allowed_categories),
                    category_stopped=category_stopped,
                    quiet_start=quiet_start,
                    quiet_end=quiet_end,
                    timezone=timezone_name,
                    daily_sent=daily_sent,
                    max_daily=max_messages_daily,
                    minutes_since_last=minutes_since_last,
                    minimum_interval_minutes=minimum_interval_minutes,
                    budget_available_micro=budget_available_micro,
                    estimated_cost_micro=0,
                    expires_at=(
                        datetime.fromisoformat(row["expires_at"])
                        if row["expires_at"]
                        else None
                    ),
                ),
            )
            time_segment = _time_segment(now, timezone_name)
            feedback_adjustment = feedback_score_adjustment(
                connection, category=category, time_segment=time_segment
            )
            score = max(0.0, min(1.0, 0.5 + feedback_adjustment))
            if gate_reason == "allowed" and score < notify_threshold:
                gate_reason = "score_below_threshold"
            is_allowed = gate_reason == "allowed"
            decision = {
                "reason_code": "intention_due" if is_allowed else gate_reason,
                "category": category,
                "time_segment": time_segment,
                "base_score": 0.5,
                "feedback_adjustment": feedback_adjustment,
                "adjusted_score": score,
                "outcome": (
                    "queued_for_personal_wechat"
                    if is_allowed and delivery_channel == "personal_wechat"
                    else "queued_for_local_web"
                    if is_allowed
                    else "prepared_for_user_review"
                ),
                "goal_executed": False,
                "message_sent": False,
            }
            connection.execute(
                "INSERT OR IGNORE INTO actions(id,intention_id,kind,score,reason_code,evidence_json,"
                "decision_json,status,expires_at,created_at) VALUES (?,?, 'notify',?,?,?,?,?,?,?)",
                (
                    action_id,
                    row["id"],
                    score,
                    decision["reason_code"],
                    _canonical([world_event_id] if world_event_id else []),
                    _canonical(decision),
                    "pending" if is_allowed else "prepared",
                    row["expires_at"],
                    now_text,
                ),
            )
            if is_allowed:
                outbox_id = str(uuid5(INTENTION_NAMESPACE, f"outbox:{action_id}"))
                payload = {"category": category}
                if delivery_channel == "web":
                    payload["text"] = (
                        f"近期安排：{row['title']}。需要我帮你准备或聊聊吗？"
                        if is_care_followup
                        else f"到期提醒：{row['title']}。请检查当前状态；系统没有执行该目标。"
                    )
                if world_event_id:
                    payload["source_world_event_id"] = world_event_id
                connection.execute(
                    "INSERT OR IGNORE INTO outbox(id,action_id,channel,target_ref,payload_json,status,"
                    "expires_at,created_at,updated_at) VALUES (?,?,?,?,?,'pending',?,?,?)",
                    (
                        outbox_id,
                        action_id,
                        delivery_channel,
                        target_ref,
                        _canonical(payload),
                        row["expires_at"],
                        now_text,
                        now_text,
                    ),
                )
                if delivery_channel == "personal_wechat" and world_event_id:
                    connection.execute(
                        "INSERT OR IGNORE INTO proactive_message_drafts"
                        "(outbox_id,status,created_at,updated_at) VALUES (?,'queued',?,?)",
                        (outbox_id, now_text, now_text),
                    )
            connection.execute(
                "UPDATE intentions SET status='waiting',next_run_at=NULL,"
                "revision=revision+1,updated_at=? WHERE id=? AND revision=? AND status='ready'",
                (now_text, row["id"], row["revision"]),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (str(uuid4()), "scheduler", "intention.due", "intention", row["id"], action_id, "prepared", now_text),
            )
        connection.commit()
        return len(due)
    except Exception:
        connection.rollback()
        raise


def _notification_usage(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    timezone_name: str,
    include_pending: bool = False,
    channel: str = "web",
    exclude_outbox_id: str | None = None,
) -> tuple[int, int | None]:
    local_date = now.astimezone(ZoneInfo(timezone_name)).date()
    statuses = "('sent','pending','sending')" if include_pending else "('sent')"
    rows = [
        (row["status"], datetime.fromisoformat(row["updated_at"] if row["status"] == "sent" else row["created_at"]))
        for row in connection.execute(
            f"SELECT status,created_at,updated_at FROM outbox WHERE status IN {statuses} AND channel=? "
            "AND (? IS NULL OR id!=?)",
            (channel, exclude_outbox_id, exclude_outbox_id),
        )
    ]
    todays = [
        sent_at
        for _, sent_at in rows
        if sent_at.astimezone(ZoneInfo(timezone_name)).date() == local_date
    ]
    if not todays:
        return 0, None
    last_sent = max(todays)
    minutes_since_last = int((now.astimezone(timezone.utc) - last_sent.astimezone(timezone.utc)).total_seconds() // 60)
    return len(todays), minutes_since_last


def _time_segment(now: datetime, timezone_name: str) -> str:
    hour = now.astimezone(ZoneInfo(timezone_name)).hour
    if hour < 6:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 18:
        return "afternoon"
    return "evening"


def feedback_score_adjustment(
    connection: sqlite3.Connection, *, category: str, time_segment: str
) -> float:
    """Return a small, sample-gated adjustment from category/segment feedback."""
    row = connection.execute(
        "SELECT alpha,beta,sample_count FROM autonomy_feedback_stats "
        "WHERE category=? AND time_segment=?",
        (category, time_segment),
    ).fetchone()
    if row is None or row["sample_count"] < 10:
        return 0.0
    posterior_mean = row["alpha"] / (row["alpha"] + row["beta"])
    return max(-0.1, min(0.1, (posterior_mean - 0.5) * 0.2))


def deliver_pending_web_outbox(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    autonomy_enabled: bool,
    allowed_categories: tuple[str, ...],
    timezone_name: str,
    quiet_start: str,
    quiet_end: str,
    max_messages_daily: int,
    minimum_interval_minutes: int,
    budget_available_micro: int,
    notify_threshold: float = 0.45,
    expected_profile_revision: int | None = None,
    limit: int = 50,
) -> int:
    """Deliver only to the local web inbox, with policy rechecked in its commit transaction."""
    if not autonomy_enabled:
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
        pending = list(
            connection.execute(
                "SELECT o.id,o.action_id,o.target_ref,o.payload_json,o.expires_at,a.intention_id "
                "FROM outbox AS o JOIN actions AS a ON a.id=o.action_id "
                "WHERE o.status='pending' AND o.channel='web' "
                "AND (o.next_run_at IS NULL OR o.next_run_at<=?) "
                "ORDER BY o.created_at,o.id LIMIT ?",
                (now_text, limit),
            )
        )
        delivered = 0
        for outbox_row in pending:
            payload = json.loads(outbox_row["payload_json"])
            category = payload.get("category")
            intention = (
                connection.execute(
                    "SELECT status FROM intentions WHERE id=?", (outbox_row["intention_id"],)
                ).fetchone()
                if outbox_row["intention_id"]
                else None
            )
            invalid_intention = intention is not None and intention["status"] not in {"waiting"}
            if not isinstance(category, str) or invalid_intention:
                reason = "intention_no_longer_eligible"
            else:
                blocked = connection.execute(
                    "SELECT 1 FROM autonomy_category_blocks WHERE category=?", (category,)
                ).fetchone() is not None
                daily_sent, minutes_since_last = _notification_usage(
                    connection, now=now, timezone_name=timezone_name
                )
                reason = notification_gate(
                    now,
                    NotificationContext(
                        autonomy_enabled=autonomy_enabled,
                        category_allowed=category in allowed_categories,
                        category_stopped=blocked,
                        quiet_start=quiet_start,
                        quiet_end=quiet_end,
                        timezone=timezone_name,
                        daily_sent=daily_sent,
                        max_daily=max_messages_daily,
                        minutes_since_last=minutes_since_last,
                        minimum_interval_minutes=minimum_interval_minutes,
                        budget_available_micro=budget_available_micro,
                        estimated_cost_micro=0,
                        expires_at=(
                            datetime.fromisoformat(outbox_row["expires_at"])
                            if outbox_row["expires_at"]
                            else None
                        ),
                    ),
                )
                if reason == "allowed":
                    segment = _time_segment(now, timezone_name)
                    adjustment = feedback_score_adjustment(
                        connection, category=category, time_segment=segment
                    )
                    adjusted_score = max(0.0, min(1.0, 0.5 + adjustment))
                    if adjusted_score < notify_threshold:
                        reason = "score_below_threshold"
            if reason != "allowed":
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                    (now_text, outbox_row["id"]),
                )
                connection.execute(
                    "UPDATE actions SET status='denied',reason_code=?,decision_json=json_set(decision_json,"
                    "'$.reason_code',?,'$.outcome','cancelled_before_delivery') WHERE id=?",
                    (reason, reason, outbox_row["action_id"]),
                )
                continue
            message_id = str(uuid5(OUTBOX_MESSAGE_NAMESPACE, outbox_row["id"]))
            connection.execute(
                "INSERT OR IGNORE INTO messages(id,event_id,conversation_id,role,channel,content,"
                "created_at,delivery_status) VALUES (?,NULL,?,'assistant','web',?,?,'available')",
                (message_id, outbox_row["target_ref"], payload["text"], now_text),
            )
            connection.execute(
                "UPDATE outbox SET status='sent',message_id=?,attempts=attempts+1,updated_at=? "
                "WHERE id=? AND status='pending'",
                (message_id, now_text, outbox_row["id"]),
            )
            connection.execute(
                "UPDATE actions SET status='sent',decision_json=json_set(decision_json,"
                "'$.message_sent',true,'$.outcome','delivered_to_local_web') WHERE id=?",
                (outbox_row["action_id"],),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (str(uuid4()), "scheduler", "outbox.web_delivered", "outbox", outbox_row["id"], message_id, "success", now_text),
            )
            delivered += 1
        connection.commit()
        return delivered
    except Exception:
        connection.rollback()
        raise


def record_feedback(
    connection: sqlite3.Connection,
    *,
    action_id: str,
    kind: str,
    idempotency_key: str,
    now: datetime,
    timezone_name: str = "Asia/Shanghai",
) -> dict[str, Any]:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    if kind not in {"helpful", "irrelevant", "disturbing", "stop"}:
        raise ValueError("unsupported feedback kind")
    request = {"action_id": action_id, "kind": kind}
    request_hash = hashlib.sha256(_canonical(request).encode("utf-8")).hexdigest()
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    now_text = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        prior = connection.execute(
            "SELECT request_hash,feedback_id FROM feedback_requests WHERE idempotency_key_hash=?",
            (key_hash,),
        ).fetchone()
        if prior is not None:
            if prior["request_hash"] != request_hash:
                raise IntentionConflict("idempotency key was reused for another feedback")
            row = connection.execute(
                "SELECT id,action_id,kind,created_at FROM feedback WHERE id=?",
                (prior["feedback_id"],),
            ).fetchone()
            connection.commit()
            return dict(row)
        action = connection.execute(
            "SELECT id,kind,decision_json FROM actions WHERE id=?", (action_id,)
        ).fetchone()
        if action is None:
            raise IntentionNotFound(action_id)
        if connection.execute(
            "SELECT 1 FROM feedback WHERE action_id=?", (action_id,)
        ).fetchone():
            raise IntentionConflict("feedback has already been recorded for this action")
        feedback_id = str(uuid4())
        decision = json.loads(action["decision_json"])
        category = decision.get("category") or action["kind"]
        if not isinstance(category, str) or not category or len(category) > 80:
            raise ValueError("action category is invalid")
        segment = decision.get("time_segment")
        if segment not in {"night", "morning", "afternoon", "evening"}:
            segment = _time_segment(now, timezone_name)
        connection.execute(
            "INSERT INTO feedback(id,action_id,kind,created_at) VALUES (?,?,?,?)",
            (feedback_id, action_id, kind, now_text),
        )
        feedback_tone = {
            "helpful": "warm",
            "irrelevant": "neutral",
            "disturbing": "boundary",
            "stop": "boundary",
        }[kind]
        record_source_tone_update(
            connection,
            source_key=f"feedback:{feedback_id}",
            update=ToneUpdate(tone=feedback_tone),
            now=now,
        )
        positive = 1.0 if kind == "helpful" else 0.0
        negative = 0.5 if kind == "irrelevant" else (1.0 if kind in {"disturbing", "stop"} else 0.0)
        connection.execute(
            "INSERT INTO autonomy_feedback_stats(category,time_segment,alpha,beta,sample_count,updated_at) "
            "VALUES (?,?,?, ?,1,?) ON CONFLICT(category,time_segment) DO UPDATE SET "
            "alpha=autonomy_feedback_stats.alpha+excluded.alpha-1, "
            "beta=autonomy_feedback_stats.beta+excluded.beta-1, "
            "sample_count=autonomy_feedback_stats.sample_count+1,updated_at=excluded.updated_at",
            (category, segment, 1.0 + positive, 1.0 + negative, now_text),
        )
        if kind == "stop":
            connection.execute(
                "INSERT OR IGNORE INTO autonomy_category_blocks(category,source_feedback_id,blocked_at) "
                "VALUES (?,?,?)",
                (category, feedback_id, now_text),
            )
            pending = list(
                connection.execute(
                    "SELECT o.id,o.action_id FROM outbox AS o JOIN actions AS a ON a.id=o.action_id "
                    "WHERE o.status='pending' AND coalesce(json_extract(a.decision_json,'$.category'),a.kind)=?",
                    (category,),
                )
            )
            for outbox_row in pending:
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                    (now_text, outbox_row["id"]),
                )
                connection.execute(
                    "UPDATE actions SET status='cancelled' WHERE id=? AND status IN ('pending','prepared')",
                    (outbox_row["action_id"],),
                )
            if category == CONVERSATION_FOLLOWUP_CATEGORY:
                connection.execute(
                    "UPDATE conversation_followups SET status='cancelled',"
                    "cancel_reason='category_stopped_by_user',updated_at=? "
                    "WHERE status IN ('scheduled','queued','sending')",
                    (now_text,),
                )
        result = {
            "id": feedback_id,
            "action_id": action_id,
            "kind": kind,
            "created_at": now_text,
        }
        connection.execute(
            "INSERT INTO feedback_requests(idempotency_key_hash,request_hash,feedback_id,created_at) "
            "VALUES (?,?,?,?)",
            (key_hash, request_hash, feedback_id, now_text),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "feedback.recorded", "action", action_id, feedback_id, kind, now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


async def deliver_pending_wechat_outbox(
    connection: sqlite3.Connection, *, adapter, now: datetime, autonomy_enabled: bool,
    channel_enabled: bool, allowed_categories: tuple[str,...], timezone_name: str,
    quiet_start: str, quiet_end: str, max_messages_daily: int,
    minimum_interval_minutes: int, budget_available_micro: int,
    notify_threshold: float=0.45, expected_profile_revision: int | None = None,
    limit: int=8,
) -> int:
    """Claim under policy, send once, and retain unknown results without retry."""
    if not autonomy_enabled or not channel_enabled:
        return 0
    now_text=utc_text(now)
    connection.execute('BEGIN IMMEDIATE')
    try:
        if (expected_profile_revision is not None
                and current_profile_revision(connection)!=expected_profile_revision):
            connection.rollback()
            return 0
        pending=list(connection.execute(
            "SELECT o.id,o.action_id,o.target_ref,a.intention_id,a.reason_code,a.decision_json,"
            "o.payload_json,o.expires_at,"
            "i.origin AS intention_origin,i.scope_json,i.status AS intention_status "
            "FROM outbox o JOIN actions a ON a.id=o.action_id "
            "LEFT JOIN intentions i ON i.id=a.intention_id "
            "WHERE o.channel='personal_wechat' AND o.status='pending' "
            "AND (o.next_run_at IS NULL OR o.next_run_at<=?) ORDER BY o.created_at,o.id LIMIT ?",
            (now_text,limit)))
        claimed=[]
        for row in pending:
            payload=json.loads(row['payload_json'])
            category=payload.get('category')
            if category != CONVERSATION_FOLLOWUP_CATEGORY:
                has_fresh_context = getattr(adapter, "has_fresh_proactive_context", None)
                if callable(has_fresh_context) and not has_fresh_context():
                    continue
            intention=connection.execute('SELECT status FROM intentions WHERE id=?',(row['intention_id'],)).fetchone() if row['intention_id'] else None
            blocked=connection.execute('SELECT 1 FROM autonomy_category_blocks WHERE category=?',(category,)).fetchone() is not None if isinstance(category,str) else True
            daily,last=_notification_usage(connection,now=now,timezone_name=timezone_name,include_pending=True,channel='personal_wechat',exclude_outbox_id=row['id'])
            reason=notification_gate(now,NotificationContext(autonomy_enabled=True,
                category_allowed=category in allowed_categories,category_stopped=blocked,quiet_start=quiet_start,
                quiet_end=quiet_end,timezone=timezone_name,daily_sent=daily,max_daily=max_messages_daily,
                minutes_since_last=last,minimum_interval_minutes=minimum_interval_minutes,
                budget_available_micro=budget_available_micro,estimated_cost_micro=0,
                expires_at=datetime.fromisoformat(row['expires_at']) if row['expires_at'] else None))
            if row['target_ref'] != 'owner':
                reason='channel_target_rejected'
            if (reason == 'allowed'
                    and (not isinstance(payload.get('text'),str) or not payload['text'].strip())):
                reason='message_text_missing'
            if intention and intention['status']!='waiting': reason='intention_no_longer_eligible'
            followup_id = payload.get("followup_id")
            if category == CONVERSATION_FOLLOWUP_CATEGORY:
                followup = connection.execute(
                    "SELECT id,status,conversation_id,source_message_id FROM conversation_followups "
                    "WHERE id=? AND outbox_id=?",
                    (followup_id, row["id"]),
                ).fetchone() if isinstance(followup_id, str) else None
                source = connection.execute(
                    "SELECT m.created_at,m.deleted_at,m.delivery_status,m.channel "
                    "FROM messages m WHERE m.id=?",
                    (followup["source_message_id"],),
                ).fetchone() if followup is not None else None
                if (
                    followup is None
                    or followup["status"] != "queued"
                    or source is None
                    or source["deleted_at"] is not None
                    or source["delivery_status"] != "sent"
                    or source["channel"] != "personal_wechat"
                    or connection.execute(
                        "SELECT 1 FROM messages WHERE conversation_id=? AND role='user' "
                        "AND deleted_at IS NULL AND created_at>? LIMIT 1",
                        (followup["conversation_id"], source["created_at"]),
                    ).fetchone() is not None
                ):
                    reason = "conversation_followup_source_changed"
            if category == 'world_followup':
                draft=connection.execute(
                    "SELECT status FROM proactive_message_drafts WHERE outbox_id=?",(row['id'],)
                ).fetchone()
                if draft is None or draft['status']!='generated' or row['intention_origin']!='motivation.care':
                    if reason in {'allowed','message_text_missing'}:
                        reason='proactive_message_not_generated'
                else:
                    try:
                        scope=json.loads(row['scope_json'])
                        event_id=scope.get('world_event_id')
                        event_revision=scope.get('world_revision')
                        event=connection.execute(
                            "SELECT status,time_precision,revision,evidence_json FROM world_events WHERE id=?",
                            (event_id,),
                        ).fetchone() if isinstance(event_id,str) else None
                        if (event is None or type(event_revision) is not int
                                or event['revision']!=event_revision
                                or event['status'] not in {'planned','ongoing'}
                                or event['time_precision']!='date'):
                            reason='care_source_changed'
                        else:
                            evidence=json.loads(event['evidence_json'])
                            for evidence_item in evidence:
                                source_id=(evidence_item.get('source_event_id')
                                           if isinstance(evidence_item,dict) else None)
                                if isinstance(source_id,str):
                                    source=connection.execute(
                                        "SELECT error_code FROM events WHERE id=?",(source_id,)
                                    ).fetchone()
                                    if source is None or source['error_code']=='deleted':
                                        reason='care_source_deleted'
                                        break
                    except (TypeError,ValueError,sqlite3.Error):
                        reason='care_source_invalid'
            elif row['reason_code'] == 'explicit_profile_topic':
                try:
                    draft=connection.execute(
                        "SELECT status FROM proactive_message_drafts WHERE outbox_id=?", (row['id'],)
                    ).fetchone()
                    if draft is None or draft['status'] != 'generated':
                        if reason in {'allowed','message_text_missing'}:
                            reason = 'proactive_message_not_generated'
                    source = json.loads(row['decision_json'])
                    memory_id = source.get('source_memory_id')
                    memory_revision = source.get('source_memory_revision')
                    memory = connection.execute(
                        "SELECT id,type,predicate,object_json,explicit,sensitivity,status,revision,"
                        "valid_from,expires_at,valid_to FROM memories WHERE id=? AND revision=?",
                        (memory_id, memory_revision),
                    ).fetchone() if isinstance(memory_id, str) and type(memory_revision) is int else None
                    if memory is None or explicit_profile_topic(memory, now=now) is None:
                        reason = 'proactive_topic_source_changed'
                except (TypeError,ValueError,sqlite3.Error):
                    reason = 'proactive_topic_source_invalid'
            adjustment=feedback_score_adjustment(connection,category=category,time_segment=_time_segment(now,timezone_name)) if isinstance(category,str) else 0
            if reason=='allowed' and max(0.0,min(1.0,0.5+adjustment))<notify_threshold: reason='score_below_threshold'
            if reason == 'proactive_message_not_generated':
                continue
            if reason!='allowed':
                connection.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",(now_text,row['id']))
                connection.execute("UPDATE actions SET status='denied',reason_code=? WHERE id=?",(reason,row['action_id']))
                connection.execute(
                    "UPDATE proactive_message_drafts SET status='cancelled',error_code=?,updated_at=? "
                    "WHERE outbox_id=? AND status IN ('queued','generating','generated')",
                    (reason,now_text,row['id']),
                )
                if category == CONVERSATION_FOLLOWUP_CATEGORY and isinstance(followup_id, str):
                    connection.execute(
                        "UPDATE conversation_followups SET status='cancelled',cancel_reason=?,updated_at=? "
                        "WHERE id=? AND status='queued'",
                        (reason, now_text, followup_id),
                    )
                continue
            if category == CONVERSATION_FOLLOWUP_CATEGORY and not mark_followup_sending(
                connection, followup_id=str(followup_id), now=now
            ):
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                    (now_text, row['id']),
                )
                connection.execute(
                    "UPDATE actions SET status='cancelled' WHERE id=? AND status IN ('pending','prepared')",
                    (row['action_id'],),
                )
                continue
            message_id=str(uuid5(OUTBOX_MESSAGE_NAMESPACE,row['id']))
            connection.execute("INSERT OR IGNORE INTO messages(id,event_id,conversation_id,role,channel,content,created_at,delivery_status) VALUES (?,NULL,'owner','assistant','personal_wechat',?,?,'sending')",(message_id,payload['text'],now_text))
            connection.execute("UPDATE outbox SET status='sending',message_id=?,attempts=attempts+1,updated_at=? WHERE id=? AND status='pending'",(message_id,now_text,row['id']))
            connection.execute("UPDATE actions SET status='sending' WHERE id=?",(row['action_id'],))
            claimed.append((row['id'],row['action_id'],message_id,payload['text'],category,followup_id))
        connection.commit()
    except Exception:
        connection.rollback(); raise
    sent=0
    for outbox_id,action_id,message_id,message_text,category,followup_id in claimed:
        if category == CONVERSATION_FOLLOWUP_CATEGORY and not followup_is_current_before_send(
            connection,
            followup_id=str(followup_id),
            now=now,
            expected_profile_revision=expected_profile_revision,
        ):
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.execute(
                    "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='sending'",
                    (utc_text(now), outbox_id),
                )
                connection.execute(
                    "UPDATE messages SET delivery_status='cancelled' WHERE id=? AND delivery_status='sending'",
                    (message_id,),
                )
                connection.execute(
                    "UPDATE actions SET status='cancelled' WHERE id=? AND status='sending'",
                    (action_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            continue
        try:
            result=await adapter.send_proactive(OutboundMessage(message_id=UUID(message_id),channel='personal_wechat',target_ref='owner',text=message_text),outbox_id)
            status=result.status
            provider_message_id=result.provider_message_id
            delivery_error_code=_safe_delivery_error_code(result.error_code)
        except Exception:
            status='unknown'
            provider_message_id=None
            delivery_error_code='channel_exception'
        if status == 'failed' and delivery_error_code in {
            'weixin_proactive_context_unavailable', 'weixin_proactive_context_stale'
        }:
            if category == CONVERSATION_FOLLOWUP_CATEGORY:
                connection.execute('BEGIN IMMEDIATE')
                try:
                    connection.execute(
                        "UPDATE outbox SET status='failed',updated_at=? WHERE id=? AND status='sending'",
                        (utc_text(now), outbox_id),
                    )
                    connection.execute(
                        "UPDATE messages SET delivery_status='failed' WHERE id=? AND delivery_status='sending'",
                        (message_id,),
                    )
                    connection.execute(
                        "UPDATE actions SET status='failed',decision_json=json_set(decision_json,"
                        "'$.message_sent',false,'$.outcome','external_result_failed','$.delivery_error_code',?) "
                        "WHERE id=? AND status='sending'",
                        (delivery_error_code, action_id),
                    )
                    mark_followup_result(
                        connection, outbox_id=outbox_id, status='failed', now=now
                    )
                    connection.execute(
                        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (str(uuid4()), 'scheduler', 'outbox.wechat_delivered', 'outbox', outbox_id,
                         message_id, delivery_error_code, utc_text(now)),
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                continue
            connection.execute('BEGIN IMMEDIATE')
            try:
                connection.execute(
                    "UPDATE messages SET delivery_status='available' "
                    "WHERE id=? AND delivery_status='sending'",
                    (message_id,),
                )
                connection.execute(
                    "UPDATE outbox SET status='pending',attempts=max(0,attempts-1),"
                    "updated_at=? WHERE id=? AND status='sending'",
                    (utc_text(now), outbox_id),
                )
                connection.execute(
                    "UPDATE actions SET status='pending',decision_json=json_remove(json_set(decision_json,"
                    "'$.message_sent',false,'$.outcome','waiting_for_fresh_wechat_context'),"
                    "'$.delivery_error_code') WHERE id=? AND status='sending'",
                    (action_id,),
                )
                if category == CONVERSATION_FOLLOWUP_CATEGORY:
                    requeue_followup(connection, outbox_id=outbox_id, now=now)
                connection.execute(
                    "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (str(uuid4()),'scheduler','outbox.wechat_deferred','outbox',outbox_id,
                     message_id,delivery_error_code,utc_text(now)),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            continue
        connection.execute('BEGIN IMMEDIATE')
        try:
            connection.execute("UPDATE outbox SET status=?,provider_message_id=?,lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=? AND status='sending'",(status,provider_message_id,utc_text(now),outbox_id))
            connection.execute("UPDATE messages SET delivery_status=? WHERE id=?",(status,message_id))
            connection.execute("UPDATE actions SET status=?,decision_json=json_set(decision_json,'$.message_sent',?,'$.outcome',?,'$.delivery_error_code',?) WHERE id=?",(status,status=='sent','delivered_to_personal_wechat' if status=='sent' else 'external_result_'+status,delivery_error_code,action_id))
            if status == 'sent':
                record_source_tone_update(
                    connection,
                    source_key=f"outbox:{outbox_id}",
                    update=ToneUpdate(tone="warm"),
                    now=now,
                )
            if category == CONVERSATION_FOLLOWUP_CATEGORY:
                mark_followup_result(
                    connection,
                    outbox_id=outbox_id,
                    status=status if status in {"sent", "failed", "unknown", "cancelled"} else "unknown",
                    now=now,
                )
            connection.execute("INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",(str(uuid4()),'scheduler','outbox.wechat_delivered','outbox',outbox_id,message_id,status,utc_text(now)))
            connection.commit()
        except Exception:
            connection.rollback(); raise
        sent += status=='sent'
    return sent


def recover_wechat_outbox(connection: sqlite3.Connection, *, now: datetime) -> int:
    """After a crash, external sending outcomes are unknown and are never replayed."""
    rows=list(connection.execute("SELECT id,action_id,message_id FROM outbox WHERE channel='personal_wechat' AND status='sending'"))
    if not rows: return 0
    timestamp=utc_text(now)
    connection.execute('BEGIN IMMEDIATE')
    try:
        for row in rows:
            connection.execute("UPDATE outbox SET status='unknown',updated_at=? WHERE id=? AND status='sending'",(timestamp,row['id']))
            if row['message_id']:
                connection.execute("UPDATE messages SET delivery_status='unknown' WHERE id=? AND delivery_status='sending'",(row['message_id'],))
            connection.execute("UPDATE actions SET status='unknown',decision_json=json_set(decision_json,'$.outcome','external_result_unknown') WHERE id=?",(row['action_id'],))
            mark_followup_result(connection, outbox_id=row["id"], status="unknown", now=now)
            connection.execute("INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (str(uuid4()),'recovery','outbox.wechat_interrupted','outbox',row['id'],row['id'],'unknown',timestamp))
        connection.commit()
        return len(rows)
    except Exception:
        connection.rollback(); raise
