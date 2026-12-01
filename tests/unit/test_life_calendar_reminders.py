from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from app.autonomy.intentions import deliver_pending_wechat_outbox
from app.channels.base import DeliveryResult
from app.chat.store import enqueue_message
from app.life_planning.schemas import PlanningCandidate
from app.life_planning.service import resolve_pending_command, save_candidate
from app.life_planning.reminders import prepare_due_calendar_reminders
from app.storage.db import migrate, open_database


NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def _confirmed_reminder(connection, *, starts_at: str, now: datetime = NOW) -> str:
    source = enqueue_message(
        connection,
        conversation_id="primary",
        text="帮我安排这件事",
        idempotency_key=f"reminder-source-{starts_at}",
        now=now,
        source="personal_wechat",
        channel="personal_wechat",
        sender_ref="owner",
    )
    candidate = PlanningCandidate.model_validate(
        {
            "entry_type": "appointment",
            "title": "去看牙",
            "starts_at": starts_at,
            "due_at": None,
            "timezone_name": "Asia/Hong_Kong",
            "location": "九龙",
            "duration_minutes": 60,
            "reminder_before_minutes": 30,
            "time_unspecified": False,
            "clarification_question": None,
        }
    )
    connection.execute("BEGIN IMMEDIATE")
    proposal_id, created = save_candidate(
        connection,
        candidate=candidate,
        conversation_id="primary",
        source_event_id=source.event_id,
        now=now,
    )
    connection.commit()
    assert created
    confirmation = enqueue_message(
        connection,
        conversation_id="primary",
        text="确认",
        idempotency_key=f"reminder-confirm-{starts_at}",
        now=now + timedelta(minutes=1),
        source="personal_wechat",
        channel="personal_wechat",
        sender_ref="owner",
    )
    result = resolve_pending_command(
        connection,
        conversation_id="primary",
        message_text="确认",
        user_event_id=confirmation.event_id,
        now=now + timedelta(minutes=1),
    )
    assert result and result.status == "confirmed"
    return connection.execute(
        "SELECT id FROM planned_life_items WHERE proposal_id=?", (proposal_id,)
    ).fetchone()["id"]


class FakeWeChat:
    def __init__(self) -> None:
        self.sent = []

    async def send_proactive(self, message, _idempotency_key):
        self.sent.append(message)
        return DeliveryResult(status="sent", mode="mock")


def test_reminder_waits_for_all_gates_then_queues_and_sends_once(tmp_path) -> None:
    connection = open_database(tmp_path / "calendar-reminder.db")
    migrate(connection)
    try:
        item_id = _confirmed_reminder(
            connection,
            starts_at="2026-12-02T22:00:00+08:00",
        )
        connection.close()
        connection = open_database(tmp_path / "calendar-reminder.db")
        due_at = NOW + timedelta(hours=25, minutes=30)
        common = {
            "timezone_name": "Asia/Hong_Kong",
            "quiet_start": "22:30",
            "quiet_end": "08:00",
            "max_messages_daily": 3,
            "minimum_interval_minutes": 0,
        }
        assert prepare_due_calendar_reminders(
            connection,
            now=due_at,
            autonomy_enabled=False,
            allowed_categories=("calendar_reminder",),
            wechat_proactive_enabled=True,
            **common,
        ) == 0
        assert prepare_due_calendar_reminders(
            connection,
            now=due_at,
            autonomy_enabled=True,
            allowed_categories=(),
            wechat_proactive_enabled=True,
            **common,
        ) == 0
        assert connection.execute(
            "SELECT status FROM life_calendar_reminders WHERE planned_item_id=?", (item_id,)
        ).fetchone()[0] == "scheduled"

        sent_at = due_at + timedelta(minutes=1)
        assert prepare_due_calendar_reminders(
            connection,
            now=sent_at,
            autonomy_enabled=True,
            allowed_categories=("calendar_reminder",),
            wechat_proactive_enabled=True,
            **common,
        ) == 1
        assert prepare_due_calendar_reminders(
            connection,
            now=sent_at + timedelta(seconds=1),
            autonomy_enabled=True,
            allowed_categories=("calendar_reminder",),
            wechat_proactive_enabled=True,
            **common,
        ) == 0
        outbox = connection.execute(
            "SELECT id,channel,target_ref,payload_json,status FROM outbox"
        ).fetchone()
        assert outbox["channel"] == "personal_wechat"
        assert outbox["target_ref"] == "owner"
        assert outbox["status"] == "pending"
        payload = json.loads(outbox["payload_json"])
        assert payload["category"] == "calendar_reminder"
        assert "去看牙" in payload["text"] and "九龙" in payload["text"]

        adapter = FakeWeChat()
        delivered = asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=sent_at,
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=("calendar_reminder",),
                timezone_name="Asia/Hong_Kong",
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=3,
                minimum_interval_minutes=0,
                budget_available_micro=0,
            )
        )
        assert delivered == 1
        assert len(adapter.sent) == 1
        assert connection.execute(
            "SELECT status FROM outbox WHERE id=?", (outbox["id"],)
        ).fetchone()[0] == "sent"
        assert prepare_due_calendar_reminders(
            connection,
            now=sent_at + timedelta(minutes=1),
            autonomy_enabled=True,
            allowed_categories=("calendar_reminder",),
            wechat_proactive_enabled=True,
            **common,
        ) == 0
        assert connection.execute(
            "SELECT status FROM life_calendar_reminders WHERE planned_item_id=?", (item_id,)
        ).fetchone()[0] == "sent"
    finally:
        connection.close()


def test_cancelled_calendar_item_withdraws_queued_reminder(tmp_path) -> None:
    connection = open_database(tmp_path / "calendar-reminder-cancel.db")
    migrate(connection)
    try:
        item_id = _confirmed_reminder(
            connection,
            starts_at="2026-12-02T22:00:00+08:00",
        )
        now = NOW + timedelta(hours=25, minutes=30)
        policy = {
            "autonomy_enabled": True,
            "allowed_categories": ("calendar_reminder",),
            "wechat_proactive_enabled": True,
            "timezone_name": "Asia/Hong_Kong",
            "quiet_start": "22:30",
            "quiet_end": "08:00",
            "max_messages_daily": 3,
            "minimum_interval_minutes": 0,
        }
        assert prepare_due_calendar_reminders(connection, now=now, **policy) == 1
        connection.execute(
            "UPDATE planned_life_items SET status='cancelled',revision=revision+1 WHERE id=?",
            (item_id,),
        )
        assert prepare_due_calendar_reminders(
            connection,
            now=now + timedelta(minutes=1),
            **policy,
        ) == 0
        assert connection.execute(
            "SELECT status FROM life_calendar_reminders WHERE planned_item_id=?", (item_id,)
        ).fetchone()[0] == "cancelled"
        outbox = connection.execute("SELECT status FROM outbox").fetchone()
        assert outbox[0] == "cancelled"
        adapter = FakeWeChat()
        delivered = asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=now + timedelta(minutes=1),
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=("calendar_reminder",),
                timezone_name="Asia/Hong_Kong",
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=3,
                minimum_interval_minutes=0,
                budget_available_micro=0,
            )
        )
        assert delivered == 0
        assert adapter.sent == []
    finally:
        connection.close()


def test_reminder_respects_quiet_hours_and_expires_without_stale_send(tmp_path) -> None:
    connection = open_database(tmp_path / "calendar-reminder-policy.db")
    migrate(connection)
    try:
        item_id = _confirmed_reminder(
            connection,
            starts_at="2026-12-02T07:30:00+08:00",
        )
        due_at = datetime(2026, 12, 1, 23, 0, tzinfo=timezone.utc)
        common = {
            "autonomy_enabled": True,
            "allowed_categories": ("calendar_reminder",),
            "wechat_proactive_enabled": True,
            "timezone_name": "Asia/Hong_Kong",
            "quiet_start": "22:30",
            "quiet_end": "08:00",
            "max_messages_daily": 1,
            "minimum_interval_minutes": 120,
        }
        assert prepare_due_calendar_reminders(connection, now=due_at, **common) == 0
        assert prepare_due_calendar_reminders(
            connection,
            now=datetime(2026, 12, 1, 23, 35, tzinfo=timezone.utc),
            **common,
        ) == 0
        assert connection.execute(
            "SELECT status FROM life_calendar_reminders WHERE planned_item_id=?", (item_id,)
        ).fetchone()[0] == "scheduled"
        assert prepare_due_calendar_reminders(
            connection,
            now=datetime(2026, 12, 2, 0, 5, tzinfo=timezone.utc),
            **common,
        ) == 0
        assert connection.execute(
            "SELECT status FROM life_calendar_reminders WHERE planned_item_id=?", (item_id,)
        ).fetchone()[0] == "expired"
    finally:
        connection.close()
