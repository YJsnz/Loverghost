from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.clock import FakeClock
from app.main import create_app
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-管理总览测试"
NOW = datetime(2026, 7, 5, 12, tzinfo=timezone.utc)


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
    finally:
        connection.close()

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/admin/overview").status_code == 401
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ready"}
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        overview = client.get("/v1/admin/overview")
        assert overview.status_code == 200
        report = overview.json()
        assert report["status"] == "ready"
        assert report["workers"] == {"chat": True, "autonomy": False}
        assert report["schema_version"] == 11
        assert report["restore_quarantined"] is False
        assert report["budgets"][0] == {
            "period_type": "day",
            "period_key": "2026-07-05",
            "limit_micro": 500,
            "used_micro": 120,
            "reserved_micro": 30,
            "uncertain_micro": 20,
        }
        assert "私人测试内容不得出现在总览" not in overview.text
        audit = client.get("/v1/admin/audit?limit=10")
        assert audit.status_code == 200
        assert audit.json()["entries"][0]["operation"] == "synthetic.operation"
        assert audit.headers["cache-control"] == "no-store"
        assert csrf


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
