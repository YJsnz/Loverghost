from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.growth.consolidation import (
    consolidate_due_days,
    consolidate_previous_local_day,
    invalidate_consolidations,
    latest_consolidation,
)
from app.growth.learning import create_learning_task, record_learning_attempt, start_learning_task
from app.clock import FakeClock
from app.storage.db import migrate, open_database
from autonomy_test_support import configured_worker


NOW = datetime(2026, 6, 3, 4, tzinfo=timezone.utc)


def _learning_attempt(connection, *, task_id: str, run_id: str, outcome: str, at: datetime) -> None:
    evidence = '[{"kind":"public_source","id":"source-synthetic"}]' if outcome == "succeeded" else "[]"
    result_ref = "practice-result-synthetic" if outcome == "succeeded" else None
    connection.execute(
        "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,error_code,evidence_json,started_at,finished_at) "
        "VALUES (?, 'synthetic_practice','1',?,?,?,NULL,?,?,?)",
        (run_id, run_id, outcome, result_ref, evidence, at.isoformat(), at.isoformat()),
    )
    record_learning_attempt(
        connection,
        task_id=task_id,
        tool_run_id=run_id,
        idempotency_key=f"attempt:{run_id}",
        max_attempts=3,
        now=at,
    )


def _active_learning_task(connection, suffix: str = "one", *, at: datetime | None = None) -> str:
    created_at = at or NOW - timedelta(days=1)
    task = create_learning_task(
        connection,
        goal="合成练习任务，不进入巩固摘要正文",
        goal_value=0.8,
        knowledge_gap=0.5,
        loss_previous=0.7,
        loss_recent=0.2,
        estimated_cost_micro=10,
        idempotency_key=f"create-synthetic-task:{suffix}",
        now=created_at,
    )
    start_learning_task(
        connection,
        task_id=task["id"],
        idempotency_key=f"start-synthetic-task:{suffix}",
        enabled=True,
        now=created_at,
        timezone_name="UTC",
        max_tasks_daily=2,
        daily_budget_micro=100,
    )
    return task["id"]


def test_daily_consolidation_is_due_idempotent_and_evidence_linked(tmp_path) -> None:
    connection = open_database(tmp_path / "consolidation.db")
    migrate(connection)
    try:
        success_task_id = _active_learning_task(connection, "success")
        failure_task_id = _active_learning_task(connection, "failure")
        previous_day = NOW - timedelta(hours=8)
        _learning_attempt(connection, task_id=success_task_id, run_id="run-success", outcome="succeeded", at=previous_day)
        _learning_attempt(
            connection, task_id=failure_task_id, run_id="run-failed", outcome="failed",
            at=previous_day + timedelta(hours=1),
        )
        connection.execute(
            "INSERT INTO experiences(id,features_json,outcome_json,training_allowed,created_at) VALUES (?,?,?,?,?)",
            ("orphan-experience", '{"learning_task_id":"missing"}', '{"tool_run_id":"missing","outcome":"succeeded"}', 0, previous_day.isoformat()),
        )

        early = consolidate_previous_local_day(
            connection, now=NOW.replace(hour=1), timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert early == {"status": "not_due"}
        assert latest_consolidation(connection) is None

        summary = consolidate_previous_local_day(
            connection, now=NOW, timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert summary["status"] == "completed"
        assert summary["local_date"] == "2026-06-02"
        assert summary["experience_count"] == 2
        assert summary["succeeded_count"] == 1
        assert summary["failed_count"] == 1
        assert summary["records"][0]["evidence"] == [
            {"kind": "public_source", "id": "source-synthetic"}
        ]
        assert "goal" not in summary["records"][0]
        assert "practice-result-synthetic" not in json.dumps(summary)

        replay = consolidate_previous_local_day(
            connection, now=NOW + timedelta(minutes=30), timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert replay == summary
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='development.daily_consolidated'"
        ).fetchone()[0] == 1
        assert latest_consolidation(connection) == summary
    finally:
        connection.close()


def test_consolidation_requires_permission_and_withdrawal_invalidates_summary(tmp_path) -> None:
    connection = open_database(tmp_path / "consolidation-revoke.db")
    migrate(connection)
    try:
        disabled = consolidate_previous_local_day(
            connection, now=NOW, timezone_name="UTC", local_time="02:00", enabled=False,
        )
        assert disabled == {"status": "disabled"}
        assert latest_consolidation(connection) is None

        task_id = _active_learning_task(connection, "withdraw")
        _learning_attempt(
            connection, task_id=task_id, run_id="run-to-withdraw", outcome="succeeded",
            at=NOW - timedelta(hours=8),
        )
        result = consolidate_previous_local_day(
            connection, now=NOW, timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert result["experience_count"] == 1
        connection.execute("DELETE FROM experiences WHERE id=?", (result["records"][0]["experience_id"],))
        assert invalidate_consolidations(connection, tool_run_id="run-to-withdraw") == 1
        assert latest_consolidation(connection) is None
    finally:
        connection.close()


def test_withdrawal_invalidates_following_days_in_the_same_timezone_only(tmp_path) -> None:
    connection = open_database(tmp_path / "consolidation-timeline.db")
    migrate(connection)
    try:
        state = json.dumps({"records": [{"tool_run_id": "withdrawn-run"}]})
        other_zone = json.dumps({"records": [{"tool_run_id": "unrelated-run"}]})
        for name, content in (
            ("development_consolidation:UTC:2026-06-01", state),
            ("development_consolidation:UTC:2026-06-02", other_zone),
            ("development_consolidation:Asia/Hong_Kong:2026-06-02", other_zone),
        ):
            connection.execute(
                "INSERT INTO state_snapshots(name,revision,state_json,updated_at) VALUES (?,1,?,?)",
                (name, content, NOW.isoformat()),
            )
        assert invalidate_consolidations(connection, tool_run_id="withdrawn-run") == 2
        remaining = [row[0] for row in connection.execute("SELECT name FROM state_snapshots ORDER BY name")]
        assert remaining == ["development_consolidation:Asia/Hong_Kong:2026-06-02"]
    finally:
        connection.close()


def test_empty_day_is_recorded_once_without_inventing_experience(tmp_path) -> None:
    connection = open_database(tmp_path / "consolidation-empty.db")
    migrate(connection)
    try:
        result = consolidate_previous_local_day(
            connection, now=NOW, timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert result["status"] == "empty"
        assert result["experience_count"] == 0
        assert result["records"] == []
    finally:
        connection.close()


def test_due_days_catch_up_after_restart_in_order_and_with_bounded_batches(tmp_path) -> None:
    path = tmp_path / "consolidation-catch-up.db"
    connection = open_database(path)
    migrate(connection)
    try:
        task_id = _active_learning_task(connection, "catch-up-day-1", at=datetime(2026, 6, 1, 8, tzinfo=timezone.utc))
        _learning_attempt(connection, task_id=task_id, run_id="catch-up-run-1", outcome="succeeded",
                          at=datetime(2026, 6, 1, 12, tzinfo=timezone.utc))
        first = consolidate_previous_local_day(
            connection,
            now=datetime(2026, 6, 2, 3, tzinfo=timezone.utc),
            timezone_name="UTC", local_time="02:00", enabled=True,
        )
        assert first["local_date"] == "2026-06-01"
    finally:
        connection.close()

    # The process is restarted two days later; each run fills one day and persists its cursor.
    connection = open_database(path)
    try:
        for index, day in enumerate((2, 3), start=2):
            task_id = _active_learning_task(
                connection, f"catch-up-day-{day}", at=datetime(2026, 6, day, 8, tzinfo=timezone.utc)
            )
            _learning_attempt(
                connection, task_id=task_id, run_id=f"catch-up-run-{index}", outcome="succeeded",
                at=datetime(2026, 6, day, 12, tzinfo=timezone.utc),
            )
        now = datetime(2026, 6, 4, 4, tzinfo=timezone.utc)
        second = consolidate_due_days(
            connection, now=now, timezone_name="UTC", local_time="02:00", enabled=True, max_days_per_tick=1,
        )
        assert second["local_date"] == "2026-06-02"
        connection.close()

        connection = open_database(path)
        third = consolidate_due_days(
            connection, now=now, timezone_name="UTC", local_time="02:00", enabled=True, max_days_per_tick=1,
        )
        assert third["local_date"] == "2026-06-03"
        assert latest_consolidation(connection)["local_date"] == "2026-06-03"
    finally:
        connection.close()


def test_autonomy_worker_runs_consolidation_only_with_user_category_authorization(tmp_path) -> None:
    database = tmp_path / "consolidation-worker.db"
    connection = open_database(database)
    migrate(connection)
    try:
        task_id = _active_learning_task(connection, "worker")
        _learning_attempt(
            connection, task_id=task_id, run_id="worker-run", outcome="succeeded",
            at=NOW - timedelta(hours=8),
        )
    finally:
        connection.close()

    worker = configured_worker(
        database,
        FakeClock(NOW),
        enabled=True,
        allowed_categories=("memory_consolidation",),
        timezone_name="UTC",
    )
    assert worker.run_once() == 0
    connection = open_database(database)
    try:
        summary = latest_consolidation(connection)
        assert summary is not None
        assert summary["local_date"] == "2026-06-02"
        assert summary["experience_count"] == 1
    finally:
        connection.close()
