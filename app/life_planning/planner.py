from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.memory.store import utc_text


@dataclass(frozen=True)
class PlanTask:
    title: str
    duration_minutes: int | None
    due_at: str | None
    created_at: str


@dataclass(frozen=True)
class FixedEvent:
    title: str
    starts_at: str
    duration_minutes: int | None


def _local_datetime(day: date, value: str, zone: ZoneInfo) -> datetime:
    try:
        parsed_time = time.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("availability time must use HH:MM") from exc
    if parsed_time.tzinfo is not None or parsed_time.second or parsed_time.microsecond:
        raise ValueError("availability time must use local HH:MM")
    naive = datetime.combine(day, parsed_time)
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise ValueError("availability time is ambiguous in the selected timezone")
    if first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != naive:
        raise ValueError("availability time does not exist in the selected timezone")
    return first


def _event_bounds(event: FixedEvent, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.fromisoformat(event.starts_at)
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("fixed event timestamp must include an explicit offset")
    local_start = start.astimezone(zone)
    if event.duration_minutes is None:
        return local_start, local_start
    return local_start, local_start + timedelta(minutes=event.duration_minutes)


def plan_day(
    *,
    target_date: date,
    timezone_name: str,
    available_from: str,
    available_until: str,
    tasks: list[PlanTask],
    fixed_events: list[FixedEvent],
    now: datetime | None = None,
) -> dict[str, object]:
    """Create a deterministic, non-persistent schedule suggestion."""
    zone = ZoneInfo(timezone_name)
    window_start = _local_datetime(target_date, available_from, zone)
    window_end = _local_datetime(target_date, available_until, zone)
    if window_end <= window_start:
        raise ValueError("availability window must end after it starts on the same day")
    if now is not None:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("current time must include an explicit timezone")
        local_now = now.astimezone(zone)
        if target_date < local_now.date():
            return {
                "status": "needs_user_input",
                "target_date": target_date.isoformat(),
                "timezone_name": timezone_name,
                "availability": {"from": available_from, "until": available_until},
                "question": "目标日期已经过去，请提供今天或未来日期。",
                "scheduled": [],
                "needs_duration": [],
                "unscheduled": [],
                "commute_included": False,
                "persisted": False,
            }
        if target_date == local_now.date():
            minute_start = local_now.replace(second=0, microsecond=0)
            if local_now.second or local_now.microsecond:
                minute_start += timedelta(minutes=1)
            window_start = max(window_start, minute_start)
            if window_start >= window_end:
                return {
                    "status": "needs_user_input",
                    "target_date": target_date.isoformat(),
                    "timezone_name": timezone_name,
                    "availability": {"from": available_from, "until": available_until},
                    "question": "今天给出的可用时间段已经结束，请提供还可安排的时间。",
                    "scheduled": [],
                    "needs_duration": [],
                    "unscheduled": [],
                    "commute_included": False,
                    "persisted": False,
                }

    blockers: list[dict[str, str]] = []
    occupied: list[tuple[datetime, datetime, str]] = []
    for event in fixed_events:
        bounds = _event_bounds(event, zone)
        start, end = bounds
        if event.duration_minutes is None:
            # Calendar entries are bounded to at most 24 hours. Unknown lengths
            # that could intersect the requested window block planning safely.
            if start < window_end and start + timedelta(days=1) > window_start:
                blockers.append({"title": event.title, "reason": "duration_missing"})
            continue
        if end <= window_start or start >= window_end:
            continue
        occupied.append((max(start, window_start), min(end, window_end), event.title))

    occupied.sort(key=lambda interval: interval[0])
    for previous, current in zip(occupied, occupied[1:]):
        if current[0] < previous[1]:
            raise ValueError("confirmed appointments overlap; resolve the conflict first")
    if blockers:
        return {
            "status": "needs_clarification",
            "target_date": target_date.isoformat(),
            "timezone_name": timezone_name,
            "availability": {"from": available_from, "until": available_until},
            "scheduled": [],
            "needs_duration": blockers,
            "unscheduled": [],
            "commute_included": False,
            "persisted": False,
        }

    free_intervals: list[tuple[datetime, datetime]] = []
    cursor = window_start
    for start, end, _title in occupied:
        if cursor < start:
            free_intervals.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < window_end:
        free_intervals.append((cursor, window_end))

    def task_order(task: PlanTask) -> tuple[datetime, str, str]:
        if not task.due_at:
            return datetime.max.replace(tzinfo=timezone.utc), task.created_at, task.title
        deadline = datetime.fromisoformat(task.due_at)
        if deadline.tzinfo is None or deadline.utcoffset() is None:
            raise ValueError("task deadline must include an explicit offset")
        return deadline.astimezone(timezone.utc), task.created_at, task.title

    ordered_tasks = sorted(tasks, key=task_order)
    scheduled: list[dict[str, str | int]] = []
    needs_duration: list[dict[str, str]] = []
    unscheduled: list[dict[str, str]] = []
    for task in ordered_tasks:
        if task.duration_minutes is None:
            needs_duration.append({"title": task.title, "reason": "duration_missing"})
            continue
        if task.duration_minutes < 1 or task.duration_minutes > 720:
            raise ValueError("task duration must be between 1 and 720 minutes")
        deadline = None
        if task.due_at:
            parsed_deadline = datetime.fromisoformat(task.due_at)
            if parsed_deadline.tzinfo is None or parsed_deadline.utcoffset() is None:
                raise ValueError("task deadline must include an explicit offset")
            deadline = parsed_deadline.astimezone(zone)
        placement: tuple[int, datetime, datetime] | None = None
        duration = timedelta(minutes=task.duration_minutes)
        for index, (free_start, free_end) in enumerate(free_intervals):
            start = free_start
            end = start + duration
            if end > free_end or (deadline is not None and end > deadline):
                continue
            placement = index, start, end
            break
        if placement is None:
            reason = (
                "no_available_slot_before_deadline"
                if task.due_at is not None
                else "no_available_slot"
            )
            unscheduled.append({"title": task.title, "reason": reason})
            continue
        index, start, end = placement
        free_start, free_end = free_intervals[index]
        if end < free_end:
            free_intervals[index] = (end, free_end)
        else:
            free_intervals.pop(index)
        scheduled.append(
            {
                "title": task.title,
                "start_local": start.isoformat(timespec="minutes"),
                "end_local": end.isoformat(timespec="minutes"),
                "duration_minutes": task.duration_minutes,
            }
        )

    scheduled.sort(key=lambda item: str(item["start_local"]))
    status = "partial" if unscheduled or needs_duration else "proposed"
    return {
        "status": status,
        "target_date": target_date.isoformat(),
        "timezone_name": timezone_name,
        "availability": {"from": available_from, "until": available_until},
        "fixed_events": [
            {"title": title, "start_local": start.isoformat(timespec="minutes"),
             "end_local": end.isoformat(timespec="minutes")}
            for start, end, title in occupied
        ],
        "scheduled": scheduled,
        "needs_duration": needs_duration,
        "unscheduled": unscheduled,
        "commute_included": False,
        "persisted": False,
    }


def suggest_day_plan(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    target_date: date,
    timezone_name: str,
    available_from: str,
    available_until: str,
    now: datetime,
) -> dict[str, object]:
    """Plan confirmed tasks around confirmed appointments in one conversation."""
    zone = ZoneInfo(timezone_name)
    day_start = datetime.combine(target_date, time.min, tzinfo=zone)
    day_end = datetime.combine(target_date + timedelta(days=1), time.min, tzinfo=zone)
    lookback = day_start - timedelta(days=1)
    rows = connection.execute(
        "SELECT title,starts_at,due_at,duration_minutes,created_at,entry_type "
        "FROM planned_life_items WHERE conversation_id=? AND status='confirmed' "
        "AND entry_type='appointment' AND starts_at>=? AND starts_at<? "
        "ORDER BY starts_at LIMIT 50",
        (conversation_id, utc_text(lookback), utc_text(day_end)),
    ).fetchall()
    fixed_events = [
        FixedEvent(row["title"], row["starts_at"], row["duration_minutes"])
        for row in rows
    ]
    due_floor = utc_text(day_start)
    task_rows = connection.execute(
        "SELECT title,due_at,duration_minutes,created_at FROM planned_life_items "
        "WHERE conversation_id=? AND status='confirmed' AND entry_type='task' "
        "AND starts_at IS NULL AND (due_at IS NULL OR due_at>=?) "
        "ORDER BY CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,due_at,created_at LIMIT 30",
        (conversation_id, due_floor),
    ).fetchall()
    tasks = [
        PlanTask(row["title"], row["duration_minutes"], row["due_at"], row["created_at"])
        for row in task_rows
    ]
    result = plan_day(
        target_date=target_date,
        timezone_name=timezone_name,
        available_from=available_from,
        available_until=available_until,
        tasks=tasks,
        fixed_events=fixed_events,
        now=now,
    )
    result["task_count"] = len(tasks)
    return result
