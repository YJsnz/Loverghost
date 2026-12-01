from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.preferences import AutonomyProfile, AutonomyProfileUpdate, get_autonomy_profile, update_autonomy_profile
from app.clock import FakeClock
from app.main import create_app
from app.settings import load_settings
from app.storage.db import SCHEMA_VERSION, migrate, open_database


PASSWORD = "合成测试密码-管理总览测试"
NOW = datetime(2026, 7, 5, 12, tzinfo=timezone.utc)


def test_admin_overview_displays_effective_personal_budget_caps(tmp_path) -> None:
    database = tmp_path / "personal-budget-overview.db"
    settings = load_settings()
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
        current = get_autonomy_profile(connection, settings=settings)
        daily_cap = settings.budget.daily_micro // 2
        monthly_cap = settings.budget.monthly_micro // 2
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=AutonomyProfile(
                    autonomy_enabled=False,
                    allowed_categories=[],
                    max_nonessential_messages_daily=0,
                    minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
                    daily_model_budget_micro=daily_cap,
                    monthly_model_budget_micro=monthly_cap,
                ),
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        overview = client.get("/v1/admin/overview").json()

    budgets = {item["period_type"]: item for item in overview["budgets"]}
    assert budgets["day"]["effective_limit_micro"] == daily_cap
    assert budgets["month"]["effective_limit_micro"] == monthly_cap
    assert budgets["day"]["limit_micro"] == 0


def test_admin_overview_is_authenticated_and_reports_real_database_state(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
        connection.execute(
            "INSERT INTO budget_periods(period_type,period_key,limit_micro,used_micro,reserved_micro,uncertain_micro) "
            "VALUES ('day','2026-07-05',500,120,30,20)"
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES ('audit-test','admin','synthetic.operation','test','object-1','correlation-1','success',?)",
            (NOW.isoformat(),),
        )
        connection.execute(
            "INSERT INTO messages(id,conversation_id,role,channel,content,created_at,delivery_status) "
            "VALUES ('private-message','primary','user','web','私人测试内容不得出现在总览',?,'sent')",
            (NOW.isoformat(),),
        )
        for memory_id, status, expires_at, valid_from in (
            ("memory-active", "active", None, None),
            ("memory-proposed", "proposed", None, None),
            ("memory-expired", "active", "2026-07-04T12:00:00+00:00", None),
            ("memory-future", "active", None, "2026-07-06T12:00:00+00:00"),
        ):
            connection.execute(
                "INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,"
                "valid_from,expires_at,status,created_at,updated_at) "
                "VALUES (?,'profile','user','preference','{\"value\":\"synthetic\"}',1,1,0.5,?,?,?,?,?)",
                (memory_id, valid_from, expires_at, status, NOW.isoformat(), NOW.isoformat()),
            )
        for intention_id, status in (
            ("intention-proposed", "proposed"),
            ("intention-running", "running"),
            ("intention-done", "succeeded"),
        ):
            connection.execute(
                "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,evidence_json,created_at,updated_at) "
                "VALUES (?,?,'user','synthetic goal','{}',0,?,'[]',?,?)",
                (intention_id, intention_id, status, NOW.isoformat(), NOW.isoformat()),
            )
        connection.execute(
            "INSERT INTO budget_periods(period_type,period_key,limit_micro,used_micro,reserved_micro,uncertain_micro) "
            "VALUES ('month','2026-07',15000000,820000,30000,10000)"
        )
    finally:
        connection.close()

    settings = load_settings()
    with TestClient(
        create_app(settings=settings, db_path=database, clock=FakeClock(NOW))
    ) as client:
        assert client.get("/v1/admin/overview").status_code == 401
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ready"}
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        overview = client.get("/v1/admin/overview")
        assert overview.status_code == 200
        report = overview.json()
        assert report["status"] == "ready"
        assert report["workers"] == {"chat": True, "autonomy": False}
        assert report["schema_version"] == SCHEMA_VERSION
        assert report["restore_quarantined"] is False
        assert report["management"]["runtime_seconds"] >= 0
        assert report["management"]["active_memory_count"] == 1
        assert report["management"]["active_intention_count"] == 2
        assert report["management"]["model_provider"] == settings.model.provider
        assert report["management"]["model_id"] == (settings.model.model_id or "mock-v1")
        assert report["management"]["wechat_enabled"] is False
        assert report["management"]["wechat_connected"] is False
        assert report["management"]["autonomy_configured"] is False
        assert report["management"]["autonomy_worker_last_error_code"] is None
        assert report["management"]["autonomy_worker_consecutive_failures"] == 0
        assert report["budgets"][1]["used_micro"] == 820000
        assert report["budgets"][0] == {
            "period_type": "day",
            "period_key": "2026-07-05",
            "limit_micro": 500,
            "effective_limit_micro": settings.budget.daily_micro,
            "used_micro": 120,
            "reserved_micro": 30,
            "uncertain_micro": 20,
        }
        assert "私人测试内容不得出现在总览" not in overview.text
        audit = client.get("/v1/admin/audit?limit=10")
        assert audit.status_code == 200
        assert audit.json()["entries"][0]["operation"] == "synthetic.operation"
        assert audit.headers["cache-control"] == "no-store"
        assert overview.headers["cache-control"] == "no-store"
        assert csrf


def test_management_snapshot_reports_wechat_config_without_exposing_credentials(tmp_path) -> None:
    class LocalChannelAdapter:
        def __init__(self, credentials_path):
            self.credentials_path = credentials_path
            self.connected = False

        async def start(self, _handler):
            return None

        async def close(self):
            return None

    database = tmp_path / "management-channel.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()

    credential_file = tmp_path / "private-weixin.json"
    credential_file.write_text('{"token":"synthetic-secret"}', encoding="utf-8")
    defaults = load_settings()
    enabled_channels = defaults.channels.model_copy(
        update={"wechat_enabled": True, "wechat_proactive_enabled": True}
    )
    settings = defaults.model_copy(update={"channels": enabled_channels})

    with TestClient(
        create_app(
            settings=settings,
            db_path=database,
            clock=FakeClock(NOW),
            wechat_channel=LocalChannelAdapter(credential_file),
        )
    ) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        response = client.get("/v1/admin/overview")
        management = response.json()["management"]
        assert response.status_code == 200
        assert management["wechat_enabled"] is True
        assert management["wechat_credentials_file_present"] is True
        assert management["wechat_connected"] is False
        assert management["wechat_proactive_enabled"] is True
        assert "synthetic-secret" not in response.text


def test_personal_export_contains_user_data_but_excludes_auth_and_provider_identifiers(tmp_path) -> None:
    database = tmp_path / "lifeagent-export.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
        connection.execute(
            "INSERT INTO messages(id,conversation_id,role,channel,content,created_at,delivery_status) "
            "VALUES ('export-message','primary','user','web','合成导出内容',?,'sent')",
            (NOW.isoformat(),),
        )
        connection.execute(
            "INSERT INTO model_calls(id,provider,model,purpose,day_key,month_key,status,reserved_micro,"
            "price_version,started_at,provider_request_id) VALUES "
            "('call-1','mock','mock-v1','chat','2026-07-05','2026-07','settled',0,'test',?,'provider-private-id')",
            (NOW.isoformat(),),
        )
        connection.execute(
            "INSERT INTO intention_requests(idempotency_key_hash,request_hash,result_json,created_at) "
            "VALUES (?,?,?,?)",
            (b"x" * 32, "request-hash", '{"id":"intent-export"}', NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,"
            "confidence,revision,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "export-world-event",
                "合成安排",
                "planned",
                "2026-07-06",
                "date",
                "Asia/Shanghai",
                "[]",
                1.0,
                1,
                NOW.isoformat(),
            ),
        )
        connection.execute(
            "INSERT INTO life_records(id,entry_date,timezone,title,content,revision,created_at,updated_at) "
            "VALUES ('export-life-record','2026-11-28','Asia/Hong_Kong','私人标题','可导出的合成记录',1,?,?)",
            (NOW.isoformat(), NOW.isoformat()),
        )
    finally:
        connection.close()

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/admin/export").status_code == 401
        client.post("/v1/auth/login", json={"password": PASSWORD})
        exported = client.get("/v1/admin/export")
        assert exported.status_code == 200
        assert exported.headers["cache-control"] == "no-store"
        assert exported.headers["x-content-type-options"] == "nosniff"
        assert exported.headers["content-disposition"].endswith('"loverghost-personal-data.json"')
        payload = exported.json()
        assert payload["format"] == "lifeagent.personal-data.v1"
        assert payload["tables"]["messages"][0]["content"] == "合成导出内容"
        assert "auth_sessions" not in payload["tables"]
        assert "admin_accounts" not in payload["tables"]
        assert "provider_request_id" not in payload["tables"]["model_calls"][0]
        assert "provider-private-id" not in exported.text
        assert payload["tables"]["intention_requests"][0]["idempotency_key_hash"] == {
            "$binary_hex": (b"x" * 32).hex()
        }
        assert "settings" in payload["tables"]
        assert "dependencies" in payload["tables"]
        assert "life_status_history" in payload["tables"]
        assert "life_records" in payload["tables"]
        assert payload["tables"]["life_records"][0]["content"] == "可导出的合成记录"
        assert payload["tables"]["life_status_history"][0]["subject_id"] == "export-world-event"


def test_personal_export_stops_at_configured_size_limit(tmp_path, monkeypatch) -> None:
    import app.admin.api as admin_api

    database = tmp_path / "lifeagent-export-limit.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()
    monkeypatch.setattr(admin_api, "MAX_EXPORT_BYTES", 10)

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        response = client.get("/v1/admin/export")
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "export_too_large"
        assert response.json()["error"]["correlation_id"]
