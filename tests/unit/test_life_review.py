from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.chat.store import enqueue_message
from app.clock import FakeClock
from app.life_review import build_life_review
from app.life_review_schemas import LifeReviewRequest
from app.life_records import create_life_record, delete_life_record, update_life_record
from app.main import create_app
from app.memory.store import utc_text
from app.storage.db import migrate, open_database
from app.world import create_world_event, update_world_event_status


PASSWORD = "合成测试密码-生活回顾abc"
NOW = datetime(2026, 5, 1, 12, tzinfo=timezone.utc)


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _create_event(
    connection,
    *,
    title: str,
    start_at: str | None,
    precision: str = "date",
    key: str,
    end_at: str | None = None,
    source_event_id: str | None = None,
    timezone_name: str = "Asia/Shanghai",
) -> dict:
    return create_world_event(
        connection,
        title=title,
        start_at=start_at,
        end_at=end_at,
        time_precision=precision,
        timezone_name=timezone_name,
        source_event_id=source_event_id,
        idempotency_key=key,
        now=NOW,
    )


def _create_intention(connection, *, key: str, due_at: str | None, created_at=NOW) -> dict:
    from app.autonomy.intentions import create_intention

    return create_intention(
        connection,
        title="复习考试",
        goal="完成两章复习并复查错题",
        scope={"kind": "local_reminder"},
        due_at=due_at,
        expires_at=None,
        priority=3,
        idempotency_key=key,
        now=created_at,
    )


def _request(*, sources=("world_events", "intentions", "verified_activities"), **overrides):
    return LifeReviewRequest.model_validate(
        {
            "start_date": "2026-04-27",
            "end_date": "2026-05-01",
            "timezone": "Asia/Shanghai",
            "sources": list(sources),
            **overrides,
        }
    )


def test_life_review_uses_selected_evidenced_records_and_rule_based_suggestions(tmp_path) -> None:
    database = tmp_path / "life-review.db"
    _database(database)
    connection = open_database(database)
    try:
        private_message = enqueue_message(
            connection,
            conversation_id="primary",
            text="这段私人聊天不应进入回顾报告",
            idempotency_key="life-review-private-chat",
            now=NOW - timedelta(days=1),
        )
        exam = _create_event(
            connection,
            title="期末考试",
            start_at="2026-04-30",
            key="life-review-exam",
            source_event_id=private_message.event_id,
        )
        _create_event(
            connection,
            title="学习小组",
            start_at="2026-04-30",
            key="life-review-study-group",
        )
        _create_event(
            connection,
            title="跨月课程",
            start_at="2026-04",
            precision="month",
            key="life-review-month",
        )
        month_id = connection.execute(
            "SELECT id FROM world_events WHERE title='跨月课程'"
        ).fetchone()[0]
        _create_event(
            connection,
            title="三月旧安排",
            start_at="2026-03-20",
            key="life-review-outside",
        )
        _create_event(
            connection,
            title="日期未定的想法",
            start_at=None,
            precision="unknown",
            key="life-review-unknown",
        )
        intention = _create_intention(
            connection,
            key="life-review-intention",
            due_at="2026-04-30T09:00:00+08:00",
        )
        _create_intention(
            connection,
            key="life-review-intention-outside",
            due_at="2026-05-10T09:00:00+08:00",
            created_at=NOW - timedelta(days=40),
        )
        connection.execute(
            "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "review-tool-success",
                "public.read",
                "1",
                "synthetic-hash",
                "succeeded",
                "private-result-reference",
                json.dumps({"evidence_ids": ["evidence-article-7"]}),
                utc_text(NOW - timedelta(days=1)),
                utc_text(NOW - timedelta(days=1)),
            ),
        )
        connection.execute(
            "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "review-tool-no-evidence",
                "public.read",
                "1",
                "synthetic-hash-2",
                "succeeded",
                "private-result-reference-2",
                "[]",
                utc_text(NOW - timedelta(days=1)),
                utc_text(NOW - timedelta(days=1)),
            ),
        )
        before_audit = connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]

        report = build_life_review(connection, request=_request(), now=NOW)
        assert report["method"] == "deterministic_rules"
        assert report["overview"]["sources"] == [
            "world_events",
            "intentions",
            "verified_activities",
        ]
        metrics = {
            (item["category"], item["status_code"]): item
            for item in report["overview"]["metrics"]
        }
        assert metrics[("schedule", "planned")]["count"] == 3
        assert set(metrics[("schedule", "planned")]["source_ids"]) == {
            exam["id"],
            connection.execute(
                "SELECT id FROM world_events WHERE title='学习小组'"
            ).fetchone()[0],
            month_id,
        }
        assert metrics[("intention", "proposed")]["source_ids"] == [intention["id"]]
        assert metrics[("verified_activity", None)]["source_ids"] == ["review-tool-success"]
        assert {item["source_id"] for item in report["facts"]} == {
            exam["id"],
            connection.execute(
                "SELECT id FROM world_events WHERE title='学习小组'"
            ).fetchone()[0],
            month_id,
            intention["id"],
            "review-tool-success",
        }
        month_fact = next(item for item in report["facts"] if item["source_id"] == month_id)
        assert "跨月课程" in month_fact["summary"]
        assert "（仅精确到月份）" in month_fact["summary"]
        exam_fact = next(item for item in report["facts"] if item["source_id"] == exam["id"])
        assert exam_fact["evidence_ids"] == [private_message.event_id]
        assert "这段私人聊天不应进入回顾报告" not in json.dumps(report, ensure_ascii=False)
        assert "private-result-reference" not in json.dumps(report, ensure_ascii=False)
        assert {item["kind"] for item in report["suggestions"]} == {
            "schedule_check",
            "intention_follow_up",
        }
        assert connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == before_audit
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0

        schedules_only = build_life_review(
            connection,
            request=_request(sources=("world_events",)),
            now=NOW,
        )
        assert schedules_only["overview"]["sources"] == ["world_events"]
        assert all(
            item["category"] == "schedule"
            for item in schedules_only["overview"]["metrics"]
        )
        assert all(item["category"] == "schedule" for item in schedules_only["facts"])
        assert intention["id"] not in [item["source_id"] for item in schedules_only["facts"]]
    finally:
        connection.close()


def test_life_review_reports_source_linked_intention_progress_without_inventing_history(tmp_path) -> None:
    from app.autonomy.intentions import transition_intention

    database = tmp_path / "life-review-intention-progress.db"
    _database(database)
    connection = open_database(database)
    try:
        completed = _create_intention(
            connection,
            key="life-review-progress-completed",
            due_at="2026-05-01T23:00:00+08:00",
        )
        transition_intention(
            connection,
            intention_id=completed["id"],
            revision=1,
            action="start",
            idempotency_key="life-review-progress-start",
            now=NOW + timedelta(minutes=1),
        )
        transition_intention(
            connection,
            intention_id=completed["id"],
            revision=2,
            action="complete",
            idempotency_key="life-review-progress-complete",
            now=NOW + timedelta(minutes=2),
        )
        still_open = _create_intention(
            connection,
            key="life-review-progress-open",
            due_at="2026-04-30T23:00:00+08:00",
            created_at=NOW - timedelta(days=10),
        )

        report_without_history = build_life_review(
            connection,
            request=_request(sources=("intentions",)),
            now=NOW + timedelta(minutes=10),
        )
        progress_without_history = report_without_history["overview"]["intention_progress"]
        assert progress_without_history == {
            "created_count": 1,
            "created_source_ids": [completed["id"]],
            "status_changed_count": None,
            "status_changed_source_ids": [],
            "marked_complete_count": None,
            "marked_complete_source_ids": [],
            "currently_open_count": 1,
            "currently_open_source_ids": [still_open["id"]],
            "period_comparison": None,
        }

        report_with_history = build_life_review(
            connection,
            request=_request(sources=("intentions", "status_history")),
            now=NOW + timedelta(minutes=10),
        )
        progress_with_history = report_with_history["overview"]["intention_progress"]
        assert progress_with_history == {
            "created_count": 1,
            "created_source_ids": [completed["id"]],
            "status_changed_count": 1,
            "status_changed_source_ids": [completed["id"]],
            "marked_complete_count": 1,
            "marked_complete_source_ids": [completed["id"]],
            "currently_open_count": 1,
            "currently_open_source_ids": [still_open["id"]],
            "period_comparison": {
                "period_days": 5,
                "current_period": {
                    "start_date": "2026-04-27",
                    "end_date": "2026-05-01",
                    "history_available": False,
                    "created_count": None,
                    "created_source_ids": [],
                    "status_changed_count": None,
                    "status_changed_source_ids": [],
                    "marked_complete_count": None,
                    "marked_complete_source_ids": [],
                },
                "previous_period": {
                    "start_date": "2026-04-22",
                    "end_date": "2026-04-26",
                    "history_available": False,
                    "created_count": None,
                    "created_source_ids": [],
                    "status_changed_count": None,
                    "status_changed_source_ids": [],
                    "marked_complete_count": None,
                    "marked_complete_source_ids": [],
                },
            },
        }
        assert any(
            "确认状态" in limitation
            for limitation in report_with_history["limitations"]
        )
        assert still_open["id"] not in progress_with_history["marked_complete_source_ids"]
    finally:
        connection.close()


def test_life_review_compares_equal_periods_using_status_history_and_source_ids(tmp_path) -> None:
    from app.autonomy.intentions import transition_intention

    database = tmp_path / "life-review-period-comparison.db"
    _database(database)
    connection = open_database(database)
    try:
        connection.execute(
            "UPDATE schema_migrations SET applied_at=? WHERE version=15",
            ("2026-04-01T00:00:00+00:00",),
        )
        prior_completed = _create_intention(
            connection,
            key="life-review-prior-completed",
            due_at=None,
            created_at=NOW - timedelta(days=8),
        )
        transition_intention(
            connection,
            intention_id=prior_completed["id"],
            revision=1,
            action="start",
            idempotency_key="life-review-prior-start",
            now=NOW - timedelta(days=7),
        )
        transition_intention(
            connection,
            intention_id=prior_completed["id"],
            revision=2,
            action="complete",
            idempotency_key="life-review-prior-complete",
            now=NOW - timedelta(days=6),
        )
        prior_open = _create_intention(
            connection,
            key="life-review-prior-open",
            due_at=None,
            created_at=NOW - timedelta(days=6),
        )
        current_completed = _create_intention(
            connection,
            key="life-review-current-completed",
            due_at=None,
            created_at=NOW - timedelta(days=1),
        )
        transition_intention(
            connection,
            intention_id=current_completed["id"],
            revision=1,
            action="start",
            idempotency_key="life-review-current-start",
            now=NOW - timedelta(minutes=10),
        )
        transition_intention(
            connection,
            intention_id=current_completed["id"],
            revision=2,
            action="complete",
            idempotency_key="life-review-current-complete",
            now=NOW + timedelta(minutes=2),
        )

        report = build_life_review(
            connection,
            request=_request(sources=("intentions", "status_history")),
            now=NOW + timedelta(minutes=10),
        )

        comparison = report["overview"]["intention_progress"]["period_comparison"]
        assert comparison["period_days"] == 5
        assert comparison["current_period"] == {
            "start_date": "2026-04-27",
            "end_date": "2026-05-01",
            "history_available": True,
            "created_count": 1,
            "created_source_ids": [current_completed["id"]],
            "status_changed_count": 1,
            "status_changed_source_ids": [current_completed["id"]],
            "marked_complete_count": 1,
            "marked_complete_source_ids": [current_completed["id"]],
        }
        assert comparison["previous_period"] == {
            "start_date": "2026-04-22",
            "end_date": "2026-04-26",
            "history_available": True,
            "created_count": 2,
            "created_source_ids": sorted([prior_completed["id"], prior_open["id"]]),
            "status_changed_count": 1,
            "status_changed_source_ids": [prior_completed["id"]],
            "marked_complete_count": 1,
            "marked_complete_source_ids": [prior_completed["id"]],
        }
    finally:
        connection.close()


def test_life_review_comparison_marks_pre_migration_period_unknown(tmp_path) -> None:
    database = tmp_path / "life-review-partial-period-coverage.db"
    _database(database)
    connection = open_database(database)
    try:
        connection.execute(
            "UPDATE schema_migrations SET applied_at=? WHERE version=15",
            ("2026-04-30T00:00:00+00:00",),
        )
        current = _create_intention(
            connection,
            key="life-review-partial-current",
            due_at=None,
            created_at=NOW,
        )
        report = build_life_review(
            connection,
            request=_request(
                sources=("intentions", "status_history"),
                start_date="2026-05-01",
                end_date="2026-05-01",
            ),
            now=NOW,
        )

        comparison = report["overview"]["intention_progress"]["period_comparison"]
        assert comparison["period_days"] == 1
        assert comparison["current_period"]["history_available"] is True
        assert comparison["current_period"]["created_source_ids"] == [current["id"]]
        assert comparison["previous_period"] == {
            "start_date": "2026-04-30",
            "end_date": "2026-04-30",
            "history_available": False,
            "created_count": None,
            "created_source_ids": [],
            "status_changed_count": None,
            "status_changed_source_ids": [],
            "marked_complete_count": None,
            "marked_complete_source_ids": [],
        }
    finally:
        connection.close()


def test_life_review_observes_selected_timezone_and_excludes_unverified_tool_runs(tmp_path) -> None:
    database = tmp_path / "life-review-timezone.db"
    _database(database)
    connection = open_database(database)
    try:
        connection.execute(
            "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "boundary-activity",
                "local.study",
                "1",
                "hash",
                "succeeded",
                "private-result",
                '["proof-1"]',
                "2026-05-01T00:30:00+00:00",
                "2026-05-01T00:30:00+00:00",
            ),
        )
        report = build_life_review(
            connection,
            request=_request(
                sources=("verified_activities",),
                start_date="2026-04-30",
                end_date="2026-04-30",
            ),
            now=NOW,
        )
        assert report["facts"] == []  # 00:30 UTC is May 1 in Asia/Shanghai.
    finally:
        connection.close()


def test_life_review_can_show_status_history_with_truthful_baseline_language(tmp_path) -> None:
    database = tmp_path / "life-review-status-history.db"
    _database(database)
    connection = open_database(database)
    try:
        event = _create_event(
            connection,
            title="项目复盘",
            start_at="2026-04-30",
            key="life-review-status-event",
        )
        update_world_event_status(
            connection,
            event_id=event["id"],
            status="completed",
            revision=1,
            idempotency_key="life-review-status-complete",
            now=NOW + timedelta(minutes=1),
        )
        report = build_life_review(
            connection,
            request=_request(
                sources=("status_history",),
                start_date="2026-05-01",
                end_date="2026-05-01",
            ),
            now=NOW + timedelta(minutes=2),
        )
        assert report["overview"]["sources"] == ["status_history"]
        assert [fact["category"] for fact in report["facts"]] == [
            "status_change",
            "status_change",
        ]
        assert "初始状态为 计划中" in report["facts"][0]["summary"]
        assert "从 计划中 变为 已完成" in report["facts"][1]["summary"]
        assert all(fact["source_id"] == event["id"] for fact in report["facts"])
        assert all(fact["evidence_ids"] for fact in report["facts"])
        assert report["overview"]["status_timeline"] == [
            {
                "date": "2026-05-01",
                "baseline_observations": 0,
                "created": 1,
                "changed": 1,
                "sources": [{"source_type": "world_event", "source_id": event["id"]}],
            }
        ]
    finally:
        connection.close()


def test_life_review_status_timeline_groups_by_selected_local_date(tmp_path) -> None:
    database = tmp_path / "life-review-status-timeline.db"
    _database(database)
    connection = open_database(database)
    try:
        event = _create_event(
            connection,
            title="跨时区日程",
            start_at="2026-05-01",
            key="life-review-timeline-event",
        )
        update_world_event_status(
            connection,
            event_id=event["id"],
            status="completed",
            revision=1,
            idempotency_key="life-review-timeline-complete",
            now=NOW + timedelta(hours=5),
        )

        report = build_life_review(
            connection,
            request=_request(
                sources=("status_history",),
                start_date="2026-05-01",
                end_date="2026-05-02",
            ),
            now=NOW + timedelta(days=2),
        )

        assert report["overview"]["status_timeline"] == [
            {
                "date": "2026-05-01",
                "baseline_observations": 0,
                "created": 1,
                "changed": 0,
                "sources": [{"source_type": "world_event", "source_id": event["id"]}],
            },
            {
                "date": "2026-05-02",
                "baseline_observations": 0,
                "created": 0,
                "changed": 1,
                "sources": [{"source_type": "world_event", "source_id": event["id"]}],
            },
        ]
    finally:
        connection.close()


def test_life_review_includes_only_selected_in_range_user_records_and_current_edits(tmp_path) -> None:
    database = tmp_path / "life-review-user-records.db"
    _database(database)
    connection = open_database(database)
    try:
        record = create_life_record(
            connection,
            entry_date="2026-04-30",
            timezone_name="Pacific/Honolulu",
            title="真实发生的合成事项",
            content="一段用户明确录入的私人记录。",
            idempotency_key="life-review-user-record",
            now=NOW,
        )
        create_life_record(
            connection,
            entry_date="2026-04-26",
            timezone_name="Asia/Shanghai",
            title="范围外记录",
            content="不应进入本次回顾。",
            idempotency_key="life-review-user-record-outside",
            now=NOW,
        )
        create_life_record(
            connection,
            entry_date="2026-04-26",
            timezone_name="Asia/Shanghai",
            title="上期同日记录",
            content="同一记录日期允许有多条日常记录。",
            idempotency_key="life-review-user-record-prior-duplicate-day",
            now=NOW,
        )
        connection.execute(
            "UPDATE schema_migrations SET applied_at=? WHERE version=16",
            ("2026-04-01T00:00:00+00:00",),
        )
        selected = build_life_review(
            connection,
            request=_request(sources=("user_records",)),
            now=NOW,
        )
        assert selected["overview"]["sources"] == ["user_records"]
        assert len(selected["facts"]) == 1
        fact = selected["facts"][0]
        assert fact["category"] == "user_record"
        assert fact["source_type"] == "life_record"
        assert fact["source_id"] == record["id"]
        assert fact["occurred_at"] == "2026-04-30"
        assert "Pacific/Honolulu" in fact["summary"]
        assert "一段用户明确录入的私人记录。" in fact["summary"]
        assert fact["evidence_ids"] == []
        assert selected["overview"]["metrics"] == [
            {
                "category": "user_record",
                "status_code": None,
                "label": "个人日常记录",
                "count": 1,
                "source_ids": [record["id"]],
            }
        ]
        comparison = selected["overview"]["daily_record_comparison"]
        previous_ids = sorted(
            row[0] for row in connection.execute(
                "SELECT id FROM life_records WHERE entry_date='2026-04-26'"
            ).fetchall()
        )
        assert comparison == {
            "period_days": 5,
            "current_period": {
                "start_date": "2026-04-27",
                "end_date": "2026-05-01",
                "history_available": True,
                "record_count": 1,
                "record_day_count": 1,
                "source_ids": [record["id"]],
            },
            "previous_period": {
                "start_date": "2026-04-22",
                "end_date": "2026-04-26",
                "history_available": True,
                "record_count": 2,
                "record_day_count": 1,
                "source_ids": previous_ids,
            },
        }

        excluded = build_life_review(
            connection,
            request=_request(sources=("world_events",)),
            now=NOW,
        )
        assert excluded["facts"] == []
        assert "user_records" not in excluded["overview"]["sources"]
        assert excluded["overview"]["daily_record_comparison"] is None

        updated = update_life_record(
            connection,
            record_id=record["id"],
            revision=1,
            entry_date="2026-04-30",
            timezone_name="Pacific/Honolulu",
            title="更正后的标题",
            content="更正后的日常内容。",
            idempotency_key="life-review-user-record-correction",
            now=NOW,
        )
        corrected = build_life_review(
            connection,
            request=_request(sources=("user_records",)),
            now=NOW,
        )
        assert updated["revision"] == 2
        assert "更正后的日常内容。" in corrected["facts"][0]["summary"]
        assert "一段用户明确录入的私人记录。" not in corrected["facts"][0]["summary"]

        delete_life_record(
            connection,
            record_id=record["id"],
            revision=2,
            idempotency_key="life-review-user-record-delete",
            now=NOW,
        )
        deleted = build_life_review(
            connection,
            request=_request(sources=("user_records",)),
            now=NOW,
        )
        assert deleted["facts"] == []
        assert deleted["overview"]["metrics"] == []
        assert deleted["overview"]["daily_record_comparison"]["current_period"]["record_count"] == 0
    finally:
        connection.close()


def test_life_review_api_reads_personal_records_only_when_selected(tmp_path) -> None:
    database = tmp_path / "life-review-user-records-api.db"
    _database(database)
    connection = open_database(database)
    try:
        create_life_record(
            connection,
            entry_date="2026-05-01",
            timezone_name="Asia/Hong_Kong",
            title="用户选择的记录",
            content="这条正文只用于用户主动选择的本次回顾。",
            idempotency_key="life-review-api-record",
            now=NOW,
        )
    finally:
        connection.close()
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        body = {
            "start_date": "2026-05-01",
            "end_date": "2026-05-01",
            "timezone": "Asia/Hong_Kong",
            "sources": ["user_records"],
        }
        response = client.post("/v1/life-review", json=body, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "这条正文只用于用户主动选择的本次回顾。" in response.json()["facts"][0]["summary"]


def test_life_review_daily_record_comparison_marks_pre_migration_windows_unknown(tmp_path) -> None:
    database = tmp_path / "life-review-user-record-history-unknown.db"
    _database(database)
    connection = open_database(database)
    try:
        create_life_record(
            connection,
            entry_date="2026-04-30",
            timezone_name="Asia/Shanghai",
            title="合成迁移前日期记录",
            content="这条记录不能证明迁移前的日期都有完整记录。",
            idempotency_key="life-review-user-record-history-unknown",
            now=NOW,
        )
        report = build_life_review(
            connection,
            request=_request(sources=("user_records",)),
            now=NOW,
        )
        comparison = report["overview"]["daily_record_comparison"]
        assert comparison["current_period"]["history_available"] is False
        assert comparison["current_period"]["record_count"] is None
        assert comparison["previous_period"]["history_available"] is False
        assert comparison["previous_period"]["record_day_count"] is None
    finally:
        connection.close()


def test_life_review_api_requires_session_csrf_and_rejects_future_period(tmp_path) -> None:
    database = tmp_path / "life-review-api.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        body = {
            "start_date": "2026-05-01",
            "end_date": "2026-05-01",
            "timezone": "Asia/Shanghai",
            "sources": ["world_events"],
        }
        assert client.post("/v1/life-review", json=body).status_code == 401
        login = client.post("/v1/auth/login", json={"password": PASSWORD})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        assert client.post(
            "/v1/life-review", json=body, headers={"X-CSRF-Token": "invalid"}
        ).status_code == 403
        response = client.post(
            "/v1/life-review", json=body, headers={"X-CSRF-Token": csrf}
        )
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["facts"] == []
        assert response.json()["overview"] == {
            "sources": ["world_events"],
            "metrics": [],
            "status_timeline": [],
            "intention_progress": None,
            "daily_record_comparison": None,
        }
        future = client.post(
            "/v1/life-review",
            json={**body, "start_date": "2026-05-02", "end_date": "2026-05-02"},
            headers={"X-CSRF-Token": csrf},
        )
        assert future.status_code == 400


def test_life_review_rejects_invalid_range_sources_and_timezone() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(start_date="2026-05-01", end_date="2026-04-30")
    with pytest.raises(ValidationError):
        _request(start_date="2026-03-01", end_date="2026-05-01")
    with pytest.raises(ValidationError):
        _request(sources=())
    with pytest.raises(ValidationError):
        _request(timezone="Mars/NoSuchPlace")
