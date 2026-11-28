from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.life_review_schemas import LifeReviewRequest
from app.memory.store import utc_text
from app.world import _event_from_row, _is_overdue


_ACTIVE_INTENTIONS = {"proposed", "ready", "running", "waiting", "blocked", "paused"}
_INTENTION_STATUS = {
    "proposed": "待确认",
    "ready": "待执行",
    "running": "执行中",
    "waiting": "等待处理",
    "blocked": "受阻",
    "paused": "已暂停",
    "succeeded": "已完成",
    "failed": "失败",
    "cancelled": "已取消",
    "expired": "已过期",
}
_EVENT_STATUS = {
    "planned": "计划中",
    "ongoing": "进行中",
    "completed": "已完成",
    "cancelled": "已取消",
    "unknown": "日期未知",
}


def _local_date(value: str | None, timezone: ZoneInfo) -> date | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone).date()


def _local_timestamp(value: str | None, timezone: ZoneInfo) -> str:
    if not value:
        return "未设置"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return value
    return parsed.astimezone(timezone).isoformat(timespec="minutes")


def _event_bounds(event: dict[str, Any]) -> tuple[str, str] | None:
    start = event["start_at"]
    if not start or event["time_precision"] == "unknown":
        return None
    if event["time_precision"] == "month":
        start = f"{start}-01"
        raw_end = event["end_at"] or event["start_at"]
        year, month = (int(part) for part in raw_end.split("-"))
        if month == 12:
            end = f"{year + 1:04d}-01-01"
        else:
            end = f"{year:04d}-{month + 1:02d}-01"
        return start, end
    final_day = date.fromisoformat(event["end_at"] or event["start_at"])
    return start, (final_day + timedelta(days=1)).isoformat()


def _event_overlaps(event: dict[str, Any], start: date, end: date) -> bool:
    bounds = _event_bounds(event)
    if bounds is None:
        return False
    event_start, event_end = bounds
    first_day = start.isoformat()
    after_last_day = (end + timedelta(days=1)).isoformat()
    return event_start < after_last_day and event_end > first_day


def _event_display_date(event: dict[str, Any]) -> str:
    if event["time_precision"] == "unknown" or not event["start_at"]:
        return "日期未知"
    label = event["start_at"]
    if event["end_at"] and event["end_at"] != event["start_at"]:
        label += f" 至 {event['end_at']}"
    return label + ("（仅精确到月份）" if event["time_precision"] == "month" else "")


def build_life_review(
    connection: sqlite3.Connection,
    *,
    request: LifeReviewRequest,
    now: datetime,
) -> dict[str, Any]:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("review clock must be timezone-aware")
    start = date.fromisoformat(request.start_date)
    end = date.fromisoformat(request.end_date)
    timezone = ZoneInfo(request.timezone)
    local_today = now.astimezone(timezone).date()
    if end > local_today:
        raise ValueError("回顾范围不能包含未来日期")
    start_timestamp = utc_text(datetime.combine(start, time.min, timezone))
    end_timestamp = utc_text(datetime.combine(end + timedelta(days=1), time.min, timezone))

    facts: list[dict[str, Any]] = []
    suggestions: list[dict[str, Any]] = []
    overdue_events: list[str] = []
    overdue_intentions: list[str] = []
    same_day_events: dict[str, list[str]] = {}
    schedule_status_sources: dict[str, list[str]] = {}
    intention_status_sources: dict[str, list[str]] = {}
    verified_activity_ids: list[str] = []

    if "world_events" in request.sources:
        rows = connection.execute(
            "SELECT * FROM world_events WHERE superseded_by IS NULL AND start_at IS NOT NULL "
            "AND substr(start_at,1,7)<=? "
            "AND substr(COALESCE(end_at,start_at),1,7)>=? ORDER BY start_at,id LIMIT 301",
            (end.isoformat()[:7], start.isoformat()[:7]),
        ).fetchall()
        if len(rows) > 300:
            raise ValueError("回顾范围内生活安排过多，请缩短日期范围")
        for row in rows:
            event = _event_from_row(row)
            if not _event_overlaps(event, start, end):
                continue
            display_date = _event_display_date(event)
            evidence = event["evidence"]
            evidence_records = evidence if isinstance(evidence, list) else []
            source_chat = next((
                item.get("source_event_id")
                for item in evidence_records
                if isinstance(item, dict) and item.get("source_event_id")
            ), None)
            detail = (
                f"生活安排「{event['title']}」日期为 {display_date}，当前状态为"
                f"{_EVENT_STATUS.get(event['status'], event['status'])}（事件时区 {event['timezone']}）。"
            )
            if source_chat:
                detail += f"由来源对话 {source_chat} 登记。"
            facts.append(
                {
                    "fact_id": f"world-event:{event['id']}",
                    "category": "schedule",
                    "summary": detail,
                    "occurred_at": event["start_at"],
                    "source_type": "world_event",
                    "source_id": event["id"],
                    "evidence_ids": [source_chat] if source_chat else [],
                }
            )
            schedule_status_sources.setdefault(event["status"], []).append(event["id"])
            if event["time_precision"] == "date" and event["status"] in {"planned", "ongoing"}:
                event_start = date.fromisoformat(event["start_at"])
                event_end = date.fromisoformat(event["end_at"] or event["start_at"])
                cursor = max(event_start, start)
                last_day = min(event_end, end)
                while cursor <= last_day:
                    same_day_events.setdefault(cursor.isoformat(), []).append(event["id"])
                    cursor += timedelta(days=1)
            if event["status"] in {"planned", "ongoing"} and _is_overdue(event, now):
                overdue_events.append(event["id"])

    if "intentions" in request.sources:
        rows = connection.execute(
            "SELECT id,title,goal,origin,status,due_at,created_at,updated_at,priority "
            "FROM intentions WHERE (created_at>=? AND created_at<?) "
            "OR (updated_at>=? AND updated_at<?) OR (due_at>=? AND due_at<?) "
            "ORDER BY updated_at DESC,id LIMIT 301",
            (
                start_timestamp,
                end_timestamp,
                start_timestamp,
                end_timestamp,
                start_timestamp,
                end_timestamp,
            ),
        ).fetchall()
        if len(rows) > 300:
            raise ValueError("回顾范围内待办过多，请缩短日期范围")
        for row in rows:
            created_date = _local_date(row["created_at"], timezone)
            updated_date = _local_date(row["updated_at"], timezone)
            due_date = _local_date(row["due_at"], timezone)
            if not any(
                value is not None and start <= value <= end
                for value in (created_date, updated_date, due_date)
            ):
                continue
            status = _INTENTION_STATUS.get(row["status"], row["status"])
            due_text = (
                f"，截止时间为 {_local_timestamp(row['due_at'], timezone)}"
                if row["due_at"] else "，未设置截止时间"
            )
            owner = "用户记录" if row["origin"] == "user" else "自主跟进"
            detail = (
                f"{owner}「{row['title']}」：{row['goal']}；生成回顾时当前状态为 {status}"
                f"{due_text}；优先级 {row['priority']}/5。"
            )
            relevant_date = due_date or updated_date or created_date
            facts.append(
                {
                    "fact_id": f"intention:{row['id']}",
                    "category": "intention",
                    "summary": detail,
                    "occurred_at": relevant_date.isoformat() if relevant_date else None,
                    "source_type": "intention",
                    "source_id": row["id"],
                    "evidence_ids": [],
                }
            )
            intention_status_sources.setdefault(row["status"], []).append(row["id"])
            if (
                row["status"] in _ACTIVE_INTENTIONS
                and due_date is not None
                and start <= due_date <= end
                and due_date <= local_today
            ):
                overdue_intentions.append(row["id"])

    if "verified_activities" in request.sources:
        rows = connection.execute(
            "SELECT id,tool_name,tool_version,evidence_json,finished_at FROM tool_runs "
            "WHERE status='succeeded' AND result_ref IS NOT NULL AND trim(result_ref)!='' "
            "AND finished_at IS NOT NULL AND trim(finished_at)!='' "
            "AND tool_name!='' AND tool_version!='' AND finished_at>=? AND finished_at<? "
            "ORDER BY finished_at DESC,id DESC LIMIT 301",
            (start_timestamp, end_timestamp),
        ).fetchall()
        if len(rows) > 300:
            raise ValueError("回顾范围内后台活动过多，请减少数据来源")
        for row in rows:
            finished_date = _local_date(row["finished_at"], timezone)
            if finished_date is None or not start <= finished_date <= end:
                continue
            try:
                evidence = json.loads(row["evidence_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(evidence, dict):
                evidence_ids = evidence.get("evidence_ids", [])
            elif isinstance(evidence, list):
                evidence_ids = evidence
            else:
                continue
            if not isinstance(evidence_ids, list):
                continue
            safe_ids = [
                item for item in evidence_ids
                if isinstance(item, str) and 0 < len(item) <= 120
            ][:32]
            if not safe_ids:
                continue
            facts.append(
                {
                    "fact_id": f"tool-run:{row['id']}",
                    "category": "verified_activity",
                    "summary": (
                        f"已核实的后台活动：{row['tool_name']}（版本 {row['tool_version']}），"
                        f"完成于 {row['finished_at']}；证据编号：{'、'.join(safe_ids)}。"
                    ),
                    "occurred_at": row["finished_at"],
                    "source_type": "tool_run",
                    "source_id": row["id"],
                    "evidence_ids": safe_ids,
                }
            )
            verified_activity_ids.append(row["id"])

    if len(facts) > 300:
        raise ValueError("回顾范围内记录过多，请缩短日期范围或减少数据来源")

    same_day_conflicts = {
        event_date: event_ids
        for event_date, event_ids in sorted(same_day_events.items())
        if len(event_ids) > 1
    }
    if same_day_conflicts:
        conflicting_ids = [item for event_ids in same_day_conflicts.values() for item in event_ids]
        suggestions.append(
            {
                "suggestion_id": "same-day-schedule-check",
                "kind": "schedule_check",
                "text": (
                    f"所选范围内有 {len(same_day_conflicts)} 天各登记了多项安排。记录只包含日期，"
                    "没有具体时刻，因此无法判断是否冲突；可以核对是否需要补充时间或调整顺序。"
                ),
                "source_ids": conflicting_ids,
            }
        )

    overview_metrics: list[dict[str, Any]] = []
    for category, status_labels, status_sources in (
        ("schedule", _EVENT_STATUS, schedule_status_sources),
        ("intention", _INTENTION_STATUS, intention_status_sources),
    ):
        for status_code, label in status_labels.items():
            source_ids = status_sources.get(status_code, [])
            if source_ids:
                overview_metrics.append(
                    {
                        "category": category,
                        "status_code": status_code,
                        "label": label,
                        "count": len(source_ids),
                        "source_ids": source_ids,
                    }
                )
    if verified_activity_ids:
        overview_metrics.append(
            {
                "category": "verified_activity",
                "status_code": None,
                "label": "已核实后台活动",
                "count": len(verified_activity_ids),
                "source_ids": verified_activity_ids,
            }
        )
    if overdue_events:
        suggestions.append(
            {
                "suggestion_id": "overdue-world-events",
                "kind": "schedule_check",
                "text": (
                    f"有 {len(overdue_events)} 项安排的日期已过，但当前仍标记为计划中或进行中；"
                    "可以核实是否完成、取消或需要改期。"
                ),
                "source_ids": overdue_events,
            }
        )
    if overdue_intentions:
        suggestions.append(
            {
                "suggestion_id": "due-intentions-follow-up",
                "kind": "intention_follow_up",
                "text": (
                    f"有 {len(overdue_intentions)} 项待办/目标当前仍未结束，且截止日期落在本次范围内；"
                    "可以逐项决定继续、改期或取消。"
                ),
                "source_ids": overdue_intentions,
            }
        )

    facts.sort(key=lambda item: (item["occurred_at"] or "", item["category"], item["source_id"]))
    return {
        "start_date": request.start_date,
        "end_date": request.end_date,
        "timezone": request.timezone,
        "generated_at": utc_text(now),
        "method": "deterministic_rules",
        "overview": {"sources": request.sources, "metrics": overview_metrics},
        "facts": facts,
        "suggestions": suggestions,
        "limitations": [
            "仅汇总你在本次明确勾选的日程、待办和带成功结果/证据编号的后台活动；不会读取完整聊天正文，也不会调用语言模型。",
            "事件按其保存的本地日期归入范围；状态概览和待办事实显示生成时的当前状态，没有完整的历史状态快照，不能证明安排实际完成。",
            "建议只依据列出的记录生成，用于核对和安排；不代表对你的情绪、心理或健康状况作出判断。",
            "报告仅在本次页面响应中生成，不另存副本；更正或删除来源后重新生成即可看到更新。",
        ],
    }
