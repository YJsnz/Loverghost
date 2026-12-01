from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.autonomy.conversation_followup import (
    CATEGORY,
    _message_for_stage,
    prepare_due_followups,
    schedule_after_delivered_question,
)
from app.autonomy.intentions import deliver_pending_wechat_outbox
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.channels.base import DeliveryResult, OutboundMessage
from app.channels.weixin import OWNER_CONVERSATION_ID
from app.chat.store import enqueue_message
from app.settings import load_settings
from app.storage.db import SCHEMA_VERSION, migrate, open_database


NOW = datetime(2026, 11, 30, 9, tzinfo=timezone.utc)


def _settings():
    base = load_settings()
    return base.model_copy(
        update={
            "identity": base.identity.model_copy(update={"timezone": "Asia/Hong_Kong"}),
            "autonomy": base.autonomy.model_copy(
                update={
                    "enabled": True,
                    "allowed_categories": [CATEGORY],
                    "max_nonessential_messages_daily": 2,
                    "min_message_interval_minutes": 120,
                    "quiet_start": "22:30",
                    "quiet_end": "08:00",
                }
            ),
            "channels": base.channels.model_copy(
                update={"wechat_enabled": True, "wechat_proactive_enabled": True}
            ),
        }
    )


def _database(path, *, settings=None):
    connection = open_database(path)
    migrate(connection)
    if settings is not None:
        snapshot = get_autonomy_profile(connection, settings=settings)
        profile = AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=[CATEGORY],
            max_nonessential_messages_daily=2,
            minimum_interval_minutes=120,
            quiet_start="22:30",
            quiet_end="08:00",
            wechat_proactive_enabled=True,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=snapshot.revision,
                ceiling_fingerprint=snapshot.ceiling_fingerprint,
                profile=profile,
            ),
            settings=settings,
            now=NOW,
        )
    return connection


def _delivered_reply(connection, *, now: datetime, text: str = "你今天过得怎么样？") -> str:
    inbound = enqueue_message(
        connection,
        conversation_id=OWNER_CONVERSATION_ID,
        text="我今天在整理资料。",
        idempotency_key=f"inbound-{uuid4()}",
        now=now - timedelta(minutes=1),
        source="personal_wechat",
        channel="personal_wechat",
        sender_ref="owner",
    )
    message_id = str(uuid4())
    connection.execute(
        "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,created_at,delivery_status) "
        "VALUES (?,?,?,'assistant','personal_wechat',?,?,'sent')",
        (
            message_id,
            inbound.event_id,
            OWNER_CONVERSATION_ID,
            text,
            now.isoformat(timespec="microseconds"),
        ),
    )
    return message_id


def _profile(connection, settings):
    return get_autonomy_profile(connection, settings=settings)


class FakeWeChat:
    def __init__(self, status: str = "sent") -> None:
        self.status = status
        self.sent: list[OutboundMessage] = []

    async def send_proactive(self, message: OutboundMessage, _idempotency_key: str):
        self.sent.append(message)
        return DeliveryResult(status=self.status, mode="mock")


def test_only_authorized_delivered_personal_question_schedules_once(tmp_path) -> None:
    database = tmp_path / "conversation-followup.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=settings
        ) is True
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=settings
        ) is False
        row = connection.execute(
            "SELECT stage,due_at,expires_at,status FROM conversation_followups WHERE source_message_id=?",
            (message_id,),
        ).fetchone()
        assert tuple(row) == (
            1,
            (NOW + timedelta(hours=3)).isoformat(timespec="microseconds"),
            (NOW + timedelta(hours=15)).isoformat(timespec="microseconds"),
            "scheduled",
        )

        plain_message = _delivered_reply(connection, now=NOW, text="好，那先这样。")
        assert schedule_after_delivered_question(
            connection, message_id=plain_message, now=NOW, settings=settings
        ) is False
        assert connection.execute(
            "SELECT COUNT(*) FROM conversation_followups WHERE source_message_id=?",
            (plain_message,),
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_due_followup_waits_for_local_quiet_hours_then_enqueues_idempotently(tmp_path) -> None:
    database = tmp_path / "quiet-hours.db"
    settings = _settings()
    quiet_start = datetime(2026, 11, 30, 20, tzinfo=timezone.utc)
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=quiet_start)
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=quiet_start, settings=settings
        ) is True
        due = quiet_start + timedelta(hours=3)  # 07:00 in Asia/Hong_Kong.
        assert prepare_due_followups(connection, now=due, settings=settings) == 0
        assert connection.execute(
            "SELECT status FROM conversation_followups WHERE source_message_id=? AND stage=1",
            (message_id,),
        ).fetchone()[0] == "scheduled"

        after_quiet = due + timedelta(hours=1)
        assert prepare_due_followups(connection, now=after_quiet, settings=settings) == 1
        assert prepare_due_followups(connection, now=after_quiet, settings=settings) == 0
        row = connection.execute(
            "SELECT f.status,o.status,o.channel,o.target_ref,o.payload_json "
            "FROM conversation_followups f JOIN outbox o ON o.id=f.outbox_id "
            "WHERE f.source_message_id=? AND f.stage=1",
            (message_id,),
        ).fetchone()
        assert tuple(row[:4]) == ("queued", "pending", "personal_wechat", "owner")
        assert json.loads(row["payload_json"])["category"] == CATEGORY
    finally:
        connection.close()


def test_second_stage_starts_only_after_first_delivery_and_is_cancelled_on_reply(tmp_path) -> None:
    database = tmp_path / "two-stage.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=settings
        )
        first_due = NOW + timedelta(hours=3)
        assert prepare_due_followups(connection, now=first_due, settings=settings) == 1
        adapter = FakeWeChat()
        snapshot = _profile(connection, settings)
        sent = asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=first_due,
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=(CATEGORY,),
                timezone_name=settings.identity.timezone,
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=2,
                minimum_interval_minutes=120,
                budget_available_micro=1_000_000,
                expected_profile_revision=snapshot.revision,
            )
        )
        assert sent == 1
        assert len(adapter.sent) == 1
        second = connection.execute(
            "SELECT stage,due_at,status FROM conversation_followups WHERE source_message_id=? AND stage=2",
            (message_id,),
        ).fetchone()
        assert second["stage"] == 2
        assert second["due_at"] == (first_due + timedelta(hours=4)).isoformat(
            timespec="microseconds"
        )
        assert second["status"] == "scheduled"

        reply_time = first_due + timedelta(hours=2)
        enqueue_message(
            connection,
            conversation_id=OWNER_CONVERSATION_ID,
            text="刚刚在开会，现在有空了。",
            idempotency_key="reply-to-followup",
            now=reply_time,
            source="personal_wechat",
            channel="personal_wechat",
            sender_ref="owner",
        )
        assert tuple(
            connection.execute(
                "SELECT status,cancel_reason FROM conversation_followups WHERE source_message_id=? AND stage=2",
                (message_id,),
            ).fetchone()
        ) == ("cancelled", "user_replied")
    finally:
        connection.close()


def test_user_reply_cancels_a_queued_first_followup_before_any_tick_can_send(tmp_path) -> None:
    database = tmp_path / "cancel-queued.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=settings
        )
        due = NOW + timedelta(hours=3)
        assert prepare_due_followups(connection, now=due, settings=settings) == 1
        outbox_id = connection.execute(
            "SELECT outbox_id FROM conversation_followups WHERE source_message_id=? AND stage=1",
            (message_id,),
        ).fetchone()[0]
        enqueue_message(
            connection,
            conversation_id=OWNER_CONVERSATION_ID,
            text="我刚刚正好想回你。",
            idempotency_key="cancel-followup-before-send",
            now=due + timedelta(minutes=1),
            source="personal_wechat",
            channel="personal_wechat",
            sender_ref="owner",
        )
        assert connection.execute(
            "SELECT status FROM conversation_followups WHERE source_message_id=? AND stage=1",
            (message_id,),
        ).fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM outbox WHERE id=?", (outbox_id,)).fetchone()[0] == "cancelled"
        assert prepare_due_followups(connection, now=due + timedelta(minutes=2), settings=settings) == 0
    finally:
        connection.close()


def test_unconfigured_profile_never_schedules_followup(tmp_path) -> None:
    database = tmp_path / "disabled.db"
    connection = _database(database)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=_settings()
        ) is False
        assert connection.execute("SELECT COUNT(*) FROM conversation_followups").fetchone()[0] == 0
    finally:
        connection.close()


def test_expired_followup_is_closed_without_creating_an_outbox_message(tmp_path) -> None:
    database = tmp_path / "expired-followup.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=NOW, settings=settings
        ) is True
        expiry = NOW + timedelta(hours=15)
        assert prepare_due_followups(connection, now=expiry, settings=settings) == 0
        assert connection.execute(
            "SELECT status,cancel_reason FROM conversation_followups WHERE source_message_id=?",
            (message_id,),
        ).fetchone()[:] == ("expired", "followup_expired")
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_dst_transition_keeps_followup_delay_as_three_elapsed_hours(tmp_path) -> None:
    database = tmp_path / "dst-followup.db"
    settings = _settings().model_copy(
        update={"identity": _settings().identity.model_copy(update={"timezone": "America/New_York"})}
    )
    before_spring_forward = datetime(2026, 3, 8, 6, 30, tzinfo=timezone.utc)
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=before_spring_forward)
        assert schedule_after_delivered_question(
            connection, message_id=message_id, now=before_spring_forward, settings=settings
        ) is True
        due = connection.execute(
            "SELECT due_at FROM conversation_followups WHERE source_message_id=?",
            (message_id,),
        ).fetchone()[0]
        assert datetime.fromisoformat(due) == before_spring_forward + timedelta(hours=3)
        assert datetime.fromisoformat(due).astimezone(ZoneInfo("America/New_York")).hour == 5
    finally:
        connection.close()


def test_second_followup_is_playful_without_reading_silence_as_rejection() -> None:
    text = _message_for_stage(2)
    assert "探头" in text
    assert "不连着敲门" in text
    assert "忙" not in text
    assert "不喜欢" not in text


def test_v26_database_migrates_followup_storage(tmp_path) -> None:
    connection = open_database(tmp_path / "followup-migration.db")
    try:
        migrate(connection, target_version=26)
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversation_followups'"
        ).fetchone() is None
        assert migrate(connection) is True
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == SCHEMA_VERSION
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversation_followups'"
        ).fetchone() is not None
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        connection.close()


def test_wechat_rejection_marks_followup_failed_and_never_blindly_retries(tmp_path) -> None:
    database = tmp_path / "followup-context-rejected.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        schedule_after_delivered_question(connection, message_id=message_id, now=NOW, settings=settings)
        due = NOW + timedelta(hours=3)
        assert prepare_due_followups(connection, now=due, settings=settings) == 1

        class UnavailableContextWeChat(FakeWeChat):
            async def send_proactive(self, message: OutboundMessage, _idempotency_key: str):
                self.sent.append(message)
                return DeliveryResult(
                    status="failed",
                    mode="mock",
                    error_code="weixin_proactive_context_unavailable",
                )

        adapter = UnavailableContextWeChat()
        snapshot = _profile(connection, settings)
        assert asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=due,
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=(CATEGORY,),
                timezone_name=settings.identity.timezone,
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=2,
                minimum_interval_minutes=120,
                budget_available_micro=1_000_000,
                expected_profile_revision=snapshot.revision,
            )
        ) == 0
        assert len(adapter.sent) == 1
        assert connection.execute(
            "SELECT status FROM conversation_followups WHERE source_message_id=? AND stage=1",
            (message_id,),
        ).fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
        assert connection.execute("SELECT delivery_status FROM messages WHERE channel='personal_wechat' AND role='assistant' "
                                  "AND created_at>? ORDER BY created_at DESC LIMIT 1",
                                  (due.isoformat(),)).fetchone()[0] == "failed"
        assert connection.execute(
            "SELECT COUNT(*) FROM conversation_followups WHERE source_message_id=? AND stage=2",
            (message_id,),
        ).fetchone()[0] == 0

        assert asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=due + timedelta(hours=1),
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=(CATEGORY,),
                timezone_name=settings.identity.timezone,
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=2,
                minimum_interval_minutes=120,
                budget_available_micro=1_000_000,
                expected_profile_revision=snapshot.revision,
            )
        ) == 0
        assert len(adapter.sent) == 1
    finally:
        connection.close()


def test_personal_permission_withdrawal_cancels_followup_and_queued_outbox(tmp_path) -> None:
    database = tmp_path / "followup-permission-revoked.db"
    settings = _settings()
    connection = _database(database, settings=settings)
    try:
        message_id = _delivered_reply(connection, now=NOW)
        schedule_after_delivered_question(connection, message_id=message_id, now=NOW, settings=settings)
        due = NOW + timedelta(hours=3)
        assert prepare_due_followups(connection, now=due, settings=settings) == 1
        snapshot = _profile(connection, settings)
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=snapshot.revision,
                ceiling_fingerprint=snapshot.ceiling_fingerprint,
                profile=snapshot.profile.model_copy(
                    update={"allowed_categories": [], "wechat_proactive_enabled": False}
                ),
            ),
            settings=settings,
            now=due + timedelta(minutes=1),
        )
        assert connection.execute(
            "SELECT status,cancel_reason FROM conversation_followups WHERE source_message_id=? AND stage=1",
            (message_id,),
        ).fetchone()[:] == ("cancelled", "authorization_withdrawn")
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM actions").fetchone()[0] == "cancelled"
    finally:
        connection.close()
