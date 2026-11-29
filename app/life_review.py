from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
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


def _schema_coverage_start(connection: sqlite3.Connection, version: int) -> datetime | None:
    row = connection.execute(
        "SELECT applied_at FROM schema_migrations WHERE version=?", (version,)
    ).fetchone()
    if row is None:
        return None
    try:
        parsed = datetime.fromisoformat(row["applied_at"])
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(datetime_timezone.utc)


def _daily_record_period(
    connection: sqlite3.Connection,
    *,
    start: date,
    end: date,
    timezone: ZoneInfo,
    history_coverage_start: datetime | None,
) -> dict[str, Any]:
    start_at = datetime.combine(start, time.min, timezone)
    if (
        history_coverage_start is None
        or start_at.astimezone(datetime_timezone.utc) < history_coverage_start
    ):
        return {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "history_available": False,
            "record_count": None,
            "record_day_count": None,
            "source_ids": [],
        }
    rows = connection.execute(
        "SELECT id,entry_date FROM life_records "
        "WHERE entry_date>=? AND entry_date<=? ORDER BY entry_date,id LIMIT 301",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    if len(rows) > 300:
        raise ValueError("对比范围内日常记录过多，请缩短日期范围")
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "history_available": True,
        "record_count": len(rows),
        "record_day_count": len({row["entry_date"] for row in rows}),
        "source_ids": sorted(row["id"] for row in rows),
    }


def _intention_period_activity(
    connection: sqlite3.Connection,
    *,
    start: date,
    end: date,
    timezone: ZoneInfo,
    history_coverage_start: datetime | None,
) -> dict[str, Any]:
    start_at = datetime.combine(start, time.min, timezone)
    end_at = datetime.combine(end + timedelta(days=1), time.min, timezone)
    if (
        history_coverage_start is None
        or start_at.astimezone(datetime_timezone.utc) < history_coverage_start
    ):
        return {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "history_available": False,
            "created_count": None,
            "created_source_ids": [],
            "status_changed_count": None,
            "status_changed_source_ids": [],
            "marked_complete_count": None,
            "marked_complete_source_ids": [],
        }

    rows = connection.execute(
        "SELECT history.subject_id,history.record_kind,history.status,"
        "intention.evidence_json "
        "FROM life_status_history AS history "
        "JOIN intentions AS intention ON intention.id=history.subject_id "
        "WHERE history.subject_type='intention' AND history.record_kind IN ('created','changed') "
        "AND history.recorded_at>=? AND history.recorded_at<? "
        "ORDER BY history.recorded_at,history.id LIMIT 301",
        (utc_text(start_at), utc_text(end_at)),
    ).fetchall()
    if len(rows) > 300:
        raise ValueError("对比范围内待办状态记录过多，请缩短日期范围")

    created_ids: set[str] = set()
    changed_ids: set[str] = set()
    marked_complete_ids: set[str] = set()
    for row in rows:
        if row["record_kind"] == "created":
            created_ids.add(row["subject_id"])
            continue
        changed_ids.add(row["subject_id"])
        if row["status"] != "succeeded" or not row["evidence_json"]:
            continue
        try:
            evidence = json.loads(row["evidence_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(evidence, list) and any(
            isinstance(item, dict)
            and item.get("kind") == "explicit_user_completion"
            for item in evidence
        ):
            marked_complete_ids.add(row["subject_id"])
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "history_available": True,
        "created_count": len(created_ids),
        "created_source_ids": sorted(created_ids),
        "status_changed_count": len(changed_ids),
        "status_changed_source_ids": sorted(changed_ids),
        "marked_complete_count": len(marked_complete_ids),
        "marked_complete_source_ids": sorted(marked_complete_ids),
    }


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
    status_timeline: dict[str, dict[str, Any]] = {}
    verified_activity_ids: list[str] = []
    life_record_ids: list[str] = []
    intention_created_ids: set[str] = set()
    intention_open_ids: set[str] = set()
    intention_changed_ids: set[str] = set()
    intention_marked_complete_ids: set[str] = set()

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
            if created_date is not None and start <= created_date <= end:
                intention_created_ids.add(row["id"])
            if row["status"] in _ACTIVE_INTENTIONS:
                intention_open_ids.add(row["id"])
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

    if "status_history" in request.sources:
        rows = connection.execute(
            "SELECT history.id,history.subject_type,history.subject_id,history.previous_status,"
            "history.status,history.revision,history.record_kind,history.recorded_at,"
            "world_event.title AS world_event_title,intention.title AS intention_title,"
            "intention.evidence_json AS intention_evidence_json "
            "FROM life_status_history AS history "
            "LEFT JOIN world_events AS world_event ON history.subject_type='world_event' "
            "AND history.subject_id=world_event.id "
            "LEFT JOIN intentions AS intention ON history.subject_type='intention' "
            "AND history.subject_id=intention.id "
            "WHERE history.recorded_at>=? AND history.recorded_at<? AND "
            "((history.subject_type='world_event' AND world_event.id IS NOT NULL) OR "
            "(history.subject_type='intention' AND intention.id IS NOT NULL)) "
            "ORDER BY history.recorded_at,history.id LIMIT 301",
            (start_timestamp, end_timestamp),
        ).fetchall()
        if len(rows) > 300:
            raise ValueError("回顾范围内状态记录过多，请缩短日期范围")
        for row in rows:
            subject_type = row["subject_type"]
            title = row["world_event_title"] if subject_type == "world_event" else row["intention_title"]
            subject_label = "待办/目标" if subject_type == "intention" else "生活安排"
            status_labels = _EVENT_STATUS if subject_type == "world_event" else _INTENTION_STATUS
            current_label = status_labels.get(row["status"], row["status"])
            recorded_at = _local_timestamp(row["recorded_at"], timezone)
            recorded_date = _local_date(row["recorded_at"], timezone)
            if recorded_date is not None:
                day = status_timeline.setdefault(
                    recorded_date.isoformat(),
                    {
                        "baseline_observations": 0,
                        "created": 0,
                        "changed": 0,
                        "sources": set(),
                    },
                )
                count_key = (
                    "baseline_observations"
                    if row["record_kind"] == "baseline"
                    else row["record_kind"]
                )
                day[count_key] += 1
                day["sources"].add((subject_type, row["subject_id"]))
            if row["record_kind"] == "baseline":
                summary = (
                    f"首次观察到{subject_label}「{title}」的状态为"
                    f"{current_label}（记录时间 {recorded_at}）；更早状态未知。"
                )
            elif row["record_kind"] == "created":
                summary = (
                    f"「{title}」记录于 {recorded_at} 建立，初始状态为 {current_label}。"
                )
            else:
                previous_label = status_labels.get(
                    row["previous_status"], row["previous_status"] or "未知"
                )
                summary = (
                    f"「{title}」的状态记录于 {recorded_at} 从 {previous_label} 变为 "
                    f"{current_label}（修订 {row['revision']}）。"
                )
                if subject_type == "intention":
                    intention_changed_ids.add(row["subject_id"])
                    if row["status"] == "succeeded" and row["intention_evidence_json"]:
                        try:
                            intention_evidence = json.loads(row["intention_evidence_json"])
                        except (TypeError, json.JSONDecodeError):
                            intention_evidence = []
                        if any(
                            isinstance(item, dict)
                            and item.get("kind") == "explicit_user_completion"
                            for item in intention_evidence
                        ):
                            intention_marked_complete_ids.add(row["subject_id"])
            facts.append(
                {
                    "fact_id": f"status-history:{row['id']}",
                    "category": "status_change",
                    "summary": summary,
                    "occurred_at": row["recorded_at"],
                    "source_type": subject_type,
                    "source_id": row["subject_id"],
                    "evidence_ids": [row["id"]],
                }
            )

    if "user_records" in request.sources:
        rows = connection.execute(
            "SELECT id,entry_date,timezone,title,content FROM life_records "
            "WHERE entry_date>=? AND entry_date<=? ORDER BY entry_date,id LIMIT 301",
            (request.start_date, request.end_date),
        ).fetchall()
        if len(rows) > 300:
            raise ValueError("回顾范围内个人日常记录过多，请缩短日期范围")
        for row in rows:
            summary = f"你记录于 {row['entry_date']}（记录时区 {row['timezone']}）"
            if row["title"]:
                summary += f" · {row['title']}"
            summary += f"：{row['content']}"
            facts.append(
                {
                    "fact_id": f"life-record:{row['id']}",
                    "category": "user_record",
                    "summary": summary,
                    "occurred_at": row["entry_date"],
                    "source_type": "life_record",
                    "source_id": row["id"],
                    "evidence_ids": [],
                }
            )
            life_record_ids.append(row["id"])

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
    if life_record_ids:
        overview_metrics.append(
            {
                "category": "user_record",
                "status_code": None,
                "label": "个人日常记录",
                "count": len(life_record_ids),
                "source_ids": life_record_ids,
            }
        )
    status_timeline_rows = [
        {
            "date": day,
            "baseline_observations": details["baseline_observations"],
            "created": details["created"],
            "changed": details["changed"],
            "sources": [
                {"source_type": source_type, "source_id": source_id}
                for source_type, source_id in sorted(details["sources"])
            ],
        }
        for day, details in sorted(status_timeline.items())
    ]
    intention_progress = None
    if "intentions" in request.sources:
        period_comparison = None
        if "status_history" in request.sources:
            period_days = (end - start).days + 1
            previous_end = start - timedelta(days=1)
            previous_start = previous_end - timedelta(days=period_days - 1)
            history_coverage_start = _schema_coverage_start(connection, 15)
            period_comparison = {
                "period_days": period_days,
                "current_period": _intention_period_activity(
                    connection,
                    start=start,
                    end=end,
                    timezone=timezone,
                    history_coverage_start=history_coverage_start,
                ),
                "previous_period": _intention_period_activity(
                    connection,
                    start=previous_start,
                    end=previous_end,
                    timezone=timezone,
                    history_coverage_start=history_coverage_start,
                ),
            }
        intention_progress = {
            "created_count": len(intention_created_ids),
            "created_source_ids": sorted(intention_created_ids),
            "status_changed_count": (
                len(intention_changed_ids) if "status_history" in request.sources else None
            ),
            "status_changed_source_ids": sorted(intention_changed_ids),
            "marked_complete_count": (
                len(intention_marked_complete_ids)
                if "status_history" in request.sources
                else None
            ),
            "marked_complete_source_ids": sorted(intention_marked_complete_ids),
            "currently_open_count": len(intention_open_ids),
            "currently_open_source_ids": sorted(intention_open_ids),
            "period_comparison": period_comparison,
        }
    daily_record_comparison = None
    if "user_records" in request.sources:
        period_days = (end - start).days + 1
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=period_days - 1)
        record_coverage_start = _schema_coverage_start(connection, 16)
        daily_record_comparison = {
            "period_days": period_days,
            "current_period": _daily_record_period(
                connection,
                start=start,
                end=end,
                timezone=timezone,
                history_coverage_start=record_coverage_start,
            ),
            "previous_period": _daily_record_period(
                connection,
                start=previous_start,
                end=previous_end,
                timezone=timezone,
                history_coverage_start=record_coverage_start,
            ),
        }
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
        "overview": {
            "sources": request.sources,
            "metrics": overview_metrics,
            "status_timeline": status_timeline_rows,
            "intention_progress": intention_progress,
            "daily_record_comparison": daily_record_comparison,
        },
        "facts": facts,
        "suggestions": suggestions,
        "limitations": [
            "仅汇总你在本次明确勾选的资料来源；日常记录正文只有在勾选“我的日常记录”后才会返回。不会读取完整聊天正文，也不会调用语言模型。",
            "事件按其保存的本地日期归入范围；状态概览显示生成时的当前状态。状态历史从 schema v15 安装观察点开始，既有记录更早状态未知；状态记录变化不证明现实活动已完成。",
            "日常记录按录入日期归档，不随本次回顾时区重新换算；回顾结果仅在本次响应返回，不会自动写入记忆。",
            "待办/目标进展只统计所选范围内建立或关联的事项；标记完成代表系统记录了用户确认状态，不独立核验现实结果。未选择状态历史时，本期变更与完成数保持未知。",
            "上期对比仅使用状态历史中的新建和变化记录，按本期同等天数计算；迁移观察点之前的任一周期显示未知，不推断为零。",
            "日常记录对比只按用户录入的记录日期统计条数和有记录的日期；schema v16 前的周期显示未知，不据此评价生活质量或情绪。",
            "建议只依据列出的记录生成，用于核对和安排；不代表对你的情绪、心理或健康状况作出判断。",
            "报告仅在本次页面响应中生成，不另存副本；更正或删除来源后重新生成即可看到更新。",
        ],
    }
