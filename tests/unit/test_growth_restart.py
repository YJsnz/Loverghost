from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.clock import FakeClock
from app.growth import sources
from app.growth.web_read import ReadResult
from app.main import create_app
from app.settings import LearningConfig, WebReadConfig, load_settings
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-成长重启验证"
NOW = datetime(2026, 6, 4, 12, tzinfo=timezone.utc)


def test_growth_records_survive_application_restart(tmp_path, monkeypatch) -> None:
    database = tmp_path / "lifeagent.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()

    settings = load_settings().model_copy(update={
        "budget": load_settings().budget.model_copy(update={"daily_micro": 100}),
        "learning": LearningConfig(
            enabled=True,
            code_execution_enabled=False,
            max_tasks_daily=1,
            max_attempts_per_task=3,
            consolidation_local_time="02:00",
        ),
        "web_read": WebReadConfig(enabled=True, max_reads_daily=2),
    })
    monkeypatch.setattr(
        sources,
        "read_public_url",
        lambda url, **_limits: ReadResult(
            url=url,
            title="持久化验证资料",
            excerpt="合成来源摘录，不访问公网。",
            content_sha256="b" * 64,
        ),
    )

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as first:
        csrf = first.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "restart-source"}
        source = first.post(
            "/v1/sources/read", json={"url": "https://public.example/item"}, headers=headers
        )
        assert source.status_code == 201
        task = first.post(
            "/v1/learning/tasks",
            json={
                "goal": "复核来源中的重点",
                "goal_value": 0.8,
                "knowledge_gap": 0.7,
                "estimated_cost_micro": 20,
            },
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "restart-task"},
        )
        assert task.status_code == 201
        skill = first.post(
            "/v1/skills",
            json={
                "skill_id": "restart_formatter",
                "name": "重启持久化技能",
                "dsl": "safe_text_excerpt.v1",
                "max_chars": 300,
            },
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "restart-skill"},
        )
        assert skill.status_code == 201

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as restarted:
        csrf = restarted.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        assert restarted.get("/v1/sources").json()["sources"][0]["id"] == source.json()["id"]
        assert restarted.get("/v1/learning/tasks").json()["tasks"][0]["id"] == task.json()["id"]
        assert restarted.get("/v1/skills").json()["skills"][0]["implementation_hash"] == skill.json()["implementation_hash"]
        runs = restarted.get("/v1/tool-runs").json()["runs"]
        assert len(runs) == 1
        assert runs[0]["status"] == "succeeded"
        assert csrf
