from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.cognition.loop import cognitive_tick
from app.main import create_app
from app.settings import load_settings
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-认知面板abc"


def _prepare_database(path) -> None:
    now = datetime.now(timezone.utc)
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
        connection.execute(
            "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) "
            "VALUES ('thought-source','合成学习计划','planned',NULL,'unknown','UTC','[]',1,?)",
            (now.isoformat(),),
        )
        cognitive_tick(connection, now=now, enabled=True)
    finally:
        connection.close()


def _login(client: TestClient) -> str:
    response = client.post("/v1/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_cognition_api_requires_session_and_returns_private_uncached_state(tmp_path) -> None:
    database = tmp_path / "cognition-api.db"
    _prepare_database(database)
    app = create_app(db_path=database)

    with TestClient(app) as client:
        assert client.get("/v1/cognition").status_code == 401
        csrf = _login(client)
        response = client.get("/v1/cognition")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["capabilities"] == {
        "research_enabled": False,
        "source_discovery_enabled": False,
        "search_estimated_cost_micro_cny": 100000,
        "search_max_queries_daily": 1,
        "search_max_queries_monthly": 20,
        "share_policy_enabled": False,
        "wechat_share_enabled": False,
        "consolidation_enabled": False,
        "model_provider": "mock",
        "model_id": "mock-v1",
    }
    assert len(result["thoughts"]) == 1
    assert result["research"] == []
    assert result["latest_consolidation"] is None


def test_cognition_ui_workflow_queues_and_cancels_only_operator_approved_urls(tmp_path, monkeypatch) -> None:
    database = tmp_path / "cognition-research-api.db"
    _prepare_database(database)
    settings = load_settings()
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    settings = settings.model_copy(update={
        "autonomy": settings.autonomy.model_copy(update={
            "enabled": True,
            "allowed_categories": ["cognitive_research"],
        }),
        "learning": settings.learning.model_copy(update={"enabled": True}),
        "web_read": settings.web_read.model_copy(update={"enabled": True}),
    })
    app = create_app(db_path=database, settings=settings)

    # Deliberately do not enter TestClient's lifespan: the test validates only
    # the API workflow and must not start a worker or make a network request.
    client = TestClient(app)
    csrf = _login(client)
    cognition = client.get("/v1/cognition").json()
    thought_id = cognition["thoughts"][0]["id"]
    payload = {
        "thought_id": thought_id,
        "question": "合成研究问题",
        "urls": ["https://example.org/article"],
    }
    headers = {"Idempotency-Key": "cognition-ui-test-001", "X-CSRF-Token": csrf}

    unavailable_discovery = client.post(
        "/v1/cognition/research",
        json={"thought_id": thought_id, "question": "合成研究问题", "source_mode": "discover", "urls": []},
        headers={"Idempotency-Key": "cognition-discovery-unavailable", "X-CSRF-Token": csrf},
    )
    assert unavailable_discovery.status_code == 409
    assert unavailable_discovery.json()["error"]["code"] == "web_search_disabled"

    forbidden = client.post("/v1/cognition/research", json=payload,
                            headers={"Idempotency-Key": headers["Idempotency-Key"]})
    assert forbidden.status_code == 403

    queued = client.post("/v1/cognition/research", json=payload, headers=headers)
    assert queued.status_code == 201
    task_id = queued.json()["id"]
    visible = client.get("/v1/cognition").json()["research"]
    assert visible[0]["status"] == "queued"
    assert visible[0]["result"] is None
    assert visible[0]["urls"] == ["https://example.org/article"]
    assert "excerpt" not in visible[0]

    cancelled = client.post(f"/v1/cognition/research/{task_id}/cancel",
                            headers={"X-CSRF-Token": csrf})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.get("/v1/cognition").json()["research"][0]["status"] == "cancelled"


def test_discovery_api_requires_opt_in_and_queues_question_only(tmp_path, monkeypatch) -> None:
    database = tmp_path / "cognition-discovery-api.db"
    _prepare_database(database)
    settings = load_settings()
    settings = settings.model_copy(update={
        "autonomy": settings.autonomy.model_copy(update={
            "enabled": True,
            "allowed_categories": ["cognitive_research"],
        }),
        "learning": settings.learning.model_copy(update={"enabled": True}),
        "web_read": settings.web_read.model_copy(update={"enabled": True}),
        "web_search": settings.web_search.model_copy(update={"enabled": True}),
    })
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-key")
    client = TestClient(create_app(db_path=database, settings=settings))
    csrf = _login(client)
    thought_id = client.get("/v1/cognition").json()["thoughts"][0]["id"]
    payload = {
        "thought_id": thought_id,
        "question": "合成问题，不含个人资料",
        "source_mode": "discover",
        "urls": [],
    }
    headers = {"Idempotency-Key": "cognition-discovery-001", "X-CSRF-Token": csrf}

    assert client.get("/v1/cognition").json()["capabilities"]["source_discovery_enabled"] is True
    queued = client.post("/v1/cognition/research", json=payload, headers=headers)
    assert queued.status_code == 201
    assert queued.json()["source_mode"] == "discover"
    assert client.post("/v1/cognition/research", json=payload, headers=headers).json()["id"] == queued.json()["id"]

    connection = open_database(database)
    try:
        row = connection.execute(
            "SELECT question,urls_json,source_mode,status FROM cognitive_research WHERE id=?",
            (queued.json()["id"],),
        ).fetchone()
        assert tuple(row) == ("合成问题，不含个人资料", "[]", "discover", "queued")
        assert connection.execute(
            "SELECT count(*) FROM audit_log WHERE operation='cognition.research.approved'"
        ).fetchone()[0] == 2
    finally:
        connection.close()
