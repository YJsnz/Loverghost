from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4, uuid5, UUID
from zoneinfo import ZoneInfo

from app.life_planning.schemas import PlanningCandidate
from app.life_planning.reminders import create_calendar_reminder
from app.memory.store import utc_text


PROPOSAL_NAMESPACE = UUID("b65e7f2e-5bdb-42c7-96e0-5708ef81f27a")
ITEM_NAMESPACE = UUID("2653c243-a65e-4beb-b98d-71a2fe1de6e8")
_CONFIRM = frozenset({"确认", "确认事项", "确认安排", "好的确认", "就这样", "就按这个", "没问题就这样"})
_CANCEL = frozenset({"取消", "取消事项", "取消安排", "算了", "不安排了", "不用记了"})


@dataclass(frozen=True)
class PlanningResolution:
    reply: str
    status: str


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _command(text: str) -> str | None:
    normalized = re.sub(r"[\s，。！？!?、,:：]+", "", text)
    if normalized in _CONFIRM:
        return "confirm"
    if normalized in _CANCEL:
        return "cancel"
    return None


def get_pending_proposal(
    connection: sqlite3.Connection, *, conversation_id: str, now: datetime
) -> dict[str, Any] | None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("planning timestamp must be timezone-aware")
    row = connection.execute(
        "SELECT id,candidate_json,expires_at FROM life_planning_proposals "
        "WHERE conversation_id=? AND status='pending' ORDER BY created_at DESC LIMIT 1",
        (conversation_id,),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] <= utc_text(now):
        return None
    return {
        "proposal_id": row["id"],
        "candidate": json.loads(row["candidate_json"]),
        "expires_at": row["expires_at"],
    }


def retrieve_confirmed_items(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    now: datetime,
    timezone_name: str,
    include_locations: bool = False,
    limit: int = 20,
) -> dict[str, Any]:
    """Return bounded, owner-conversation schedule facts for planning questions."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("planning timestamp must be timezone-aware")
    if not 1 <= limit <= 50:
        raise ValueError("schedule context limit is invalid")
    zone = ZoneInfo(timezone_name)
    local_now = now.astimezone(zone)
    range_start = datetime.combine(local_now.date(), datetime.min.time(), tzinfo=zone)
    range_end = range_start + timedelta(days=15)
    start_text = utc_text(range_start)
    end_text = utc_text(range_end)
    rows = connection.execute(
        "SELECT id,title,entry_type,starts_at,due_at,timezone_name,location,duration_minutes,"
        "reminder_before_minutes,status FROM planned_life_items "
        "WHERE conversation_id=? AND status='confirmed' AND ("
        "(starts_at IS NOT NULL AND starts_at>=? AND starts_at<?) OR "
        "(due_at IS NOT NULL AND due_at>=? AND due_at<?) OR "
        "(entry_type='task' AND starts_at IS NULL AND due_at IS NULL)) "
        "ORDER BY coalesce(starts_at,due_at,'9999') LIMIT ?",
        (conversation_id, start_text, end_text, start_text, end_text, limit),
    )
    items: list[dict[str, Any]] = []
    for row in rows:
        item = {
            "title": row["title"],
            "entry_type": row["entry_type"],
            "when_local": (
                datetime.fromisoformat(row["starts_at"] or row["due_at"])
                .astimezone(ZoneInfo(row["timezone_name"]))
                .isoformat(timespec="minutes")
                if row["starts_at"] or row["due_at"]
                else None
            ),
            "timezone_name": row["timezone_name"],
            "duration_minutes": row["duration_minutes"],
            "reminder_before_minutes": row["reminder_before_minutes"],
        }
        if include_locations:
            item["location"] = row["location"]
        items.append(item)
    return {
        "timezone_name": timezone_name,
        "range_start_local": range_start.isoformat(timespec="minutes"),
        "range_end_local": range_end.isoformat(timespec="minutes"),
        "items": items,
    }


def _timestamp_utc(value: str | None, timezone_name: str, now: datetime) -> str | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.astimezone(timezone.utc) <= now.astimezone(timezone.utc):
        raise ValueError("schedule time must be in the future")
    # Round-trip through the named zone to reject timestamps whose offset changed.
    local = parsed.astimezone(ZoneInfo(timezone_name))
    if parsed.utcoffset() != local.utcoffset():
        raise ValueError("schedule offset does not match the selected timezone")
    return utc_text(parsed)


def save_candidate(
    connection: sqlite3.Connection,
    *,
    candidate: PlanningCandidate,
    conversation_id: str,
    source_event_id: str,
    now: datetime,
) -> tuple[str, bool]:
    """Persist a model proposal as pending only; caller owns the transaction."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("planning timestamp must be timezone-aware")
    starts_at = _timestamp_utc(candidate.starts_at, candidate.timezone_name, now)
    due_at = _timestamp_utc(candidate.due_at, candidate.timezone_name, now)
    proposal_id = str(uuid5(PROPOSAL_NAMESPACE, source_event_id))
    prior_for_source = connection.execute(
        "SELECT id,status,candidate_json FROM life_planning_proposals WHERE source_event_id=?",
        (source_event_id,),
    ).fetchone()
    if prior_for_source is not None:
        return prior_for_source["id"], prior_for_source["status"] == "pending"

    pending = connection.execute(
        "SELECT id,evidence_event_ids_json FROM life_planning_proposals "
        "WHERE conversation_id=? AND status='pending'",
        (conversation_id,),
    ).fetchone()
    evidence_ids = [source_event_id]
    if pending is not None:
        evidence_ids = list(dict.fromkeys(
            [*json.loads(pending["evidence_event_ids_json"]), source_event_id]
        ))
        connection.execute(
            "UPDATE life_planning_proposals SET status='replaced',updated_at=? "
            "WHERE id=? AND status='pending'",
            (utc_text(now), pending["id"]),
        )
    connection.execute(
        "INSERT INTO life_planning_proposals(id,conversation_id,source_event_id,"
        "evidence_event_ids_json,candidate_json,status,expires_at,created_at,updated_at) "
        "VALUES (?,?,?,?,?,'pending',?,?,?)",
        (
            proposal_id,
            conversation_id,
            source_event_id,
            _canonical(evidence_ids),
            _canonical(candidate.model_dump(mode="json")),
            utc_text(now + timedelta(hours=24)),
            utc_text(now),
            utc_text(now),
        ),
    )
    connection.execute(
        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (str(uuid4()), "system", "life_planning.proposed", "life_planning_proposal", proposal_id,
         source_event_id, "success", utc_text(now)),
    )
    return proposal_id, True


def render_proposal(candidate: PlanningCandidate) -> str:
    lines = [f"我先把「{candidate.title}」整理成待确认事项："]
    if candidate.starts_at:
        local = datetime.fromisoformat(candidate.starts_at).astimezone(ZoneInfo(candidate.timezone_name))
        lines.append(f"时间：{local:%Y年%m月%d日 %H:%M}（{candidate.timezone_name}）")
    elif candidate.due_at:
        local = datetime.fromisoformat(candidate.due_at).astimezone(ZoneInfo(candidate.timezone_name))
        lines.append(f"截止：{local:%Y年%m月%d日 %H:%M}（{candidate.timezone_name}）")
    elif candidate.time_unspecified:
        lines.append("时间：暂不设置")
    if candidate.location:
        lines.append(f"地点：{candidate.location}")
    if candidate.duration_minutes:
        lines.append(f"预计时长：{candidate.duration_minutes} 分钟")
    if candidate.reminder_before_minutes is not None:
        if candidate.starts_at or candidate.due_at:
            lines.append(
                f"提醒：确认后提前 {candidate.reminder_before_minutes} 分钟准备微信提醒；"
                "实际发送仍受自主消息权限、静默时段和频率限制。"
            )
        else:
            lines.append(
                f"提醒：你希望提前 {candidate.reminder_before_minutes} 分钟收到提醒；"
                "确定日期和时间后才能创建微信提醒。"
            )
    if candidate.clarification_question:
        lines.append(candidate.clarification_question)
        lines.append("你补充后我再整理；目前还没有写入正式日程。")
    elif candidate.ready_to_confirm:
        lines.append("这还没有写入正式日程，回复“确认”后我再记下；需要修改的话直接告诉我。")
    else:
        lines.append("我还缺少时间信息，补充后我再整理，目前没有写入正式日程。")
    return "\n".join(lines)


def resolve_pending_command(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    message_text: str,
    user_event_id: str,
    now: datetime,
) -> PlanningResolution | None:
    """Apply exact user confirmation/cancellation commands, idempotently."""
    command = _command(message_text)
    if command is None:
        return None
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("planning timestamp must be timezone-aware")
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = connection.execute(
            "SELECT resolution_reply,status FROM life_planning_proposals "
            "WHERE resolved_by_event_id=?",
            (user_event_id,),
        ).fetchone()
        if replay is not None:
            connection.commit()
            return PlanningResolution(replay["resolution_reply"], replay["status"])
        proposal = connection.execute(
            "SELECT * FROM life_planning_proposals WHERE conversation_id=? AND status='pending' "
            "ORDER BY created_at DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
        if proposal is None:
            connection.commit()
            return None
        timestamp = utc_text(now)
        if proposal["expires_at"] <= timestamp:
            reply = "这条待确认事项已经过期了，没有加入日程。你把时间再发我一次，我重新帮你整理。"
            connection.execute(
                "UPDATE life_planning_proposals SET status='expired',resolved_by_event_id=?,"
                "resolution_reply=?,updated_at=? WHERE id=? AND status='pending'",
                (user_event_id, reply, timestamp, proposal["id"]),
            )
            connection.commit()
            return PlanningResolution(reply, "expired")
        if command == "cancel":
            reply = "好，这条我取消了，没有加入日程。"
            status = "cancelled"
            connection.execute(
                "UPDATE life_planning_proposals SET status=?,resolved_by_event_id=?,"
                "resolution_reply=?,updated_at=? WHERE id=? AND status='pending'",
                (status, user_event_id, reply, timestamp, proposal["id"]),
            )
            connection.commit()
            return PlanningResolution(reply, status)

        candidate = PlanningCandidate.model_validate(json.loads(proposal["candidate_json"]))
        if not candidate.ready_to_confirm:
            question = candidate.clarification_question or "你希望安排在什么日期和时间？"
            reply = f"我还不能确认这条事项：{question}"
            connection.commit()
            return PlanningResolution(reply, "needs_clarification")
        try:
            starts_at = _timestamp_utc(candidate.starts_at, candidate.timezone_name, now)
            due_at = _timestamp_utc(candidate.due_at, candidate.timezone_name, now)
        except ValueError:
            reply = "这个时间已经过去，或时区信息对不上，我没有加入日程。请告诉我新的日期和时间。"
            connection.commit()
            return PlanningResolution(reply, "invalid_time")
        evidence_ids = json.loads(proposal["evidence_event_ids_json"])
        reply = f"记下啦：「{candidate.title}」已经加入你的日程。"
        item_id = str(uuid5(ITEM_NAMESPACE, proposal["id"]))
        connection.execute(
            "INSERT OR IGNORE INTO planned_life_items(id,proposal_id,conversation_id,title,entry_type,"
            "starts_at,due_at,timezone_name,location,duration_minutes,reminder_before_minutes,"
            "evidence_event_ids_json,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'confirmed',?,?)",
            (
                item_id, proposal["id"], conversation_id, candidate.title, candidate.entry_type,
                starts_at, due_at, candidate.timezone_name, candidate.location,
                candidate.duration_minutes, candidate.reminder_before_minutes,
                _canonical(evidence_ids), timestamp, timestamp,
            ),
        )
        if candidate.reminder_before_minutes is not None:
            reminder_event_time = starts_at or due_at
            if reminder_event_time is not None:
                create_calendar_reminder(
                    connection,
                    planned_item_id=item_id,
                    item_revision=1,
                    event_at=reminder_event_time,
                    reminder_before_minutes=candidate.reminder_before_minutes,
                    now=now,
                )
                reply += (
                    f"我也设好了提前 {candidate.reminder_before_minutes} 分钟的微信提醒；"
                    "发送会遵守你设置的权限和免打扰时段。"
                )
        connection.execute(
            "UPDATE life_planning_proposals SET status='confirmed',resolved_by_event_id=?,"
            "resolution_reply=?,updated_at=? WHERE id=? AND status='pending'",
            (user_event_id, reply, timestamp, proposal["id"]),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "user", "life_planning.confirmed", "planned_life_item", item_id,
             user_event_id, "success", timestamp),
        )
        connection.commit()
        return PlanningResolution(reply, "confirmed")
    except Exception:
        connection.rollback()
        raise
