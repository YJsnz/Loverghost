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


PASSWORD = "合成测试密码-学习任务abc"
NOW = datetime(2026, 6, 2, 12, tzinfo=timezone.utc)


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _client(path, *, enabled: bool, web_enabled: bool = False) -> TestClient:
    settings = load_settings()
    settings = settings.model_copy(update={
        "budget": settings.budget.model_copy(update={"daily_micro": 100})
    })
    if enabled:
        settings = settings.model_copy(update={
            "learning": LearningConfig(
                enabled=True,
                code_execution_enabled=False,
                max_tasks_daily=1,
                max_attempts_per_task=3,
                consolidation_local_time="02:00",
            )
        })
    settings = settings.model_copy(update={
        "web_read": WebReadConfig(enabled=web_enabled, max_reads_daily=2)
    })
    return TestClient(create_app(settings=settings, db_path=path, clock=FakeClock(NOW)))


def _task_payload(goal: str, **changes):
    return {
        "goal": goal,
        "goal_value": 0.8,
        "knowledge_gap": 0.7,
        "loss_previous": 0.7,
        "loss_recent": 0.2,
        "estimated_cost_micro": 10,
        **changes,
    }


def _make_task(client: TestClient, csrf: str, key: str, payload: dict) -> dict:
    response = client.post(
        "/v1/learning/tasks",
        json=payload,
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_learning_stays_disabled_until_explicit_configuration_and_start(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with _client(database, enabled=False) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        task = _make_task(client, csrf, "task-disabled", _task_payload("整理可信资料"))
        assert task["status"] == "proposed"
        assert client.get("/v1/learning/next").status_code == 403
        started = client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-disabled"},
        )
        assert started.status_code == 403
        assert client.get("/v1/learning/tasks").json()["tasks"][0]["status"] == "proposed"
        paused = client.post(
            f"/v1/learning/tasks/{task['id']}/pause",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pause-disabled-task"},
        )
        assert paused.status_code == 200
        assert paused.json()["paused_reason"] == "user_paused"
        resume = client.post(
            f"/v1/learning/tasks/{task['id']}/resume",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "resume-disabled-task"},
        )
        assert resume.status_code == 403
        assert client.get("/v1/learning/tasks").json()["tasks"][0]["status"] == "paused"


def test_curriculum_selection_uses_progress_value_gap_budget_and_daily_limit(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with _client(database, enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        affordable = _make_task(
            client, csrf, "task-affordable",
            _task_payload("学习安全解析", estimated_cost_micro=50),
        )
        _make_task(
            client, csrf, "task-too-expensive",
            _task_payload("练习任意执行", goal_value=1.0, knowledge_gap=1.0, estimated_cost_micro=101),
        )
        selected = client.get("/v1/learning/next")
        assert selected.status_code == 200
        assert selected.json()["task"]["id"] == affordable["id"]
        started = client.post(
            f"/v1/learning/tasks/{affordable['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-one"},
        )
        replay = client.post(
            f"/v1/learning/tasks/{affordable['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-one"},
        )
        assert started.status_code == 200
        assert replay.json() == started.json()
        assert started.json()["selected_score"] > 0
        assert client.get("/v1/learning/next").json()["task"] is None


def test_learning_task_pause_resume_preserves_proposed_or_active_stage(tmp_path) -> None:
    database = tmp_path / "learning-pause-resume.db"
    _database(database)
    with _client(database, enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        task = _make_task(client, csrf, "task-pause-resume", _task_payload("阶段可恢复课程"))

        paused_proposed = client.post(
            f"/v1/learning/tasks/{task['id']}/pause",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pause-proposed"},
        )
        replay_pause = client.post(
            f"/v1/learning/tasks/{task['id']}/pause",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pause-proposed"},
        )
        assert paused_proposed.status_code == 200
        assert paused_proposed.json()["status"] == "paused"
        assert replay_pause.json() == paused_proposed.json()
        assert client.get("/v1/learning/next").json()["task"] is None

        resumed_proposed = client.post(
            f"/v1/learning/tasks/{task['id']}/resume",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "resume-proposed"},
        )
        assert resumed_proposed.status_code == 200
        assert resumed_proposed.json()["status"] == "proposed"
        assert resumed_proposed.json()["paused_reason"] is None
        assert client.get("/v1/learning/next").json()["task"]["id"] == task["id"]

        started = client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-pause-resume"},
        )
        assert started.status_code == 200
        paused_active = client.post(
            f"/v1/learning/tasks/{task['id']}/pause",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pause-active"},
        )
        resumed_active = client.post(
            f"/v1/learning/tasks/{task['id']}/resume",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "resume-active"},
        )
        assert paused_active.status_code == 200
        assert paused_active.json()["status"] == "paused"
        assert resumed_active.status_code == 200
        assert resumed_active.json()["status"] == "active"


def test_three_failed_tool_evidenced_attempts_pause_learning_task(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with _client(database, enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        task = _make_task(client, csrf, "task-three-fails", _task_payload("完成可验证练习"))
        started = client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-three-fails"},
        )
        assert started.status_code == 200
        connection = open_database(database)
        try:
            for number in range(1, 4):
                connection.execute(
                    "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,error_code,evidence_json,started_at,finished_at) "
                    "VALUES (?, 'synthetic_test_tool','1',?,'failed','synthetic_failure','[]',?,?)",
                    (f"failed-tool-run-{number}", str(number), NOW.isoformat(), NOW.isoformat()),
                )
        finally:
            connection.close()

        for number in range(1, 4):
            result = client.post(
                f"/v1/learning/tasks/{task['id']}/attempts",
                json={"tool_run_id": f"failed-tool-run-{number}"},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"attempt-{number}"},
            )
            assert result.status_code == 200, result.text
        paused = result.json()
        assert paused["status"] == "paused"
        assert paused["attempts"] == 3
        assert paused["paused_reason"] == "three_failed_attempts"
        assert client.get("/v1/learning/next").json()["task"] is None
        cannot_resume = client.post(
            f"/v1/learning/tasks/{task['id']}/resume",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "resume-failed-task"},
        )
        assert cannot_resume.status_code == 409

    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM learning_task_attempts").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM experiences WHERE training_allowed=1").fetchone()[0] == 0
    finally:
        connection.close()


def test_learning_attempt_requires_real_completed_tool_run_reference(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with _client(database, enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        task = _make_task(client, csrf, "task-fake-evidence", _task_payload("检查真实结果"))
        client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-fake-evidence"},
        )
        result = client.post(
            f"/v1/learning/tasks/{task['id']}/attempts",
            json={"tool_run_id": "invented-success"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "attempt-fake-evidence"},
        )
        assert result.status_code == 409
        assert client.get("/v1/learning/tasks").json()["tasks"][0]["attempts"] == 0


def test_learning_success_requires_result_reference_and_evidence(tmp_path) -> None:
    database = tmp_path / "learning-result-evidence.db"
    _database(database)
    with _client(database, enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        task = _make_task(client, csrf, "task-evidence-gate", _task_payload("验证有证据的学习结果"))
        started = client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-evidence-gate"},
        )
        assert started.status_code == 200
        connection = open_database(database)
        try:
            for run_id, result_ref, evidence in (
                ("success-without-result", None, '[{"kind":"public_source","id":"source-1"}]'),
                ("success-without-evidence", "practice:result-1", "[]"),
            ):
                connection.execute(
                    "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
                    "VALUES (?, 'synthetic_practice','1',?,'succeeded',?,?,?,?)",
                    (run_id, run_id, result_ref, evidence, NOW.isoformat(), NOW.isoformat()),
                )
        finally:
            connection.close()

        for run_id in ("success-without-result", "success-without-evidence"):
            rejected = client.post(
                f"/v1/learning/tasks/{task['id']}/attempts",
                json={"tool_run_id": run_id},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"attempt-{run_id}"},
            )
            assert rejected.status_code == 409
        current = client.get("/v1/learning/tasks").json()["tasks"][0]
        assert current["attempts"] == 0
        assert current["status"] == "active"

        connection = open_database(database)
        try:
            connection.execute(
                "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
                "VALUES (?, 'synthetic_practice','1',?,'succeeded',?,?,?,?)",
                (
                    "verified-learning-result",
                    "verified-learning-result",
                    "practice:result-verified",
                    '[{"kind":"practice_result","id":"result-evidence-1"}]',
                    NOW.isoformat(),
                    NOW.isoformat(),
                ),
            )
        finally:
            connection.close()
        accepted = client.post(
            f"/v1/learning/tasks/{task['id']}/attempts",
            json={"tool_run_id": "verified-learning-result"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "attempt-verified-learning-result"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["status"] == "completed"
        assert accepted.json()["attempts"] == 1


def test_deleting_source_withdraws_completed_learning_evidence(tmp_path, monkeypatch) -> None:
    database = tmp_path / "learning-source-delete.db"
    _database(database)
    monkeypatch.setattr(
        sources,
        "read_public_url",
        lambda url, **_limits: ReadResult(
            url=url,
            title="合成学习资料",
            excerpt="用于测试学习证据删除传播。",
            content_sha256="c" * 64,
        ),
    )
    with _client(database, enabled=True, web_enabled=True) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        source = client.post(
            "/v1/sources/read",
            json={"url": "https://public.example/learning"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "read-learning-source"},
        )
        assert source.status_code == 201, source.text
        task = _make_task(client, csrf, "task-source-evidence", _task_payload("总结指定来源"))
        started = client.post(
            f"/v1/learning/tasks/{task['id']}/start",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-source-evidence"},
        )
        assert started.status_code == 200
        completed = client.post(
            f"/v1/learning/tasks/{task['id']}/attempts",
            json={"tool_run_id": source.json()["evidence_id"]},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "attempt-source-evidence"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "completed"

        deleted = client.delete(
            f"/v1/sources/{source.json()['id']}",
            headers={"X-CSRF-Token": csrf},
        )
        assert deleted.status_code == 200
        current = client.get("/v1/learning/tasks").json()["tasks"][0]
        assert current["status"] == "paused"
        assert current["paused_reason"] == "source_evidence_deleted"
        cannot_resume = client.post(
            f"/v1/learning/tasks/{task['id']}/resume",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "resume-deleted-evidence"},
        )
        assert cannot_resume.status_code == 409

    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT evidence_json FROM learning_tasks WHERE id=?", (task["id"],)
        ).fetchone()[0] == "[]"
        assert connection.execute("SELECT COUNT(*) FROM experiences").fetchone()[0] == 0
        run = connection.execute(
            "SELECT status,result_ref,evidence_json FROM tool_runs WHERE id=?",
            (source.json()["evidence_id"],),
        ).fetchone()
        assert tuple(run) == ("redacted", None, "[]")
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='learning.evidence_invalidated' AND object_id=?",
            (task["id"],),
        ).fetchone()[0] == 1
    finally:
        connection.close()
