from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.preferences import (
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.clock import FakeClock
from app.providers.deepseek import DeepSeekCallError
from app.cognition.web_search import SearchHit
from app.cognition.weekly_digest import (
    WeeklyDigestConfig,
    WeeklyDigestConfigUpdate,
    WeeklyDigestWorker,
    get_weekly_digest_snapshot,
    update_weekly_digest_config,
)
from app.growth import sources
from app.growth.sources import delete_public_source
from app.growth.web_read import ReadResult
from app.main import create_app
from app.providers.base import ModelResult
from app.settings import load_settings
from app.storage.db import migrate, open_database


NOW = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)  # Monday 10:00 in Hong Kong
PASSWORD = "合成周报验收口令-不用真实数据-123"


class FakeSearch:
    def __init__(self, hits: list[SearchHit] | None = None) -> None:
        self.hits = hits or [
            SearchHit("机器人进展甲", "https://research.example/a"),
            SearchHit("机器人进展甲（重复追踪链接）", "https://research.example/a?utm_source=feed"),
            SearchHit("具身智能进展乙", "https://research.example/b"),
            SearchHit("旧资料丙", "https://research.example/c"),
        ]
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, *, max_results: int) -> list[SearchHit]:
        self.calls.append((query, max_results))
        return self.hits


class FakeProvider:
    provider = "deepseek"
    model_id = "deepseek-flash-test"
    price_version = "test-price-v1"

    def __init__(self, *, unknown_evidence: bool = False, uncertain: bool = False) -> None:
        self.calls = []
        self.unknown_evidence = unknown_evidence
        self.uncertain = uncertain

    def estimate_cost_micro(self, input_tokens: int, output_tokens: int) -> int:
        return max(1, input_tokens + output_tokens)

    def cost_for_usage_micro(self, usage: dict[str, int]) -> int:
        return usage["prompt_tokens"] + usage["completion_tokens"]

    async def generate(self, request):
        self.calls.append(request)
        if self.uncertain:
            raise DeepSeekCallError("provider_timeout", uncertain=True)
        payload = json.loads(request.messages[-1].content)
        ids = [item["evidence_id"] for item in payload["sources"]]
        if self.unknown_evidence:
            ids[0] = "evidence-not-provided"
        content = {
            "highlights": [
                {
                    "title": "本周技术进展",
                    "finding": "公开资料介绍了新的机器人操作研究方向。",
                    "evidence_ids": ids[:2],
                }
            ],
            "outlook": "后续可以继续观察方法是否有公开复现。",
        }
        return ModelResult(
            text=json.dumps(content, ensure_ascii=False),
            provider=self.provider,
            model=self.model_id,
            status="ok",
            usage={"prompt_tokens": 100, "completion_tokens": 40},
        )


def _settings(*, auto_send: bool = False, wechat: bool = False):
    base = load_settings()
    return base.model_copy(update={
        "autonomy": base.autonomy.model_copy(update={
            "enabled": True,
            "allowed_categories": ["weekly_digest"],
            "max_nonessential_messages_daily": 3,
            "min_message_interval_minutes": 1,
        }),
        "web_read": base.web_read.model_copy(update={"enabled": True, "max_reads_daily": 10}),
        "web_search": base.web_search.model_copy(update={
            "enabled": True,
            "max_queries_daily": 1,
            "max_queries_monthly": 20,
            "estimated_cost_micro_cny_per_query": 100,
        }),
        "channels": base.channels.model_copy(update={
            "wechat_enabled": wechat,
            "wechat_proactive_enabled": wechat,
        }),
        "budget": base.budget.model_copy(update={
            "daily_micro": 10_000_000,
            "monthly_micro": 10_000_000,
            "background_fraction": 1,
        }),
    })


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
    finally:
        connection.close()


def _enable_user_profile(connection, settings, *, wechat: bool = False) -> None:
    snapshot = get_autonomy_profile(connection, settings=settings)
    profile = snapshot.profile.model_copy(update={
        "autonomy_enabled": True,
        "allowed_categories": ["weekly_digest"],
        "max_nonessential_messages_daily": 3,
        "minimum_interval_minutes": 1,
        "wechat_proactive_enabled": wechat,
        "daily_model_budget_micro": settings.budget.daily_micro,
        "monthly_model_budget_micro": settings.budget.monthly_micro,
    })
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


def _enable_config(connection, settings, *, auto_send: bool = False) -> None:
    revision, _current = 0, None
    config = WeeklyDigestConfig(
        enabled=True,
        auto_send=auto_send,
        topic="机器人、具身智能与人形机器人发展",
        weekday=0,
        local_time="09:00",
        timezone_name="Asia/Hong_Kong",
    )
    update_weekly_digest_config(
        connection,
        update=WeeklyDigestConfigUpdate(revision=revision, config=config),
        now=NOW,
        timezone_name=settings.identity.timezone,
    )


def _worker(tmp_path, monkeypatch, *, auto_send: bool = False, wechat: bool = False,
            unknown_evidence: bool = False):
    database = tmp_path / "weekly-digest.db"
    _database(database)
    settings = _settings(wechat=wechat)
    connection = open_database(database)
    try:
        _enable_user_profile(connection, settings, wechat=wechat)
        _enable_config(connection, settings, auto_send=auto_send)
    finally:
        connection.close()
    published = {
        "https://research.example/a": "2026-12-01",
        "https://research.example/b": "2026-12-06",
        "https://research.example/c": "2026-11-20",
    }

    def fake_read(url, **_limits):
        day = published[url]
        return ReadResult(
            url=url,
            title=f"来源 {url.rsplit('/', 1)[-1]}",
            excerpt=f"{day} 公开研究进展。",
            content_sha256=("a" if url.endswith("/a") else "b" if url.endswith("/b") else "c") * 64,
            published_date=day,
        )

    monkeypatch.setattr(sources, "read_public_url", fake_read)
    search = FakeSearch()
    provider = FakeProvider(unknown_evidence=unknown_evidence)
    worker = WeeklyDigestWorker(
        database, FakeClock(NOW), settings, provider, search_provider=search
    )
    return database, settings, worker, search, provider


def test_weekly_digest_uses_local_week_verified_sources_and_is_idempotent(tmp_path, monkeypatch) -> None:
    database, settings, worker, search, provider = _worker(tmp_path, monkeypatch)

    assert asyncio.run(worker.run_due_once()) == "ready"
    assert asyncio.run(worker.run_due_once()) == "ready"
    assert len(search.calls) == 1
    assert len(provider.calls) == 1
    query = search.calls[0][0]
    assert "2026-11-30" in query and "2026-12-06" in query
    request_payload = json.loads(provider.calls[0].messages[-1].content)
    assert len(request_payload["sources"]) == 2
    assert {item["published_date"] for item in request_payload["sources"]} == {
        "2026-12-01", "2026-12-06"
    }
    assert all("2026-11-20" not in item["excerpt"] for item in request_payload["sources"])

    connection = open_database(database)
    try:
        snapshot = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone)
        report = snapshot.reports[0]
        assert (report.period_start, report.period_end) == ("2026-11-30", "2026-12-07")
        assert report.status == "ready"
        assert report.delivery_status == "not_requested"
        assert len(report.sources) == 2
        assert "机器人与具身智能周报" in report.report_text
        assert connection.execute("SELECT COUNT(*) FROM weekly_digest_runs").fetchone()[0] == 1
    finally:
        connection.close()


def test_weekly_digest_does_not_generate_or_send_with_unknown_model_evidence(tmp_path, monkeypatch) -> None:
    database, settings, worker, search, provider = _worker(
        tmp_path, monkeypatch, auto_send=True, wechat=True, unknown_evidence=True
    )
    result = asyncio.run(worker.run_due_once())
    check = open_database(database)
    try:
        error_code = get_weekly_digest_snapshot(check, timezone_name=settings.identity.timezone).reports[0].error_code
    finally:
        check.close()
    assert result == "failed", error_code
    assert len(search.calls) == 1
    assert len(provider.calls) == 1
    connection = open_database(database)
    try:
        snapshot = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone)
        assert snapshot.reports[0].status == "failed"
        assert snapshot.reports[0].report_text is None
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_uncertain_model_result_is_not_retried_and_budget_is_reserved(tmp_path, monkeypatch) -> None:
    database, settings, worker, search, _provider = _worker(tmp_path, monkeypatch)
    provider = FakeProvider(uncertain=True)
    worker.provider = provider
    assert asyncio.run(worker.run_due_once()) == "unknown"
    assert asyncio.run(worker.run_due_once()) == "unknown"
    assert len(search.calls) == 1
    assert len(provider.calls) == 1
    connection = open_database(database)
    try:
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert report.status == "unknown"
        assert report.error_code == "provider_timeout"
        model_call = connection.execute(
            "SELECT status FROM model_calls WHERE purpose='weekly_digest'"
        ).fetchone()
        assert model_call["status"] == "uncertain"
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_rejects_unsafe_search_urls_before_reading(tmp_path, monkeypatch) -> None:
    database, settings, worker, search, provider = _worker(tmp_path, monkeypatch)
    search.hits = [
        SearchHit("本地地址", "http://127.0.0.1/private"),
        SearchHit("带账号的地址", "https://user:secret@research.example/secret"),
    ]
    assert asyncio.run(worker.run_due_once()) == "blocked"
    assert len(search.calls) == 1
    assert provider.calls == []
    connection = open_database(database)
    try:
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert report.error_code == "web_search_no_safe_results"
        assert connection.execute("SELECT COUNT(*) FROM public_sources").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_auto_send_queues_only_owner_category_outbox(tmp_path, monkeypatch) -> None:
    database, settings, worker, _search, _provider = _worker(
        tmp_path, monkeypatch, auto_send=True, wechat=True
    )
    result = asyncio.run(worker.run_due_once())
    check = open_database(database)
    try:
        error_code = get_weekly_digest_snapshot(check, timezone_name=settings.identity.timezone).reports[0].error_code
    finally:
        check.close()
    assert result == "ready", error_code
    connection = open_database(database)
    try:
        row = connection.execute("SELECT channel,target_ref,payload_json,status FROM outbox").fetchone()
        assert row["channel"] == "personal_wechat"
        assert row["target_ref"] == "owner"
        assert row["status"] == "pending"
        payload = json.loads(row["payload_json"])
        assert payload["category"] == "weekly_digest"
        assert payload["weekly_digest_run_id"]
        assert "来源：" in payload["text"]
        snapshot = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone)
        assert snapshot.reports[0].delivery_status == "pending"
    finally:
        connection.close()


def test_weekly_digest_permission_and_search_configuration_default_closed(tmp_path) -> None:
    database = tmp_path / "weekly-defaults.db"
    _database(database)
    settings = load_settings()
    search = FakeSearch()
    provider = FakeProvider()
    worker = WeeklyDigestWorker(database, FakeClock(NOW), settings, provider, search_provider=search)
    assert asyncio.run(worker.run_due_once()) == "disabled"
    assert search.calls == []
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM weekly_digest_runs").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_disabled_permissions_create_no_external_calls(tmp_path) -> None:
    database = tmp_path / "weekly-permission-off.db"
    _database(database)
    settings = load_settings()
    search = FakeSearch()
    worker = WeeklyDigestWorker(database, FakeClock(NOW), settings, FakeProvider(), search_provider=search)
    connection = open_database(database)
    try:
        _enable_config(connection, settings)
    finally:
        connection.close()
    assert asyncio.run(worker.run_due_once()) == "blocked"
    assert search.calls == []
    connection = open_database(database)
    try:
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert report.error_code == "weekly_digest_permission_disabled"
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_zero_budget_blocks_search_before_external_call(tmp_path, monkeypatch) -> None:
    database, settings, worker, search, _provider = _worker(tmp_path, monkeypatch)
    worker.settings.budget = worker.settings.budget.model_copy(update={"daily_micro": 0})
    connection = open_database(database)
    try:
        _enable_user_profile(connection, worker.settings)
    finally:
        connection.close()
    assert asyncio.run(worker.run_due_once()) == "blocked"
    assert search.calls == []
    connection = open_database(database)
    try:
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert report.error_code == "budget_day_exhausted"
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_source_deletion_invalidates_report_and_pending_delivery(tmp_path, monkeypatch) -> None:
    database, settings, worker, _search, _provider = _worker(
        tmp_path, monkeypatch, auto_send=True, wechat=True
    )
    assert asyncio.run(worker.run_due_once()) == "ready"
    connection = open_database(database)
    try:
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        delete_public_source(connection, source_id=report.sources[0].id, now=NOW)
        updated = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert updated.status == "invalidated"
        assert updated.report_text is None
        assert len(updated.sources) == 1
        assert updated.sources[0].id != report.sources[0].id
        assert updated.delivery_status == "cancelled"
        assert connection.execute("SELECT COUNT(*) FROM outbox WHERE status='pending'").fetchone()[0] == 0
    finally:
        connection.close()


def test_weekly_digest_schedule_edit_cancels_pending_old_report(tmp_path, monkeypatch) -> None:
    database, settings, worker, _search, _provider = _worker(
        tmp_path, monkeypatch, auto_send=True, wechat=True
    )
    assert asyncio.run(worker.run_due_once()) == "ready"
    connection = open_database(database)
    try:
        snapshot = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone)
        revised = snapshot.config.model_copy(update={"enabled": False, "auto_send": False})
        revision, _config, cancelled = update_weekly_digest_config(
            connection,
            update=WeeklyDigestConfigUpdate(revision=snapshot.revision, config=revised),
            now=NOW,
            timezone_name=settings.identity.timezone,
        )
        assert revision == 2
        assert cancelled == 1
        report = get_weekly_digest_snapshot(connection, timezone_name=settings.identity.timezone).reports[0]
        assert report.delivery_status == "cancelled"
    finally:
        connection.close()


def test_weekly_digest_config_api_is_authenticated_csrf_protected_and_no_external_side_effect(tmp_path) -> None:
    database = tmp_path / "weekly-api.db"
    _database(database)
    initialize = open_database(database)
    try:
        initialize_admin(initialize, PASSWORD)
    finally:
        initialize.close()
    settings = load_settings()
    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/admin/weekly-digest").status_code == 401
        login = client.post("/v1/auth/login", json={"password": PASSWORD})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        initial = client.get("/v1/admin/weekly-digest")
        assert initial.status_code == 200
        assert initial.json()["config"]["enabled"] is False
        config = {
            **initial.json()["config"],
            "enabled": True,
            "topic": "机器人和具身智能一周动态",
        }
        payload = {"revision": 0, "config": config}
        assert client.put("/v1/admin/weekly-digest", json=payload).status_code == 403
        saved = client.put(
            "/v1/admin/weekly-digest", json=payload, headers={"X-CSRF-Token": csrf}
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["revision"] == 1
        assert saved.json()["config"]["enabled"] is True
        stale = client.put(
            "/v1/admin/weekly-digest", json=payload, headers={"X-CSRF-Token": csrf}
        )
        assert stale.status_code == 409
        assert client.app.state.weekly_digest_worker.search_provider is None
