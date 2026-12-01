from __future__ import annotations

from datetime import date, datetime

import pytest

from app.life_planning.planner import FixedEvent, PlanTask, plan_day


def test_day_planner_fits_tasks_around_fixed_events_without_persisting() -> None:
    result = plan_day(
        target_date=date(2026, 12, 2),
        timezone_name="Asia/Hong_Kong",
        available_from="09:00",
        available_until="18:00",
        tasks=[
            PlanTask("写周报", 120, "2026-12-02T12:00:00+08:00", "2026-12-01T10:00:00+00:00"),
            PlanTask("读论文", 90, None, "2026-12-01T11:00:00+00:00"),
            PlanTask("整理资料", 240, None, "2026-12-01T12:00:00+00:00"),
        ],
        fixed_events=[FixedEvent("看牙", "2026-12-02T15:30:00+08:00", 60)],
    )

    assert result["status"] == "partial"
    assert result["persisted"] is False
    assert result["commute_included"] is False
    assert result["scheduled"] == [
        {
            "title": "写周报",
            "start_local": "2026-12-02T09:00+08:00",
            "end_local": "2026-12-02T11:00+08:00",
            "duration_minutes": 120,
        },
        {
            "title": "读论文",
            "start_local": "2026-12-02T11:00+08:00",
            "end_local": "2026-12-02T12:30+08:00",
            "duration_minutes": 90,
        },
    ]
    assert result["fixed_events"] == [
        {
            "title": "看牙",
            "start_local": "2026-12-02T15:30+08:00",
            "end_local": "2026-12-02T16:30+08:00",
        }
    ]
    assert result["unscheduled"] == [
        {"title": "整理资料", "reason": "no_available_slot"}
    ]


def test_unknown_task_and_event_durations_are_never_guessed() -> None:
    task_result = plan_day(
        target_date=date(2026, 12, 2),
        timezone_name="Asia/Hong_Kong",
        available_from="09:00",
        available_until="18:00",
        tasks=[PlanTask("准备材料", None, None, "2026-12-01T10:00:00+00:00")],
        fixed_events=[],
    )
    assert task_result["status"] == "partial"
    assert task_result["needs_duration"] == [
        {"title": "准备材料", "reason": "duration_missing"}
    ]
    assert task_result["scheduled"] == []

    event_result = plan_day(
        target_date=date(2026, 12, 2),
        timezone_name="Asia/Hong_Kong",
        available_from="09:00",
        available_until="18:00",
        tasks=[PlanTask("准备材料", 60, None, "2026-12-01T10:00:00+00:00")],
        fixed_events=[FixedEvent("会面", "2026-12-02T10:00:00+08:00", None)],
    )
    assert event_result["status"] == "needs_clarification"
    assert event_result["scheduled"] == []
    assert event_result["needs_duration"] == [
        {"title": "会面", "reason": "duration_missing"}
    ]


def test_overlapping_fixed_events_stop_the_plan() -> None:
    with pytest.raises(ValueError, match="overlap"):
        plan_day(
            target_date=date(2026, 12, 2),
            timezone_name="Asia/Hong_Kong",
            available_from="09:00",
            available_until="18:00",
            tasks=[],
            fixed_events=[
                FixedEvent("会议一", "2026-12-02T10:00:00+08:00", 90),
                FixedEvent("会议二", "2026-12-02T11:00:00+08:00", 60),
            ],
        )


def test_same_day_plan_never_places_work_in_the_past() -> None:
    result = plan_day(
        target_date=date(2026, 12, 2),
        timezone_name="Asia/Hong_Kong",
        available_from="09:00",
        available_until="18:00",
        tasks=[PlanTask("回邮件", 30, None, "2026-12-01T10:00:00+00:00")],
        fixed_events=[],
        now=datetime.fromisoformat("2026-12-02T13:45:20+08:00"),
    )
    assert result["scheduled"][0]["start_local"] == "2026-12-02T13:46+08:00"

    elapsed = plan_day(
        target_date=date(2026, 12, 2),
        timezone_name="Asia/Hong_Kong",
        available_from="09:00",
        available_until="12:00",
        tasks=[PlanTask("回邮件", 30, None, "2026-12-01T10:00:00+00:00")],
        fixed_events=[],
        now=datetime.fromisoformat("2026-12-02T12:00:00+08:00"),
    )
    assert elapsed["status"] == "needs_user_input"
    assert elapsed["scheduled"] == []


@pytest.mark.parametrize(
    "target_date,available_from",
    [(date(2026, 11, 1), "01:30"), (date(2026, 3, 8), "02:30")],
)
def test_day_planner_rejects_ambiguous_or_nonexistent_local_time(
    target_date: date, available_from: str
) -> None:
    with pytest.raises(ValueError, match="ambiguous|does not exist"):
        plan_day(
            target_date=target_date,
            timezone_name="America/New_York",
            available_from=available_from,
            available_until="18:00",
            tasks=[],
            fixed_events=[],
        )
