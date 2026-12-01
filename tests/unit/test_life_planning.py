from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.chat.store import enqueue_message
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.life_planning.schemas import PlanningCandidate
from app.life_planning.service import resolve_pending_command, save_candidate
from app.providers.base import ModelResult
from app.storage.db import migrate, open_database


def _candidate(**updates) -> PlanningCandidate:
    values = {
        "entry_type": "appointment",
        "title": "看牙",
        "starts_at": "2026-12-02T15:00:00+08:00",
        "due_at": None,
        "timezone_name": "Asia/Hong_Kong",
        "location": "九龙",
        "duration_minutes": 60,
        "reminder_before_minutes": 30,
        "time_unspecified": False,
        "clarification_question": None,
    }
    values.update(updates)
    return PlanningCandidate.model_validate(values)


def _message(connection, *, text: str, key: str, now: datetime):
    return enqueue_message(
        connection,
        conversation_id="primary",
        text=text,
        idempotency_key=key,
        now=now,
        source="personal_wechat",
        channel="personal_wechat",
        sender_ref="owner",
    )


def _database(path):
    connection = open_database(path)
    migrate(connection)
    return connection


def test_planning_candidate_rejects_missing_offsets_bad_zones_and_fake_time_options() -> None:
    with pytest.raises(ValidationError):
        _candidate(starts_at="2026-12-02T15:00:00")
    with pytest.raises(ValidationError):
        _candidate(timezone_name="not/a-zone")
    with pytest.raises(ValidationError):
        _candidate(starts_at="2026-12-02T15:00:00+09:00")
    with pytest.raises(ValidationError):
        _candidate(
            starts_at="2026-11-01T01:30:00-04:00",
            timezone_name="America/New_York",
        )
    with pytest.raises(ValidationError):
        _candidate(time_unspecified=True)


def test_candidate_is_only_a_pending_proposal_until_explicit_confirmation(tmp_path) -> None:
    database = tmp_path / "planning.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    try:
        source = _message(connection, text="明天下午去看牙", key="plan-source", now=now)
        connection.execute("BEGIN IMMEDIATE")
        proposal_id, created = save_candidate(
            connection,
            candidate=_candidate(),
            conversation_id="primary",
            source_event_id=source.event_id,
            now=now,
        )
        connection.commit()
        assert created is True
        assert connection.execute(
            "SELECT status FROM life_planning_proposals WHERE id=?", (proposal_id,)
        ).fetchone()[0] == "pending"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0

        confirmation = _message(connection, text="确认", key="plan-confirm", now=now + timedelta(minutes=1))
        result = resolve_pending_command(
            connection,
            conversation_id="primary",
            message_text="确认",
            user_event_id=confirmation.event_id,
            now=now + timedelta(minutes=1),
        )
        assert result is not None and result.status == "confirmed"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 1
        item = connection.execute("SELECT * FROM planned_life_items").fetchone()
        assert item["starts_at"] == "2026-12-02T07:00:00.000000+00:00"
        assert item["timezone_name"] == "Asia/Hong_Kong"
        assert json.loads(item["evidence_event_ids_json"]) == [source.event_id]
        reminder = connection.execute(
            "SELECT due_at,expires_at,status FROM life_calendar_reminders WHERE planned_item_id=?",
            (item["id"],),
        ).fetchone()
        assert tuple(reminder) == (
            "2026-12-02T06:30:00.000000+00:00",
            "2026-12-02T07:15:00.000000+00:00",
            "scheduled",
        )
        assert "微信提醒" in result.reply

        replay = resolve_pending_command(
            connection,
            conversation_id="primary",
            message_text="确认",
            user_event_id=confirmation.event_id,
            now=now + timedelta(minutes=1),
        )
        assert replay == result
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 1
    finally:
        connection.close()


def test_clarification_required_prevents_confirmation_and_cancellation_adds_nothing(tmp_path) -> None:
    database = tmp_path / "planning-clarify.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    try:
        source = _message(connection, text="我想预约看牙", key="plan-clarify-source", now=now)
        incomplete = _candidate(
            starts_at=None,
            location=None,
            duration_minutes=None,
            reminder_before_minutes=None,
            clarification_question="你想约在什么日期和时间？",
        )
        connection.execute("BEGIN IMMEDIATE")
        save_candidate(
            connection, candidate=incomplete, conversation_id="primary",
            source_event_id=source.event_id, now=now,
        )
        connection.commit()
        confirmation = _message(connection, text="确认", key="plan-incomplete-confirm", now=now)
        result = resolve_pending_command(
            connection,
            conversation_id="primary",
            message_text="确认",
            user_event_id=confirmation.event_id,
            now=now,
        )
        assert result is not None and result.status == "needs_clarification"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0

        cancellation = _message(connection, text="取消", key="plan-cancel", now=now)
        cancelled = resolve_pending_command(
            connection,
            conversation_id="primary",
            message_text="取消",
            user_event_id=cancellation.event_id,
            now=now,
        )
        assert cancelled is not None and cancelled.status == "cancelled"
        assert connection.execute(
            "SELECT status FROM life_planning_proposals WHERE source_event_id=?",
            (source.event_id,),
        ).fetchone()[0] == "cancelled"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0
    finally:
        connection.close()


def test_expired_and_past_time_proposals_never_become_active(tmp_path) -> None:
    database = tmp_path / "planning-expiry.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    try:
        source = _message(connection, text="明天下午看牙", key="plan-expire-source", now=now)
        connection.execute("BEGIN IMMEDIATE")
        proposal_id, _ = save_candidate(
            connection, candidate=_candidate(), conversation_id="primary",
            source_event_id=source.event_id, now=now,
        )
        connection.commit()
        connection.execute(
            "UPDATE life_planning_proposals SET expires_at=? WHERE id=?",
            ((now + timedelta(hours=1)).isoformat(), proposal_id),
        )
        confirm = _message(connection, text="确认", key="plan-expired-confirm", now=now)
        result = resolve_pending_command(
            connection, conversation_id="primary", message_text="确认",
            user_event_id=confirm.event_id, now=now + timedelta(hours=2),
        )
        assert result is not None and result.status == "expired"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0

        past = _candidate(starts_at="2026-11-30T15:00:00+08:00")
        with pytest.raises(ValueError, match="future"):
            save_candidate(
                connection, candidate=past, conversation_id="primary",
                source_event_id=source.event_id, now=now,
            )
    finally:
        connection.close()


class _ScheduleProvider:
    provider = "mock"
    model_id = "mock-v1"
    price_version = "mock-v1"

    def __init__(self, candidate: dict | None) -> None:
        self.candidate = candidate
        self.calls = 0

    async def generate(self, _request):
        self.calls += 1
        output = {
            "reply": "收到，我帮你整理一下。",
            "affect": {"tone": "warm"},
            "schedule_candidate": self.candidate,
        }
        return ModelResult(
            text=json.dumps(output, ensure_ascii=False),
            provider=self.provider,
            model=self.model_id,
            status="ok",
            usage={},
        )


def test_chat_creates_pending_schedule_and_exact_confirmation_saves_it_without_second_model_call(tmp_path) -> None:
    database = tmp_path / "planning-chat.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    try:
        source = _message(
            connection,
            text="明天下午三点去看牙，帮我记一下",
            key="planning-chat-source",
            now=now,
        )
    finally:
        connection.close()

    candidate = _candidate().model_dump(mode="json")
    provider = _ScheduleProvider(candidate)
    worker = ChatWorker(database, FakeClock(now), provider=provider)
    assert asyncio.run(worker.run_once()) is True
    connection = open_database(database)
    try:
        proposal = connection.execute(
            "SELECT * FROM life_planning_proposals WHERE source_event_id=?", (source.event_id,)
        ).fetchone()
        assert proposal["status"] == "pending"
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0
        assistant = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND role='assistant'", (source.event_id,)
        ).fetchone()[0]
        assert "还没有写入正式日程" in assistant
        confirmation = _message(
            connection, text="确认", key="planning-chat-confirm", now=now + timedelta(minutes=1)
        )
    finally:
        connection.close()

    confirm_worker = ChatWorker(database, FakeClock(now + timedelta(minutes=1)), provider=provider)
    assert asyncio.run(confirm_worker.run_once()) is True
    assert provider.calls == 1
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 1
        assistant = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND role='assistant'", (confirmation.event_id,)
        ).fetchone()[0]
        assert "已经加入你的日程" in assistant
    finally:
        connection.close()


def test_invalid_schedule_candidate_is_rejected_but_chat_reply_still_completes(tmp_path) -> None:
    database = tmp_path / "planning-invalid.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    message = _message(
        connection, text="帮我安排明天下午三点看牙", key="planning-invalid", now=now
    )
    connection.close()
    provider = _ScheduleProvider({"entry_type": "appointment", "title": "看牙", "unknown": True})
    assert asyncio.run(ChatWorker(database, FakeClock(now), provider=provider).run_once()) is True
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM life_planning_proposals").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0
        response = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND role='assistant'", (message.event_id,)
        ).fetchone()[0]
        assert "没有加入日程" in response
    finally:
        connection.close()


def test_clarification_replaces_draft_and_preserves_both_source_events(tmp_path) -> None:
    database = tmp_path / "planning-clarification-update.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    initial = _message(connection, text="我想预约看牙", key="clarify-initial", now=now)
    connection.execute("BEGIN IMMEDIATE")
    save_candidate(
        connection,
        candidate=_candidate(starts_at=None, location=None, duration_minutes=None,
                             reminder_before_minutes=None,
                             clarification_question="你想约在什么时候？"),
        conversation_id="primary",
        source_event_id=initial.event_id,
        now=now,
    )
    connection.commit()
    connection.execute("UPDATE events SET status='done' WHERE id=?", (initial.event_id,))
    clarification = _message(
        connection, text="周五下午三点", key="clarify-time", now=now + timedelta(minutes=1)
    )
    connection.close()

    provider = _ScheduleProvider(_candidate(starts_at="2026-12-04T15:00:00+08:00").model_dump(mode="json"))
    assert asyncio.run(ChatWorker(database, FakeClock(now + timedelta(minutes=1)), provider).run_once())
    connection = open_database(database)
    try:
        rows = list(connection.execute(
            "SELECT source_event_id,evidence_event_ids_json,status FROM life_planning_proposals "
            "ORDER BY created_at,id"
        ))
        assert rows[0]["status"] == "replaced"
        assert rows[1]["status"] == "pending"
        assert rows[1]["source_event_id"] == clarification.event_id
        assert json.loads(rows[1]["evidence_event_ids_json"]) == [
            initial.event_id, clarification.event_id
        ]
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0
    finally:
        connection.close()


def test_hypothetical_candidate_null_and_invalid_json_never_claim_a_saved_schedule(tmp_path) -> None:
    database = tmp_path / "planning-no-false-save.db"
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    connection = _database(database)
    hypothetical = _message(
        connection,
        text="如果我明天去看牙，到时候再安排就好",
        key="planning-hypothetical",
        now=now,
    )
    malformed = _message(
        connection,
        text="明天下午三点去看牙，帮我记一下",
        key="planning-malformed-json",
        now=now + timedelta(minutes=1),
    )
    connection.close()

    null_provider = _ScheduleProvider(None)
    assert asyncio.run(ChatWorker(database, FakeClock(now), null_provider).run_once())

    class _MalformedProvider(_ScheduleProvider):
        async def generate(self, _request):
            self.calls += 1
            return ModelResult(
                text="我已经帮你加入日程。",
                provider=self.provider,
                model=self.model_id,
                status="ok",
                usage={},
            )

    malformed_provider = _MalformedProvider(None)
    assert asyncio.run(
        ChatWorker(database, FakeClock(now + timedelta(minutes=1)), malformed_provider).run_once()
    )
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM life_planning_proposals").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM planned_life_items").fetchone()[0] == 0
        hypothetical_reply = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND role='assistant'",
            (hypothetical.event_id,),
        ).fetchone()[0]
        malformed_reply = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND role='assistant'",
            (malformed.event_id,),
        ).fetchone()[0]
        assert "加入日程" not in hypothetical_reply
        assert "没有加入日程" in malformed_reply
    finally:
        connection.close()
