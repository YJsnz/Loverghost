from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.clock import FakeClock
from app.main import create_app
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-技能候选abc"
NOW = datetime(2026, 6, 3, 12, tzinfo=timezone.utc)


def _client(path) -> TestClient:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()
    return TestClient(create_app(db_path=path, clock=FakeClock(NOW)))


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Idempotency-Key": key}


def _create(client: TestClient, csrf: str, key: str, *, skill_id: str, max_chars: int = 300) -> dict:
    response = client.post(
        "/v1/skills",
        json={
            "skill_id": skill_id,
            "name": "规范化公开资料摘录",
            "dsl": "safe_text_excerpt.v1",
            "max_chars": max_chars,
        },
        headers=_headers(csrf, key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _evaluate(client: TestClient, csrf: str, skill: dict, key: str) -> dict:
    response = client.post(
        f"/v1/skills/{skill['skill_id']}/{skill['version']}/evaluate",
        headers=_headers(csrf, key),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_candidate_passes_fixed_tests_but_production_execution_is_denied(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, "candidate-one", skill_id="excerpt_formatter")
        evaluated = _evaluate(client, csrf, skill, "evaluate-one")
        assert evaluated == {
            "skill_id": "excerpt_formatter",
            "version": 1,
            "status": "pending_review",
            "cases": 10,
            "passed": 10,
            "success_rate": 1.0,
            "security_passed": 10,
            "execution_enabled": False,
        }
        denied = client.post(
            "/v1/skills/excerpt_formatter/1/execute",
            headers=_headers(csrf, "deny-execute-one"),
        )
        replay_denied = client.post(
            "/v1/skills/excerpt_formatter/1/execute",
            headers=_headers(csrf, "deny-execute-one"),
        )
        assert denied.status_code == 409
        assert replay_denied.status_code == denied.status_code
        assert replay_denied.json()["error"]["code"] == denied.json()["error"]["code"]
        assert denied.json()["error"]["code"] == "skill_not_approved"
        registered = client.get("/v1/skills").json()["skills"]
        assert registered[0]["status"] == "pending_review"
        assert registered[0]["implementation_hash"] == skill["implementation_hash"]
        assert client.post(
            "/v1/skills",
            json={
                "skill_id": "bad_skill",
                "name": "任意程序",
                "dsl": "python_exec",
                "max_chars": 100,
                "code": "import os; print(os.environ)",
            },
            headers=_headers(csrf, "invalid-skill"),
        ).status_code == 400
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM tool_runs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='skill.execution_denied'"
        ).fetchone()[0] == 1
        audit = connection.execute(
            "SELECT result FROM audit_log WHERE operation='skill.execution_denied'"
        ).fetchone()[0]
        assert audit == "version:1:skill_not_approved"
    finally:
        connection.close()


def test_practice_records_only_versioned_result_and_not_user_text(tmp_path) -> None:
    database = tmp_path / "skill-practice.db"
    input_text = "SYNTHETIC_PRIVATE_INPUT\t Hello\nworld"
    expected_output = "SYNTHETIC_PRIVATE_INPUT Hello world"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, "practice-create", skill_id="practice_excerpt", max_chars=300)
        payload = {"input_text": input_text, "expected_output": expected_output}
        denied = client.post(
            "/v1/skills/practice_excerpt/1/practice", json=payload,
            headers={"Idempotency-Key": "practice-a"},
        )
        assert denied.status_code == 403
        first = client.post(
            "/v1/skills/practice_excerpt/1/practice", json=payload,
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "practice-a"},
        )
        assert first.status_code == 200, first.text
        assert first.json() == {
            "skill_id": "practice_excerpt",
            "version": 1,
            "practice_id": first.json()["practice_id"],
            "output": expected_output,
            "passed": True,
            "input_chars": len(input_text),
            "output_chars": len(expected_output),
            "practice_count": 1,
            "practice_success_rate": 1.0,
            "raw_content_persisted": False,
            "execution_enabled": False,
        }
        replay = client.post(
            "/v1/skills/practice_excerpt/1/practice", json=payload,
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "practice-a"},
        )
        assert replay.json() == first.json()

        failed = client.post(
            "/v1/skills/practice_excerpt/1/practice",
            json={"input_text": input_text, "expected_output": "incorrect expectation"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "practice-b"},
        )
        assert failed.status_code == 200
        assert failed.json()["passed"] is False
        assert failed.json()["practice_count"] == 2
        assert failed.json()["practice_success_rate"] == 0.5
        reused = client.post(
            "/v1/skills/practice_excerpt/1/practice",
            json={"input_text": "different", "expected_output": "different"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "practice-a"},
        )
        assert reused.status_code == 409
        assert client.post(
            "/v1/skills/practice_excerpt/1/practice",
            json={"input_text": "x" * 12001, "expected_output": ""},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "practice-oversized"},
        ).status_code == 400
        listed = client.get("/v1/skills").json()["skills"][0]
        assert listed["practice_count"] == 2
        assert listed["practice_success_rate"] == 0.5

    connection = open_database(database)
    try:
        rows = list(connection.execute("SELECT * FROM skill_practice_attempts ORDER BY created_at,id"))
        assert len(rows) == 2
        assert input_text not in repr([tuple(row) for row in rows])
        assert expected_output not in repr([tuple(row) for row in rows])
        audit = list(connection.execute("SELECT result FROM audit_log WHERE operation='skill.practiced'"))
        assert [row[0] for row in audit] == ["version:1:passed", "version:1:not_passed"]
        assert connection.execute("SELECT COUNT(*) FROM tool_runs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_approved_skill_manual_preview_is_bounded_and_not_persisted(tmp_path) -> None:
    database = tmp_path / "skill-preview.db"
    with _client(database) as client:
        assert client.post(
            "/v1/skills/preview_excerpt/1/preview", json={"text": "secret"}
        ).status_code == 401
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, "preview-create", skill_id="preview_excerpt", max_chars=80)

        candidate_preview = client.post(
            "/v1/skills/preview_excerpt/1/preview",
            json={"text": "only approved skills preview"},
            headers={"X-CSRF-Token": csrf},
        )
        assert candidate_preview.status_code == 409
        assert candidate_preview.json()["error"]["code"] == "skill_preview_conflict"
        assert client.post(
            "/v1/skills/preview_excerpt/1/preview",
            json={"text": "only approved skills preview"},
            headers={"X-CSRF-Token": "invalid"},
        ).status_code == 403

        _evaluate(client, csrf, skill, "preview-evaluate")
        approved = client.post(
            "/v1/skills/preview_excerpt/1/approve",
            headers=_headers(csrf, "preview-approve"),
        )
        assert approved.status_code == 200
        malicious_text = "<img src=x onerror=alert(1)>  Hello\tworld"
        oversized = client.post(
            "/v1/skills/preview_excerpt/1/preview",
            json={"text": "x" * 12001},
            headers={"X-CSRF-Token": csrf},
        )
        assert oversized.status_code == 400

        connection = open_database(database)
        try:
            before_audit = connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
            before_requests = connection.execute(
                "SELECT COUNT(*) FROM growth_mutation_requests"
            ).fetchone()[0]
        finally:
            connection.close()

        response = client.post(
            "/v1/skills/preview_excerpt/1/preview",
            json={"text": malicious_text},
            headers={"X-CSRF-Token": csrf},
        )

        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "skill_id": "preview_excerpt",
            "version": 1,
            "preview": "<img src=x onerror=alert(1)> Hello world",
            "input_chars": len(malicious_text),
            "output_chars": len("<img src=x onerror=alert(1)> Hello world"),
            "execution_enabled": False,
        }

        connection = open_database(database)
        try:
            assert connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == before_audit
            assert connection.execute(
                "SELECT COUNT(*) FROM growth_mutation_requests"
            ).fetchone()[0] == before_requests
            assert connection.execute("SELECT COUNT(*) FROM tool_runs").fetchone()[0] == 0
            assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
            persisted_text = connection.execute(
                "SELECT COUNT(*) FROM growth_mutation_requests WHERE result_json LIKE ?",
                (f"%{malicious_text}%",),
            ).fetchone()[0]
            assert persisted_text == 0
        finally:
            connection.close()


def test_approval_binds_hash_scope_and_expiry_and_allows_version_rollback(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        first = _create(client, csrf, "create-v1", skill_id="excerpt_formatter", max_chars=200)
        _evaluate(client, csrf, first, "eval-v1")
        approved_first = client.post(
            "/v1/skills/excerpt_formatter/1/approve", headers=_headers(csrf, "approve-v1")
        )
        assert approved_first.status_code == 200
        activated_first = client.post(
            "/v1/skills/excerpt_formatter/1/activate", headers=_headers(csrf, "activate-v1")
        )
        assert activated_first.status_code == 200
        assert activated_first.json()["status"] == "active"

        second = _create(client, csrf, "create-v2", skill_id="excerpt_formatter", max_chars=400)
        _evaluate(client, csrf, second, "eval-v2")
        approved_second = client.post(
            "/v1/skills/excerpt_formatter/2/approve", headers=_headers(csrf, "approve-v2")
        )
        assert approved_second.status_code == 200
        activated_second = client.post(
            "/v1/skills/excerpt_formatter/2/activate", headers=_headers(csrf, "activate-v2")
        )
        assert activated_second.status_code == 200
        assert activated_second.json()["status"] == "active"

        rollback = client.post(
            "/v1/skills/excerpt_formatter/rollback",
            json={"version": 1},
            headers=_headers(csrf, "rollback-v1"),
        )
        assert rollback.status_code == 200
        assert rollback.json()["version"] == 1
        assert rollback.json()["status"] == "active"

        still_disabled = client.post(
            "/v1/skills/excerpt_formatter/1/execute",
            headers=_headers(csrf, "deny-execute-approved"),
        )
        assert still_disabled.status_code == 403
        assert still_disabled.json()["error"]["code"] == "skill_execution_disabled"

    connection = open_database(database)
    try:
        approvals = list(connection.execute("SELECT * FROM approvals ORDER BY created_at,id"))
        assert len(approvals) == 2
        for approval in approvals:
            scope = json.loads(approval["scope_json"])
            digest = hashlib.sha256(
                json.dumps(scope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            assert approval["action_hash"] == digest
            assert scope["execution_enabled"] is False
            assert scope["target"] == "manual_preview_only"
        versions = list(connection.execute(
            "SELECT version,status FROM skills WHERE id='excerpt_formatter' ORDER BY version"
        ))
        assert [tuple(row) for row in versions] == [(1, "active"), (2, "stale")]
    finally:
        connection.close()


def test_tampered_skill_manifest_cannot_be_approved_or_activated(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, "create-tamper", skill_id="tamper_check")
        connection = open_database(database)
        try:
            connection.execute(
                "UPDATE skills SET manifest_json=? WHERE id=? AND version=?",
                ('{"dsl":"safe_text_excerpt.v1","max_chars":2999}', skill["skill_id"], skill["version"]),
            )
        finally:
            connection.close()
        response = client.post(
            "/v1/skills/tamper_check/1/evaluate", headers=_headers(csrf, "eval-tamper")
        )
        assert response.status_code == 409
        assert client.get("/v1/skills").json()["skills"][0]["status"] == "candidate"


@pytest.mark.parametrize("tamper", ["scope", "hash", "expired"])
def test_activation_rejects_tampered_or_expired_approval(tmp_path, tamper: str) -> None:
    database = tmp_path / f"lifeagent-{tamper}.db"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, f"create-{tamper}", skill_id=f"approval_{tamper}")
        _evaluate(client, csrf, skill, f"eval-{tamper}")
        approved = client.post(
            f"/v1/skills/{skill['skill_id']}/1/approve",
            headers=_headers(csrf, f"approve-{tamper}"),
        )
        assert approved.status_code == 200

        connection = open_database(database)
        try:
            if tamper == "scope":
                connection.execute(
                    "UPDATE approvals SET scope_json=? WHERE id=?",
                    ('{"execution_enabled":true}', approved.json()["approval_id"]),
                )
            elif tamper == "hash":
                connection.execute(
                    "UPDATE approvals SET action_hash=? WHERE id=?",
                    ("0" * 64, approved.json()["approval_id"]),
                )
            else:
                connection.execute(
                    "UPDATE approvals SET expires_at=? WHERE id=?",
                    ("2026-06-03T11:59:59+00:00", approved.json()["approval_id"]),
                )
        finally:
            connection.close()

        activation = client.post(
            f"/v1/skills/{skill['skill_id']}/1/activate",
            headers=_headers(csrf, f"activate-{tamper}"),
        )
        assert activation.status_code == 409
        assert client.get("/v1/skills").json()["skills"][0]["status"] == "approved"


@pytest.mark.parametrize("tamper", ["scope", "hash", "expired"])
def test_manual_preview_rejects_tampered_or_expired_approval(tmp_path, tamper: str) -> None:
    database = tmp_path / f"skill-preview-{tamper}.db"
    with _client(database) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        skill = _create(client, csrf, f"preview-create-{tamper}", skill_id=f"preview_{tamper}")
        _evaluate(client, csrf, skill, f"preview-eval-{tamper}")
        approved = client.post(
            f"/v1/skills/{skill['skill_id']}/1/approve",
            headers=_headers(csrf, f"preview-approve-{tamper}"),
        )
        assert approved.status_code == 200

        connection = open_database(database)
        try:
            if tamper == "scope":
                connection.execute(
                    "UPDATE approvals SET scope_json=? WHERE id=?",
                    ('{"execution_enabled":true}', approved.json()["approval_id"]),
                )
            elif tamper == "hash":
                connection.execute(
                    "UPDATE approvals SET action_hash=? WHERE id=?",
                    ("0" * 64, approved.json()["approval_id"]),
                )
            else:
                connection.execute(
                    "UPDATE approvals SET expires_at=? WHERE id=?",
                    ("2026-06-03T11:59:59+00:00", approved.json()["approval_id"]),
                )
        finally:
            connection.close()

        response = client.post(
            f"/v1/skills/{skill['skill_id']}/1/preview",
            json={"text": "should not preview"},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "skill_preview_conflict"
