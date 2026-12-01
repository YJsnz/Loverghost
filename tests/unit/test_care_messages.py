from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.autonomy.care_message import CareMessage, compose_pending_care_messages
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.autonomy.worker import AutonomyWorker
from app.channels.base import DeliveryResult
from app.clock import FakeClock
from app.memory.store import utc_text
from app.providers.base import ModelResult
from app.settings import Settings, load_settings
from app.storage.db import migrate, open_database
from app.world import create_world_event


NOW = datetime(2026, 11, 29, 14, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
CATEGORIES = ["world_followup", "intention_reminder"]


def _settings(*, budget_micro: int | None = None) -> Settings:
    base = load_settings()
    values = base.model_dump()
    values["autonomy"].update(
        {
            "enabled": True,
            "allowed_categories": CATEGORIES,
            "quiet_start": "22:30",
            "quiet_end": "08:00",
            "max_nonessential_messages_daily": 1,
            "min_message_interval_minutes": 0,
        }
    )
    values["channels"].update(
        {"wechat_enabled": True, "wechat_proactive_enabled": True}
    )
    values["model"].update(
        {
            "provider": "deepseek",
            "model_id": "deepseek-flash",
            "input_price_micro_cny_per_million_tokens": 2_200_000,
            "output_price_micro_cny_per_million_tokens": 9_000_000,
            "prices_verified": True,
            "max_input_tokens": 6_000,
            "max_output_tokens": 600,
        }
    )
    if budget_micro is not None:
        values["budget"]["daily_micro"] = budget_micro
        values["budget"]["monthly_micro"] = budget_micro
    return Settings.model_validate(values)


def _seed_care_followup(
    path,
    settings: Settings,
    title: str = "持续记忆和主动关心",
    day_offset: int = 1,
) -> str:
    connection = open_database(path)
    try:
        migrate(connection)
        initial = get_autonomy_profile(connection, settings=settings)
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=initial.revision,
                ceiling_fingerprint=initial.ceiling_fingerprint,
                profile=AutonomyProfile(
                    autonomy_enabled=True,
                    allowed_categories=CATEGORIES,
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
        event_day = NOW.date() + timedelta(days=day_offset)
        event = create_world_event(
            connection,
            title=title,
            start_at=event_day.isoformat(),
            end_at=None,
            time_precision="date",
            timezone_name="Asia/Shanghai",
            source_event_id=None,
            idempotency_key="care-event-seed",
            now=NOW,
        )
        evidence = json.loads(connection.execute(
            "SELECT evidence_json FROM world_events WHERE id=?", (event["id"],)
        ).fetchone()[0])
        evidence.append({"kind": "synthetic_test"})
        connection.execute(
            "UPDATE world_events SET evidence_json=? WHERE id=?",
            (json.dumps(evidence, ensure_ascii=False), event["id"]),
        )
        from app.autonomy.motivation import refresh_motivated_intentions

        assert refresh_motivated_intentions(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=tuple(CATEGORIES),
            expected_profile_revision=get_autonomy_profile(connection, settings=settings).revision,
        ) == 1
        intention_id = connection.execute(
            "SELECT id FROM intentions WHERE origin='motivation.care'"
        ).fetchone()[0]
        connection.execute(
            "UPDATE intentions SET next_run_at=? WHERE id=?",
            (utc_text(NOW), intention_id),
        )
        return intention_id
    finally:
        connection.close()


class FakeDeepSeek:
    provider = "deepseek"
    model_id = "deepseek-flash"
    price_version = "test-cny-ceiling"

    def __init__(self, *, output: str | None = None, error=None, on_generate=None):
        self.output = output
        self.error = error
        self.on_generate = on_generate
        self.calls = 0
        self.requests = []

    def estimate_cost_micro(self, input_tokens: int, output_tokens: int) -> int:
        return (input_tokens * 2_200_000 + output_tokens * 9_000_000 + 999_999) // 1_000_000

    def cost_for_usage_micro(self, usage: dict[str, int]) -> int:
        return self.estimate_cost_micro(usage["prompt_tokens"], usage["completion_tokens"])

    async def generate(self, request):
        self.calls += 1
        self.requests.append(request)
        if self.on_generate is not None:
            self.on_generate()
        if self.error is not None:
            raise self.error
        user_data = json.loads(request.messages[1].content)
        text = self.output or (
            f"这是使用合成线索的{user_data['event_title']}测试，不代表真实日程。"
            "你希望我先关注哪类生活安排？"
        )
        return ModelResult(
            text=json.dumps({"text": text}, ensure_ascii=False),
            provider=self.provider,
            model=self.model_id,
            status="ok",
            usage={"prompt_tokens": 310, "completion_tokens": 42},
            provider_request_id="synthetic-deepseek-request",
        )


class FakeOwnerWeChat:
    def __init__(self, stop: asyncio.Event | None = None):
        self.stop = stop
        self.messages = []

    async def send_proactive(self, message, idempotency_key):
        self.messages.append((message, idempotency_key))
        if self.stop:
            self.stop.set()
        return DeliveryResult(status="sent", mode="real", provider_message_id="synthetic-ack")


def _worker(path, settings, provider, adapter, ledger_path=None):
    return AutonomyWorker(
        path,
        FakeClock(NOW),
        enabled=True,
        allowed_categories=tuple(CATEGORIES),
        timezone_name="Asia/Shanghai",
        quiet_start="22:30",
        quiet_end="08:00",
        max_messages_daily=1,
        minimum_interval_minutes=0,
        budget_available_micro=settings.budget.daily_micro,
        notify_threshold=0.45,
        wechat_adapter=adapter,
        wechat_proactive_enabled=True,
        provider=provider,
        model_ledger_db_path=ledger_path,
        settings=settings,
    )


async def _serve_one(worker: AutonomyWorker, stop: asyncio.Event) -> None:
    asyncio.get_running_loop().call_soon(stop.set)
    await worker.serve(stop)


def test_deepseek_care_loop_uses_explicit_event_and_owner_only_outbox(tmp_path) -> None:
    path = tmp_path / "care-loop.db"
    settings = _settings()
    _seed_care_followup(path, settings)
    provider = FakeDeepSeek()
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert len(provider.requests) == 1
    assert provider.requests[0].max_output_tokens == 512
    assert len(adapter.messages) == 1
    message, _key = adapter.messages[0]
    assert message.channel == "personal_wechat"
    assert message.target_ref == "owner"
    assert "持续记忆和主动关心" in message.text
    request_json = provider.requests[0].messages[1].content
    assert json.loads(request_json) == {
        "phase": "before",
        "event_title": "持续记忆和主动关心",
        "event_date": "2026-11-30",
        "event_status": "planned",
        "test_record": True,
    }

    connection = open_database(path)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "generated"
        ledger = connection.execute(
            "SELECT status,actual_micro,purpose FROM model_calls"
        ).fetchone()
        assert ledger["status"] == "settled"
        assert ledger["purpose"] == "autonomy_message"
        assert ledger["actual_micro"] > 0
        assert ledger["actual_micro"] < 50_000
        assert connection.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0
    finally:
        connection.close()


def test_next_day_care_followup_asks_without_assuming_event_outcome(tmp_path) -> None:
    path = tmp_path / "care-after.db"
    settings = _settings()
    _seed_care_followup(path, settings, day_offset=-1)
    provider = FakeDeepSeek()
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert len(provider.requests) == 1
    payload = json.loads(provider.requests[0].messages[1].content)
    assert payload == {
        "phase": "after",
        "event_title": "持续记忆和主动关心",
        "event_date": (NOW.date() - timedelta(days=1)).isoformat(),
        "event_status": "planned",
        "test_record": True,
    }
    prompt = provider.requests[0].messages[0].content
    assert "不确定事情是否发生或结果如何" in prompt
    assert "不因未回复表达担心" in prompt
    assert len(adapter.messages) == 1
    assert "持续记忆和主动关心" in adapter.messages[0][0].text


def test_care_intention_has_distinct_idempotent_before_and_after_phases(tmp_path) -> None:
    from app.autonomy.motivation import refresh_motivated_intentions

    path = tmp_path / "care-phases.db"
    settings = _settings()
    before_id = _seed_care_followup(path, settings)
    connection = open_database(path)
    try:
        profile_revision = get_autonomy_profile(connection, settings=settings).revision
        event_day = NOW.date() + timedelta(days=1)
        next_day_late_morning = datetime.combine(
            event_day + timedelta(days=1), datetime.min.time(), ZoneInfo("Asia/Shanghai")
        ) + timedelta(hours=10, minutes=30)

        assert refresh_motivated_intentions(
            connection, now=NOW, enabled=True, allowed_categories=tuple(CATEGORIES),
            expected_profile_revision=profile_revision,
        ) == 0
        assert refresh_motivated_intentions(
            connection, now=next_day_late_morning, enabled=True,
            allowed_categories=tuple(CATEGORIES), expected_profile_revision=profile_revision,
        ) == 1
        assert refresh_motivated_intentions(
            connection, now=next_day_late_morning, enabled=True,
            allowed_categories=tuple(CATEGORIES), expected_profile_revision=profile_revision,
        ) == 0

        intentions = list(connection.execute(
            "SELECT id,scope_json FROM intentions WHERE origin='motivation.care' ORDER BY id"
        ))
        by_phase = {json.loads(row["scope_json"]).get("phase"): row["id"] for row in intentions}
        assert by_phase["before"] == before_id
        assert by_phase["after"] != before_id
        assert len(intentions) == 2
    finally:
        connection.close()


def test_ongoing_event_does_not_create_after_event_checkin() -> None:
    from app.autonomy.motivation import _care_followup_schedules

    event = {
        "status": "ongoing",
        "time_precision": "date",
        "start_at": (NOW.date() - timedelta(days=1)).isoformat(),
        "timezone": "Asia/Shanghai",
    }

    assert _care_followup_schedules(event, NOW) == ()


def test_completed_event_cancels_pending_next_day_followup(tmp_path) -> None:
    from app.autonomy.motivation import refresh_motivated_intentions

    path = tmp_path / "care-after-completed.db"
    settings = _settings()
    intention_id = _seed_care_followup(path, settings, day_offset=-1)
    connection = open_database(path)
    try:
        event_id = json.loads(
            connection.execute(
                "SELECT scope_json FROM intentions WHERE id=?", (intention_id,)
            ).fetchone()[0]
        )["world_event_id"]
        connection.execute(
            "UPDATE world_events SET status='completed',revision=revision+1 WHERE id=?",
            (event_id,),
        )
        assert refresh_motivated_intentions(
            connection,
            now=NOW,
            enabled=True,
            allowed_categories=tuple(CATEGORIES),
            expected_profile_revision=get_autonomy_profile(connection, settings=settings).revision,
        ) == 0
        assert connection.execute(
            "SELECT status FROM intentions WHERE id=?", (intention_id,)
        ).fetchone()[0] == "cancelled"
    finally:
        connection.close()


def test_care_message_rejects_guilt_and_unsupported_claims() -> None:
    with pytest.raises(ValidationError):
        CareMessage.model_validate({"text": "你怎么还没理我？我一直在想你。"})
    with pytest.raises(ValidationError):
        CareMessage.model_validate({"text": "你肯定已经完成了吧？"})
    with pytest.raises(ValidationError):
        CareMessage.model_validate({"text": "安排怎么样？准备好了吗？"})


def test_mock_provider_never_creates_an_external_care_message(tmp_path) -> None:
    path = tmp_path / "mock-care.db"
    settings = _settings()
    _seed_care_followup(path, settings)
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)
    worker = _worker(path, settings, provider=None, adapter=adapter)

    asyncio.run(_serve_one(worker, stop))

    assert adapter.messages == []
    connection = open_database(path)
    try:
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
        assert connection.execute("SELECT count(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_interrupted_deepseek_result_is_unknown_and_not_retried(tmp_path) -> None:
    from app.providers.deepseek import DeepSeekCallError

    path = tmp_path / "unknown-care.db"
    settings = _settings()
    _seed_care_followup(path, settings)
    provider = FakeDeepSeek(error=DeepSeekCallError("provider_timeout", uncertain=True))
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)
    worker = _worker(path, settings, provider, adapter)

    asyncio.run(_serve_one(worker, stop))
    asyncio.run(compose_pending_care_messages(
        path,
        provider=provider,
        settings=settings,
        clock=FakeClock(NOW),
        expected_profile_revision=1,
    ))

    assert provider.calls == 1
    assert adapter.messages == []
    connection = open_database(path)
    try:
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "unknown"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM model_calls").fetchone()[0] == "uncertain"
    finally:
        connection.close()


def test_incomplete_deepseek_care_response_settles_reported_usage(tmp_path) -> None:
    from app.providers.deepseek import DeepSeekCallError

    path = tmp_path / "incomplete-care.db"
    settings = _settings()
    _seed_care_followup(path, settings)
    provider = FakeDeepSeek(error=DeepSeekCallError(
        "provider_output_limit", uncertain=True,
        usage={"prompt_tokens": 310, "completion_tokens": 180},
        provider_request_id="synthetic-care-incomplete-id",
    ))
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)
    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))
    assert provider.calls == 1
    assert adapter.messages == []
    connection = open_database(path)
    try:
        call = connection.execute(
            "SELECT status,actual_micro,usage_json,provider_request_id FROM model_calls"
        ).fetchone()
        assert call["status"] == "settled"
        assert call["actual_micro"] == provider.cost_for_usage_micro({
            "prompt_tokens": 310, "completion_tokens": 180,
        })
        assert call["provider_request_id"] == "synthetic-care-incomplete-id"
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "failed"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
    finally:
        connection.close()


def test_sensitive_event_is_not_sent_to_model_or_wechat(tmp_path) -> None:
    path = tmp_path / "sensitive-care.db"
    settings = _settings()
    _seed_care_followup(path, settings, title="医院手术安排")
    provider = FakeDeepSeek()
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert provider.calls == 0
    assert adapter.messages == []
    connection = open_database(path)
    try:
        draft = connection.execute("SELECT status,error_code FROM proactive_message_drafts").fetchone()
        assert tuple(draft) == ("cancelled", "sensitive_event_requires_review")
    finally:
        connection.close()


def test_background_budget_is_checked_before_deepseek_call(tmp_path) -> None:
    path = tmp_path / "budget-care.db"
    settings = _settings(budget_micro=1_000)
    _seed_care_followup(path, settings)
    provider = FakeDeepSeek()
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert provider.calls == 0
    assert adapter.messages == []
    connection = open_database(path)
    try:
        draft = connection.execute("SELECT status,error_code FROM proactive_message_drafts").fetchone()
        assert tuple(draft) == ("failed", "background_budget_exhausted")
        assert connection.execute("SELECT count(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_model_text_without_event_anchor_is_never_delivered(tmp_path) -> None:
    path = tmp_path / "ungrounded-care.db"
    settings = _settings()
    _seed_care_followup(path, settings)
    provider = FakeDeepSeek(output="这是一条合成测试消息；你今天过得怎么样？")
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert provider.calls == 1
    assert adapter.messages == []
    connection = open_database(path)
    try:
        draft = connection.execute("SELECT status,error_code FROM proactive_message_drafts").fetchone()
        assert tuple(draft) == ("failed", "care_message_not_grounded")
        assert connection.execute("SELECT status FROM model_calls").fetchone()[0] == "settled"
        assert connection.execute("SELECT count(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()


def test_permission_withdrawal_while_generating_prevents_send(tmp_path) -> None:
    path = tmp_path / "withdrawn-care.db"
    settings = _settings()
    _seed_care_followup(path, settings)

    def withdraw_permission():
        connection = open_database(path)
        try:
            current = get_autonomy_profile(connection, settings=settings)
            update_autonomy_profile(
                connection,
                update=AutonomyProfileUpdate(
                    revision=current.revision,
                    ceiling_fingerprint=current.ceiling_fingerprint,
                    profile=AutonomyProfile(
                        autonomy_enabled=False,
                        allowed_categories=[],
                        max_nonessential_messages_daily=0,
                        minimum_interval_minutes=0,
                        wechat_proactive_enabled=False,
                    ),
                ),
                settings=settings,
                now=NOW,
            )
        finally:
            connection.close()

    provider = FakeDeepSeek(on_generate=withdraw_permission)
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(_worker(path, settings, provider, adapter), stop))

    assert provider.calls == 1
    assert adapter.messages == []
    connection = open_database(path)
    try:
        assert connection.execute("SELECT status FROM proactive_message_drafts").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM model_calls").fetchone()[0] == "settled"
    finally:
        connection.close()


def test_isolated_care_state_can_write_only_the_model_cost_to_user_ledger(tmp_path) -> None:
    state_path = tmp_path / "isolated-care-state.db"
    ledger_path = tmp_path / "owner-ledger.db"
    settings = _settings()
    _seed_care_followup(state_path, settings)
    connection = open_database(ledger_path)
    try:
        migrate(connection)
    finally:
        connection.close()
    provider = FakeDeepSeek()
    stop = asyncio.Event()
    adapter = FakeOwnerWeChat(stop)

    asyncio.run(_serve_one(
        _worker(state_path, settings, provider, adapter, ledger_path=ledger_path), stop
    ))

    assert provider.calls == 1
    assert len(adapter.messages) == 1
    state = open_database(state_path)
    ledger = open_database(ledger_path)
    try:
        assert state.execute("SELECT count(*) FROM model_calls").fetchone()[0] == 0
        call = ledger.execute("SELECT purpose,status,actual_micro FROM model_calls").fetchone()
        assert tuple(call) == ("autonomy_message", "settled", 1_060)
    finally:
        state.close()
        ledger.close()


def test_config_allows_owner_controlled_care_categories_without_requiring_research_share(monkeypatch) -> None:
    monkeypatch.delenv("LIFEAGENT_AUTONOMY_ENABLED", raising=False)
    monkeypatch.delenv("LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES", raising=False)
    monkeypatch.delenv("LIFEAGENT_WECHAT_ENABLED", raising=False)
    monkeypatch.delenv("LIFEAGENT_WECHAT_PROACTIVE_ENABLED", raising=False)
    disabled = load_settings()
    assert disabled.autonomy.enabled is False
    assert disabled.channels.wechat_proactive_enabled is False

    monkeypatch.setenv("LIFEAGENT_AUTONOMY_ENABLED", "true")
    monkeypatch.setenv("LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES", ",".join(CATEGORIES))
    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "true")
    monkeypatch.setenv("LIFEAGENT_WECHAT_PROACTIVE_ENABLED", "true")
    enabled = load_settings()
    assert enabled.autonomy.enabled is True
    assert enabled.autonomy.allowed_categories == CATEGORIES
    assert enabled.channels.wechat_enabled is True
    assert enabled.channels.wechat_proactive_enabled is True

    with pytest.raises(ValidationError):
        AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=["world_followup"],
            max_nonessential_messages_daily=1,
            minimum_interval_minutes=0,
            wechat_proactive_enabled=True,
        )
