from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from app.autonomy.intentions import deliver_pending_wechat_outbox
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.autonomy.topic_message import compose_pending_profile_topic_messages
from app.cognition.loop import cognitive_tick
from app.cognition.topics import prepare_explicit_profile_topic_shares
from app.channels.base import DeliveryResult
from app.clock import FakeClock
from app.emotion.continuity import ToneUpdate, get_affective_state, record_source_tone_update
from app.providers.base import ModelResult
from app.providers.deepseek import DeepSeekCallError
from app.settings import Settings, load_settings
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
    def __init__(self, status="sent", error_code=None):
        self.messages = []
        self.status = status
        self.error_code = error_code

    async def send_proactive(self, message, idempotency_key):
        self.messages.append((message, idempotency_key))
        return DeliveryResult(
            status=self.status, mode="mock", provider_message_id="synthetic-id",
            error_code=self.error_code,
        )


class FakeTopicProvider:
    provider = "deepseek"
    model_id = "deepseek-flash"
    price_version = "synthetic"

    def __init__(self, text="你之前提到自主智能体研究，我刚想到一个挺有意思的问题：你最想先验证哪一部分？", cost=1_000, after_generate=None, error=None):
        self.text = text
        self.cost = cost
        self.after_generate = after_generate
        self.error = error
        self.requests = []

    def estimate_cost_micro(self, input_tokens, output_tokens):
        return self.cost

    def cost_for_usage_micro(self, usage):
        return 25

    async def generate(self, request):
        self.requests.append(request)
        if self.after_generate is not None:
            self.after_generate()
        if self.error is not None:
            raise self.error
        return ModelResult(
            text=self.text,
            provider="deepseek",
            model=self.model_id,
            status="ok",
            usage={"prompt_tokens": 100, "completion_tokens": 35},
            provider_request_id="synthetic-request",
        )


def _authorized_settings(connection):
    values = load_settings().model_dump()
    values["autonomy"].update({
        "enabled": True,
        "allowed_categories": ["cognitive_share"],
        "max_nonessential_messages_daily": 1,
        "min_message_interval_minutes": 0,
        "quiet_start": "22:30",
        "quiet_end": "08:00",
    })
    values["channels"].update({"wechat_enabled": True, "wechat_proactive_enabled": True})
    settings = Settings.model_validate(values)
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
    return settings, get_autonomy_profile(connection, settings=settings).revision


def test_confirmed_interest_competes_and_creates_one_owner_message(tmp_path):
    connection = _database(tmp_path / "profile-topic.db")
    try:
        settings, revision = _authorized_settings(connection)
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
        assert payload == {"category": "cognitive_share"}
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "queued"
        connection.execute("BEGIN IMMEDIATE")
        record_source_tone_update(
            connection, source_key="feedback:synthetic-style",
            update=ToneUpdate(tone="warm"), now=NOW,
        )
        connection.commit()
        provider = FakeTopicProvider()
        assert asyncio.run(compose_pending_profile_topic_messages(
            tmp_path / "profile-topic.db",
            provider=provider,
            settings=settings,
            clock=FakeClock(NOW),
            expected_profile_revision=revision,
        )) == 1
        assert provider.requests[0].max_output_tokens == 512
        assert "语气温和亲切" in provider.requests[0].messages[0].content
        payload = json.loads(connection.execute("SELECT payload_json FROM outbox").fetchone()[0])
        assert "自主智能体研究" in payload["text"]
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "generated"
        adapter = FakeAdapter()
        assert _deliver(connection, adapter) == 1
        assert len(adapter.messages) == 1
        assert adapter.messages[0][0].target_ref == "owner"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
        assert connection.execute("SELECT status FROM actions").fetchone()[0] == "sent"
        affect = get_affective_state(connection, now=NOW)
        assert affect.last_tone == "warm"
        assert affect.last_source_key.startswith("outbox:")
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


def test_un_generated_profile_topic_is_never_sent(tmp_path):
    connection = _database(tmp_path / "ungenerated-topic.db")
    try:
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        )
        adapter = FakeAdapter()
        assert _deliver(connection, adapter) == 0
        assert adapter.messages == []
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "pending"
        assert tuple(connection.execute(
            "SELECT status,error_code FROM proactive_message_drafts"
        ).fetchone()) == ("queued", None)
    finally:
        connection.close()


def test_un_generated_profile_topic_is_cancelled_when_category_permission_is_revoked(tmp_path):
    connection = _database(tmp_path / "ungenerated-revoked-topic.db")
    try:
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        )
        adapter = FakeAdapter()
        assert asyncio.run(
            deliver_pending_wechat_outbox(
                connection,
                adapter=adapter,
                now=NOW,
                autonomy_enabled=True,
                channel_enabled=True,
                allowed_categories=(),
                timezone_name="UTC",
                quiet_start="22:30",
                quiet_end="08:00",
                max_messages_daily=1,
                minimum_interval_minutes=120,
                budget_available_micro=1,
            )
        ) == 0
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert adapter.messages == []
    finally:
        connection.close()


def test_unknown_delivery_does_not_update_affective_continuity(tmp_path):
    connection = _database(tmp_path / "unknown-topic-delivery.db")
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        )
        assert asyncio.run(compose_pending_profile_topic_messages(
            tmp_path / "unknown-topic-delivery.db", provider=FakeTopicProvider(),
            settings=settings, clock=FakeClock(NOW), expected_profile_revision=revision,
        )) == 1
        assert _deliver(connection, FakeAdapter(status="unknown")) == 0
        affect = get_affective_state(connection, now=NOW)
        assert affect.revision == 1
        assert affect.last_source_key is None
    finally:
        connection.close()


def test_rejected_delivery_code_is_persisted_as_a_safe_decision_tag(tmp_path):
    connection = _database(tmp_path / "rejected-topic-delivery.db")
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection, now=NOW, enabled=True, allowed_categories=("cognitive_share",),
            channel="personal_wechat", timezone_name="UTC",
        )
        assert asyncio.run(compose_pending_profile_topic_messages(
            tmp_path / "rejected-topic-delivery.db", provider=FakeTopicProvider(),
            settings=settings, clock=FakeClock(NOW), expected_profile_revision=revision,
        )) == 1
        assert _deliver(connection, FakeAdapter(
            status="failed", error_code="weixin_send_rejected_-14"
        )) == 0
        decision = json.loads(connection.execute("SELECT decision_json FROM actions").fetchone()[0])
        assert decision["delivery_error_code"] == "weixin_send_rejected_-14"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
    finally:
        connection.close()


def test_topic_composer_rejects_un_grounded_or_pressuring_output(tmp_path):
    connection = _database(tmp_path / "bad-topic-output.db")
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=("cognitive_share",),
            channel="personal_wechat",
            timezone_name="UTC",
        )
        provider = FakeTopicProvider("你肯定一直在想我吧？")
        assert asyncio.run(compose_pending_profile_topic_messages(
            tmp_path / "bad-topic-output.db", provider=provider, settings=settings,
            clock=FakeClock(NOW), expected_profile_revision=revision,
        )) == 0
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM model_calls").fetchone()[0] == "settled"
    finally:
        connection.close()


def test_topic_composer_stops_before_model_when_budget_cap_is_exceeded(tmp_path):
    connection = _database(tmp_path / "topic-budget-cap.db")
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection, now=NOW, enabled=True, allowed_categories=("cognitive_share",),
            channel="personal_wechat", timezone_name="UTC",
        )
        provider = FakeTopicProvider(cost=50_001)
        assert asyncio.run(compose_pending_profile_topic_messages(
            tmp_path / "topic-budget-cap.db", provider=provider, settings=settings,
            clock=FakeClock(NOW), expected_profile_revision=revision,
        )) == 0
        assert provider.requests == []
        assert connection.execute("SELECT status FROM model_calls").fetchone() is None
        assert connection.execute("SELECT error_code FROM proactive_message_drafts").fetchone()[0] == (
            "topic_message_cost_cap"
        )
    finally:
        connection.close()


def test_incomplete_deepseek_response_settles_usage_without_retry(tmp_path):
    path = tmp_path / "topic-incomplete.db"
    connection = _database(path)
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection, now=NOW, enabled=True, allowed_categories=("cognitive_share",),
            channel="personal_wechat", timezone_name="UTC",
        )
        provider = FakeTopicProvider(error=DeepSeekCallError(
            "provider_output_limit", uncertain=True,
            usage={"prompt_tokens": 120, "completion_tokens": 180},
            provider_request_id="synthetic-incomplete-id",
        ))
        assert asyncio.run(compose_pending_profile_topic_messages(
            path, provider=provider, settings=settings, clock=FakeClock(NOW),
            expected_profile_revision=revision,
        )) == 0
        assert asyncio.run(compose_pending_profile_topic_messages(
            path, provider=provider, settings=settings, clock=FakeClock(NOW),
            expected_profile_revision=revision,
        )) == 0
        assert len(provider.requests) == 1
        call = connection.execute(
            "SELECT status,actual_micro,usage_json,provider_request_id FROM model_calls"
        ).fetchone()
        assert call["status"] == "settled"
        assert call["actual_micro"] == 25
        assert '"cost_micro":25' in call["usage_json"]
        assert call["provider_request_id"] == "synthetic-incomplete-id"
        assert connection.execute("SELECT error_code FROM proactive_message_drafts").fetchone()[0] == (
            "provider_output_limit"
        )
    finally:
        connection.close()


def test_topic_source_revision_change_during_generation_prevents_ready_draft(tmp_path):
    path = tmp_path / "topic-source-race.db"
    connection = _database(path)
    try:
        settings, revision = _authorized_settings(connection)
        _select_topic(connection)
        prepare_explicit_profile_topic_shares(
            connection, now=NOW, enabled=True, allowed_categories=("cognitive_share",),
            channel="personal_wechat", timezone_name="UTC",
        )
        connection.commit()

        def change_source():
            writer = open_database(path)
            writer.execute(
                "UPDATE memories SET revision=revision+1,object_json=? WHERE id='interest-memory'",
                (json.dumps({"topic": "修改后的兴趣"}, ensure_ascii=False),),
            )
            writer.close()

        provider = FakeTopicProvider(after_generate=change_source)
        assert asyncio.run(compose_pending_profile_topic_messages(
            path, provider=provider, settings=settings, clock=FakeClock(NOW),
            expected_profile_revision=revision,
        )) == 0
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "cancelled"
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
            provider=FakeTopicProvider(),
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
