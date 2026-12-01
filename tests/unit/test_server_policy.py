from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.admin.server_policy import (
    SERVER_POLICY_KEY,
    ServerPolicy,
    ServerPolicyCapabilities,
    ServerPolicyViolation,
    _default_policy,
    validate_server_policy_dependencies,
)
from app.auth.admin import initialize_admin
from app.clock import FakeClock
from app.main import create_app
from app.settings import load_settings
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
PASSWORD = "合成服务器权限测试-不含真实数据-123"


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _settings():
    base = load_settings()
    return base.model_copy(update={
        "autonomy": base.autonomy.model_copy(update={"enabled": False, "allowed_categories": []}),
        "learning": base.learning.model_copy(update={"enabled": False}),
        "web_read": base.web_read.model_copy(update={"enabled": False}),
        "web_search": base.web_search.model_copy(update={"enabled": False}),
        "channels": base.channels.model_copy(update={
            "wechat_enabled": False,
            "wechat_proactive_enabled": False,
        }),
    })


def test_mobile_server_policy_is_authenticated_audited_runtime_applied_and_restored(tmp_path) -> None:
    database = tmp_path / "server-policy.db"
    _database(database)
    settings = _settings()

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/admin/server-policy").status_code == 401
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        initial = client.get("/v1/admin/server-policy")
        assert initial.status_code == 200
        assert initial.headers["cache-control"] == "no-store"
        assert initial.json()["state"] == "default"
        assert initial.json()["policy"]["autonomy_enabled"] is False
        assert initial.json()["policy"]["full_context_access_enabled"] is True

        policy = ServerPolicy.model_validate({
            **initial.json()["policy"],
            "autonomy_enabled": True,
            "allowed_categories": ["intention_reminder"],
            "max_nonessential_messages_daily": 3,
            "daily_model_budget_micro": 200_000,
        })
        payload = {"revision": 0, "policy": policy.model_dump()}
        assert client.put("/v1/admin/server-policy", json=payload).status_code == 403

        saved = client.put(
            "/v1/admin/server-policy",
            json=payload,
            headers={"X-CSRF-Token": csrf},
        )
        assert saved.status_code == 200
        assert saved.headers["cache-control"] == "no-store"
        assert saved.json()["revision"] == 1
        assert saved.json()["policy"]["autonomy_enabled"] is True
        assert client.app.state.settings.autonomy.enabled is True
        assert client.app.state.chat_worker.daily_budget_micro == 200_000
        assert client.app.state.autonomy_worker.enabled is True
        assert client.app.state.autonomy_worker_task is not None

        # A server ceiling does not grant the user's separate autonomy permission.
        personal = client.get("/v1/admin/autonomy-profile")
        assert personal.status_code == 200
        assert personal.json()["effective"]["autonomy_enabled"] is False
        personal_profile = {
            **personal.json()["profile"],
            "autonomy_enabled": True,
            "allowed_categories": ["intention_reminder"],
            "max_nonessential_messages_daily": 1,
            "minimum_interval_minutes": 120,
        }
        personal_saved = client.put(
            "/v1/admin/autonomy-profile",
            json={
                "revision": personal.json()["revision"],
                "ceiling_fingerprint": personal.json()["ceiling_fingerprint"],
                "profile": personal_profile,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert personal_saved.status_code == 200
        assert personal_saved.json()["effective"]["autonomy_enabled"] is True

        disabled_policy = policy.model_copy(update={
            "autonomy_enabled": False,
            "allowed_categories": [],
            "full_context_access_enabled": False,
        })
        disabled = client.put(
            "/v1/admin/server-policy",
            json={"revision": 1, "policy": disabled_policy.model_dump()},
            headers={"X-CSRF-Token": csrf},
        )
        assert disabled.status_code == 200
        assert client.app.state.autonomy_worker.enabled is False
        assert client.app.state.autonomy_worker_task is None
        assert client.app.state.settings.memory.full_context_access_enabled is False
        after_ceiling_change = client.get("/v1/admin/autonomy-profile").json()
        assert after_ceiling_change["state"] == "review_required"
        assert after_ceiling_change["effective"]["autonomy_enabled"] is False

        policy_after_search_cap_change = policy.model_copy(update={
            "max_search_queries_monthly": 19,
        })
        restarted_policy = client.put(
            "/v1/admin/server-policy",
            json={"revision": 2, "policy": policy_after_search_cap_change.model_dump()},
            headers={"X-CSRF-Token": csrf},
        )
        assert restarted_policy.status_code == 200
        assert client.app.state.autonomy_worker.enabled is True
        assert client.app.state.autonomy_worker_task is not None
        assert client.app.state.settings.memory.full_context_access_enabled is True

        stale = client.put(
            "/v1/admin/server-policy",
            json=payload,
            headers={"X-CSRF-Token": csrf},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "server_policy_revision_conflict"

    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='server_policy.updated'"
        ).fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()

    # A fresh app instance restores the persisted ceiling; the personal switch stays off.
    with TestClient(create_app(settings=_settings(), db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        restored = client.get("/v1/admin/server-policy").json()
        assert restored["revision"] == 3
        assert restored["policy"]["autonomy_enabled"] is True
        assert restored["policy"]["max_search_queries_monthly"] == 19
        assert client.app.state.settings.budget.daily_micro == 200_000
        assert client.get("/v1/admin/autonomy-profile").json()["effective"]["autonomy_enabled"] is False


def test_legacy_server_policy_inherits_the_configured_full_context_grant(tmp_path) -> None:
    database = tmp_path / "legacy-server-policy.db"
    _database(database)
    settings = _settings()
    legacy_policy = _default_policy(settings).model_dump(exclude={"full_context_access_enabled"})
    connection = open_database(database)
    try:
        connection.execute(
            "INSERT INTO settings(key,value_json,revision,updated_at) VALUES (?,?,1,?)",
            (
                SERVER_POLICY_KEY,
                json.dumps({"version": 1, "policy": legacy_policy}),
                NOW.isoformat(),
            ),
        )
    finally:
        connection.close()

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        snapshot = client.get("/v1/admin/server-policy")
        assert snapshot.status_code == 200
        assert snapshot.json()["state"] == "configured"
        assert snapshot.json()["policy"]["full_context_access_enabled"] is True
        assert client.app.state.settings.memory.full_context_access_enabled is True


def test_server_policy_hard_limits_and_capability_dependencies() -> None:
    with pytest.raises(ValidationError):
        ServerPolicy.model_validate({
            "autonomy_enabled": False,
            "allowed_categories": [],
            "max_nonessential_messages_daily": 21,
            "minimum_interval_minutes": 120,
            "quiet_start": "22:30",
            "quiet_end": "08:00",
            "learning_enabled": False,
            "max_learning_tasks_daily": 1,
            "web_read_enabled": False,
            "max_web_reads_daily": 20,
            "web_search_enabled": False,
            "max_search_queries_daily": 1,
            "max_search_queries_monthly": 20,
            "wechat_enabled": False,
            "wechat_proactive_enabled": False,
            "daily_model_budget_micro": 500_000,
            "monthly_model_budget_micro": 15_000_000,
        })

    capabilities = ServerPolicyCapabilities(
        wechat_credentials_available=False,
        brave_search_key_available=False,
    )
    policy = ServerPolicy(
        autonomy_enabled=False,
        allowed_categories=[],
        max_nonessential_messages_daily=2,
        minimum_interval_minutes=120,
        quiet_start="22:30",
        quiet_end="08:00",
        learning_enabled=False,
        max_learning_tasks_daily=1,
        web_read_enabled=False,
        max_web_reads_daily=20,
        web_search_enabled=True,
        max_search_queries_daily=1,
        max_search_queries_monthly=20,
        wechat_enabled=False,
        wechat_proactive_enabled=False,
        daily_model_budget_micro=500_000,
        monthly_model_budget_micro=15_000_000,
    )
    with pytest.raises(ServerPolicyViolation) as error:
        validate_server_policy_dependencies(policy, capabilities=capabilities)
    assert error.value.code == "brave_search_key_missing"

    wechat_policy = policy.model_copy(update={
        "autonomy_enabled": True,
        "allowed_categories": ["cognitive_share"],
        "web_search_enabled": False,
        "wechat_enabled": True,
        "wechat_proactive_enabled": True,
    })
    with pytest.raises(ServerPolicyViolation) as error:
        validate_server_policy_dependencies(wechat_policy, capabilities=capabilities)
    assert error.value.code == "wechat_credentials_missing"
