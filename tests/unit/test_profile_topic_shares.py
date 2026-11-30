from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from app.autonomy.intentions import deliver_pending_wechat_outbox
from app.cognition.loop import cognitive_tick
from app.cognition.topics import prepare_explicit_profile_topic_shares
from app.channels.base import DeliveryResult
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)


def _database(path, *, predicate="兴趣", sensitivity="normal", explicit=1, memory_type="profile"):
    connection = open_database(path)
    migrate(connection)
    connection.execute(
        "INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,"
        "status,sensitivity,created_at,updated_at,revision) VALUES "
        "('interest-memory',?,?,?,?,?,1,0.9,'active',?,?,?,1)",
        (
            memory_type,
            "user",
            predicate,
            json.dumps({"topic": "自主智能体研究"}, ensure_ascii=False),
            explicit,
            sensitivity,
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    connection.execute(
        "INSERT INTO cognitive_drives VALUES (1,0.9,0.9,0.1,0.1,0.1,1,?)",
        (NOW.isoformat(),),
    )
    return connection


def _select_topic(connection, *, enabled=True):
    return cognitive_tick(
        connection,
        now=NOW,
        enabled=True,
        topic_share_allowed=enabled,
        timezone_name="UTC",
    )


def _deliver(connection, adapter):
    return asyncio.run(
        deliver_pending_wechat_outbox(
            connection,
            adapter=adapter,
            now=NOW,
            autonomy_enabled=True,
            channel_enabled=True,
            allowed_categories=("cognitive_share",),
            timezone_name="UTC",
            quiet_start="22:30",
            quiet_end="08:00",
            max_messages_daily=1,
            minimum_interval_minutes=120,
            budget_available_micro=1,
        )
    )


class FakeAdapter:
    def __init__(self):
        self.messages = []

    async def send_proactive(self, message, idempotency_key):
        self.messages.append((message, idempotency_key))
        return DeliveryResult(status="sent", mode="mock", provider_message_id="synthetic-id")


def test_confirmed_interest_competes_and_creates_one_owner_message(tmp_path):
    connection = _database(tmp_path / "profile-topic.db")
    try:
        choice = _select_topic(connection)
        assert choice["action"] == "share"
        assert choice["reason_code"] == "explicit_profile_topic_selected"
        assert choice["memory_id"] == "interest-memory"

        assert prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        ) == 1
        assert prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        ) == 0

        payload = json.loads(connection.execute("SELECT payload_json FROM outbox").fetchone()[0])
        assert payload == {
            "category": "cognitive_share",
            "text": "你之前提过「自主智能体研究」，最近对它有什么新想法吗？我挺想听你展开聊聊。",
        }
        adapter = FakeAdapter()
        assert _deliver(connection, adapter) == 1
        assert len(adapter.messages) == 1
        assert adapter.messages[0][0].target_ref == "owner"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
        assert connection.execute("SELECT status FROM actions").fetchone()[0] == "sent"
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("predicate", "sensitivity", "explicit", "memory_type"),
    [
        ("工作地点", "normal", 1, "profile"),
        ("兴趣", "sensitive", 1, "profile"),
        ("兴趣", "normal", 0, "profile"),
        ("兴趣", "normal", 1, "episodic"),
    ],
)
def test_topic_candidates_reject_unconfirmed_or_ineligible_memories(
    tmp_path, predicate, sensitivity, explicit, memory_type
):
    connection = _database(
        tmp_path / "ineligible.db",
        predicate=predicate,
        sensitivity=sensitivity,
        explicit=explicit,
        memory_type=memory_type,
    )
    try:
        choice = _select_topic(connection)
        assert choice["reason_code"] != "explicit_profile_topic_selected"
        assert connection.execute(
            "SELECT count(*) FROM cognitive_decisions "
            "WHERE reason_code='explicit_profile_topic_selected'"
        ).fetchone()[0] == 0
        assert prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        ) == 0
    finally:
        connection.close()


def test_source_revision_change_cancels_topic_before_wechat_send(tmp_path):
    connection = _database(tmp_path / "stale-profile-topic.db")
    try:
        assert _select_topic(connection)["reason_code"] == "explicit_profile_topic_selected"
        assert prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        ) == 1
        connection.execute(
            "UPDATE memories SET revision=revision+1,object_json=? WHERE id='interest-memory'",
            (json.dumps({"topic": "新的兴趣"}, ensure_ascii=False),),
        )

        adapter = FakeAdapter()
        assert _deliver(connection, adapter) == 0
        assert adapter.messages == []
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT reason_code FROM actions").fetchone()[0] == (
            "proactive_topic_source_changed"
        )
    finally:
        connection.close()


def test_profile_topic_requires_explicit_cognitive_share_permission(tmp_path):
    connection = _database(tmp_path / "topic-permission-off.db")
    try:
        _select_topic(connection, enabled=False)
        assert connection.execute(
            "SELECT count(*) FROM cognitive_decisions "
            "WHERE reason_code='explicit_profile_topic_selected'"
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_worker_sends_selected_profile_topic_through_mock_owner_channel(tmp_path):
    from app.autonomy.preferences import (
        AutonomyProfile,
        AutonomyProfileUpdate,
        get_autonomy_profile,
        update_autonomy_profile,
    )
    from app.autonomy.worker import AutonomyWorker
    from app.clock import FakeClock
    from app.settings import Settings, load_settings

    path = tmp_path / "profile-topic-worker.db"
    values = load_settings().model_dump()
    values["autonomy"].update(
        {
            "enabled": True,
            "allowed_categories": ["cognitive_share"],
            "max_nonessential_messages_daily": 1,
            "min_message_interval_minutes": 0,
            "quiet_start": "22:30",
            "quiet_end": "08:00",
        }
    )
    values["channels"].update({"wechat_enabled": True, "wechat_proactive_enabled": True})
    settings = Settings.model_validate(values)
    connection = open_database(path)
    migrate(connection)
    initial = get_autonomy_profile(connection, settings=settings)
    update_autonomy_profile(
        connection,
        update=AutonomyProfileUpdate(
            revision=initial.revision,
            ceiling_fingerprint=initial.ceiling_fingerprint,
            profile=AutonomyProfile(
                autonomy_enabled=True,
                allowed_categories=["cognitive_share"],
                max_nonessential_messages_daily=1,
                minimum_interval_minutes=0,
                quiet_start="22:30",
                quiet_end="08:00",
                wechat_proactive_enabled=True,
                daily_model_budget_micro=settings.budget.daily_micro,
                monthly_model_budget_micro=settings.budget.monthly_micro,
            ),
        ),
        settings=settings,
        now=NOW,
    )
    connection.close()

    connection = open_database(path)
    connection.execute(
        "INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,"
        "status,sensitivity,created_at,updated_at,revision) VALUES "
        "('interest-memory','profile','user','兴趣','{\"topic\":\"自主智能体研究\"}',1,1,0.9,"
        "'active','normal',?,?,1)",
        (NOW.isoformat(), NOW.isoformat()),
    )
    connection.execute(
        "INSERT INTO cognitive_drives VALUES (1,0.9,0.9,0.1,0.1,0.1,1,?)",
        (NOW.isoformat(),),
    )
    connection.close()
    adapter = FakeAdapter()
    stop = asyncio.Event()

    async def run_once():
        asyncio.get_running_loop().call_soon(stop.set)
        await AutonomyWorker(
            path,
            FakeClock(NOW),
            enabled=True,
            allowed_categories=("cognitive_share",),
            timezone_name="UTC",
            quiet_start="22:30",
            quiet_end="08:00",
            max_messages_daily=1,
            minimum_interval_minutes=0,
            budget_available_micro=1,
            wechat_adapter=adapter,
            wechat_proactive_enabled=True,
            share_channel="personal_wechat",
            settings=settings,
        ).serve(stop)

    asyncio.run(run_once())
    assert len(adapter.messages) == 1
    assert "自主智能体研究" in adapter.messages[0][0].text
    connection = open_database(path)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
        assert connection.execute(
            "SELECT reason_code FROM actions WHERE reason_code='explicit_profile_topic'"
        ).fetchone()[0] == "explicit_profile_topic"
    finally:
        connection.close()
