from __future__ import annotations

from datetime import datetime, timezone
import socket
import ssl

from fastapi.testclient import TestClient

from app.admin.research_readiness import (
    MODEL_HOST,
    SEARCH_HOST,
    SOURCE_HOST,
    build_research_readiness,
    probe_public_https,
)
from app.admin.schemas import ResearchEndpointCheck
from app.auth.admin import initialize_admin
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileLimits,
    AutonomyProfileSnapshot,
)
from app.clock import FakeClock
from app.growth.web_read import PublicReadError
from app.main import create_app
from app.settings import load_settings
from app.storage.db import migrate, open_database


PASSWORD = "合成研究诊断测试密码-123"
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PUBLIC_IP = "93.184.216.34"


def _profile_snapshot(*, enabled: bool) -> AutonomyProfileSnapshot:
    categories = ["cognitive_research"] if enabled else []
    profile = AutonomyProfile(
        autonomy_enabled=enabled,
        allowed_categories=categories,
        max_nonessential_messages_daily=1 if enabled else 0,
        minimum_interval_minutes=120,
        max_research_tasks_daily=1 if enabled else 0,
        daily_model_budget_micro=50_000,
        monthly_model_budget_micro=500_000,
    )
    limits = AutonomyProfileLimits(
        autonomy_ceiling_enabled=True,
        restore_quarantined=False,
        allowed_categories=["cognitive_research"],
        quiet_start="22:30",
        quiet_end="08:00",
        max_research_tasks_daily=1,
        max_nonessential_messages_daily=1,
        minimum_interval_floor=10,
        daily_model_budget_micro=50_000,
        monthly_model_budget_micro=500_000,
        wechat_proactive_available=False,
    )
    return AutonomyProfileSnapshot(
        revision=1,
        ceiling_fingerprint="a" * 64,
        state="configured",
        profile=profile,
        effective=profile,
        limits=limits,
    )


def _enabled_settings():
    settings = load_settings()
    return settings.model_copy(update={
        "model": settings.model.model_copy(update={
            "provider": "deepseek",
            "model_id": "deepseek-flash",
            "prices_verified": True,
            "input_price_micro_cny_per_million_tokens": 140_000,
            "output_price_micro_cny_per_million_tokens": 280_000,
        }),
        "autonomy": settings.autonomy.model_copy(update={
            "enabled": True,
            "allowed_categories": ["cognitive_research"],
        }),
        "learning": settings.learning.model_copy(update={"enabled": True, "max_tasks_daily": 1}),
        "web_read": settings.web_read.model_copy(update={"enabled": True}),
        "web_search": settings.web_search.model_copy(update={"enabled": True}),
        "budget": settings.budget.model_copy(update={"daily_micro": 50_000, "background_fraction": 0.5}),
    })


def test_public_https_probe_pins_public_ip_and_only_connects_tls():
    class FakeConnection:
        connected = False
        closed = False

        def connect(self):
            self.connected = True

        def close(self):
            self.closed = True

    connection = FakeConnection()
    addresses = []
    report = probe_public_https(
        SOURCE_HOST,
        resolver=lambda host: (addresses.append(host) or [PUBLIC_IP]),
        connection_factory=lambda host, address, _timeout: (
            addresses.append((host, address)) or connection
        ),
    )
    assert report.state == "connected"
    assert addresses == [SOURCE_HOST, (SOURCE_HOST, PUBLIC_IP)]
    assert connection.connected and connection.closed


def test_public_https_probe_rejects_private_dns_and_sanitizes_tls_errors():
    connector_calls = []
    rejected = probe_public_https(
        SOURCE_HOST,
        resolver=lambda _host: ["127.0.0.1"],
        connection_factory=lambda *_args: connector_calls.append(True),
    )
    assert rejected.state == "blocked"
    assert rejected.error_code == "non_public_address"
    assert connector_calls == []

    def fail_dns(_host):
        raise PublicReadError("dns_resolution_failed")

    assert probe_public_https(SOURCE_HOST, resolver=fail_dns).error_code == "dns_resolution_failed"

    class BrokenTLS:
        def connect(self):
            raise ssl.SSLError("synthetic detail must not escape")

        def close(self):
            pass

    failed = probe_public_https(
        SOURCE_HOST,
        resolver=lambda _host: [PUBLIC_IP],
        connection_factory=lambda *_args: BrokenTLS(),
    )
    assert failed.state == "blocked"
    assert failed.error_code == "tls_handshake_failed"
    assert "synthetic detail" not in str(failed)


def test_readiness_skips_network_without_keys_and_reports_blockers(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    probed = []
    settings = _enabled_settings()
    report = build_research_readiness(
        settings=settings,
        personal_profile=_profile_snapshot(enabled=True),
        restore_quarantined=False,
        probe=lambda host: (probed.append(host) or ResearchEndpointCheck(state="connected")),
    )
    assert probed == [SOURCE_HOST]
    assert report.model_endpoint.state == "missing_key"
    assert report.search_endpoint.state == "missing_key"
    assert report.source_endpoint.state == "connected"
    assert not report.live_background_research_ready
    assert not report.autonomous_source_discovery_ready
    assert not report.model_api_called and not report.search_api_called and not report.http_request_sent


def test_readiness_does_not_probe_any_host_when_research_permission_is_closed(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-model-key")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-search-key")
    probed = []
    report = build_research_readiness(
        settings=_enabled_settings(),
        personal_profile=_profile_snapshot(enabled=False),
        restore_quarantined=False,
        probe=lambda host: (probed.append(host) or ResearchEndpointCheck(state="connected")),
    )

    assert probed == []
    assert report.model_endpoint.state == "disabled"
    assert report.source_endpoint.state == "disabled"
    assert report.search_endpoint.state == "disabled"
    assert not report.live_background_research_ready
    assert not report.autonomous_source_discovery_ready


def test_readiness_requires_all_gates_and_reports_tls_blockers(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-model-key")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-search-key")
    settings = _enabled_settings()
    probed = []

    ready = build_research_readiness(
        settings=settings,
        personal_profile=_profile_snapshot(enabled=True),
        restore_quarantined=False,
        probe=lambda host: (probed.append(host) or ResearchEndpointCheck(state="connected")),
    )
    assert probed == [MODEL_HOST, SOURCE_HOST, SEARCH_HOST]
    assert ready.live_background_research_ready
    assert ready.autonomous_source_discovery_ready
    assert not ready.model_api_called and not ready.search_api_called and not ready.http_request_sent

    blocked = build_research_readiness(
        settings=settings,
        personal_profile=_profile_snapshot(enabled=True),
        restore_quarantined=False,
        probe=lambda _host: ResearchEndpointCheck(state="blocked", error_code="non_public_address"),
    )
    assert not blocked.live_background_research_ready
    assert not blocked.autonomous_source_discovery_ready
    assert blocked.model_endpoint.error_code == "non_public_address"


def test_admin_readiness_endpoint_requires_csrf_and_has_no_persistent_side_effects(
    tmp_path, monkeypatch,
):
    import app.admin.research_readiness as readiness

    probes = []
    monkeypatch.setattr(
        readiness,
        "probe_public_https",
        lambda host: (probes.append(host) or ResearchEndpointCheck(state="connected")),
    )
    database = tmp_path / "research-readiness.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        assert client.post("/v1/admin/research-readiness/check").status_code == 401
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        assert client.post("/v1/admin/research-readiness/check").status_code == 403

        connection = open_database(database)
        before = {
            table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("model_calls", "tool_runs", "audit_log", "settings")
        }
        connection.close()

        response = client.post(
            "/v1/admin/research-readiness/check",
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 200
        report = response.json()
        assert report["model_endpoint"]["state"] == "mock"
        assert report["source_endpoint"]["state"] == "disabled"
        assert report["search_endpoint"]["state"] == "disabled"
        assert report["model_api_called"] is False
        assert report["search_api_called"] is False
        assert report["http_request_sent"] is False
        assert response.headers["cache-control"] == "no-store"

        connection = open_database(database)
        after = {
            table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in before
        }
        connection.close()
        assert after == before
        assert probes == []
