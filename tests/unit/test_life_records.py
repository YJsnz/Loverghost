from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.clock import FakeClock
from app.main import create_app
from app.storage.db import migrate, open_database


PASSWORD = "合成测试密码-日常记录abc"
NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _payload(**overrides):
    return {
        "entry_date": "2026-11-29",
        "timezone": "Asia/Hong_Kong",
        "title": "今天的安排",
        "content": "和朋友吃饭，晚上复习了两小时。",
        **overrides,
    }


def test_life_record_api_requires_session_csrf_and_is_idempotent(tmp_path) -> None:
    database = tmp_path / "life-record-api.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        body = _payload()
        assert client.get("/v1/life-records").status_code == 401
        assert client.post(
            "/v1/life-records", json=body, headers={"Idempotency-Key": "new-record"}
        ).status_code == 401

        login = client.post("/v1/auth/login", json={"password": PASSWORD})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "new-record"}
        assert client.post("/v1/life-records", json=body, headers={
            **headers,
            "X-CSRF-Token": "invalid",
        }).status_code == 403

        first = client.post("/v1/life-records", json=body, headers=headers)
        replay = client.post("/v1/life-records", json=body, headers=headers)
        assert first.status_code == 201
        assert first.headers["cache-control"] == "no-store"
        assert replay.status_code == 201
        record = first.json()
        assert replay.json()["id"] == record["id"]
        assert record["content"] == body["content"]
        assert record["conversation_use_enabled"] is False
        assert record["revision"] == 1

        conflicting_replay = client.post(
            "/v1/life-records",
            json=_payload(content="内容不一样"),
            headers=headers,
        )
        assert conflicting_replay.status_code == 409

        listed = client.get("/v1/life-records?start_date=2026-11-29&end_date=2026-11-29")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["records"]] == [record["id"]]
        detail = client.get(f"/v1/life-records/{record['id']}")
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        assert detail.json()["content"] == body["content"]


def test_life_record_update_revision_audit_and_delete_are_private(tmp_path) -> None:
    database = tmp_path / "life-record-private.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        login = client.post("/v1/auth/login", json={"password": PASSWORD})
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "create-private-record"}
        original = client.post(
            "/v1/life-records",
            json=_payload(content="原始私人记录正文"),
            headers=headers,
        ).json()
        record_id = original["id"]

        update_headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "update-private-record"}
        update_body = {
            **_payload(title="更正后的标题", content="更正后的私人记录正文"),
            "revision": 1,
        }
        assert client.put(
            f"/v1/life-records/{record_id}",
            json=update_body,
            headers={"X-CSRF-Token": "invalid", "Idempotency-Key": "rejected-update"},
        ).status_code == 403
        updated = client.put(
            f"/v1/life-records/{record_id}",
            json=update_body,
            headers=update_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["revision"] == 2
        assert updated.json()["content"] == "更正后的私人记录正文"
        assert updated.json()["conversation_use_enabled"] is False
        assert client.put(
            f"/v1/life-records/{record_id}",
            json=update_body,
            headers=update_headers,
        ).json() == updated.json()

        stale = client.put(
            f"/v1/life-records/{record_id}",
            json={**update_body, "content": "过期版本不能覆盖", "revision": 1},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "stale-update"},
        )
        assert stale.status_code == 409

        delete_headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "delete-private-record"}
        assert client.delete(
            f"/v1/life-records/{record_id}?revision=2",
            headers={"X-CSRF-Token": "invalid", "Idempotency-Key": "rejected-delete"},
        ).status_code == 403
        assert client.get(f"/v1/life-records/{record_id}").status_code == 200
        deleted = client.delete(
            f"/v1/life-records/{record_id}?revision=2", headers=delete_headers
        )
        assert deleted.status_code == 200
        assert deleted.headers["cache-control"] == "no-store"
        assert deleted.json() == {"id": record_id, "deleted": True}
        assert client.delete(
            f"/v1/life-records/{record_id}?revision=2", headers=delete_headers
        ).json() == deleted.json()
        assert client.get(f"/v1/life-records/{record_id}").status_code == 404

    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM life_records WHERE id=?", (record_id,)
        ).fetchone()[0] == 0
        request_rows = connection.execute(
            "SELECT request_hash,operation FROM life_record_requests WHERE record_id=?",
            (record_id,),
        ).fetchall()
        assert len(request_rows) == 3
        assert sum(row["operation"] == "redacted" for row in request_rows) == 2
        assert sum(row["operation"] == "delete" for row in request_rows) == 1
        assert all(
            row["request_hash"] == "0" * 64
            for row in request_rows
            if row["operation"] == "redacted"
        )
        audit_text = " ".join(
            row[0]
            for row in connection.execute(
                "SELECT operation || ' ' || COALESCE(object_id,'') FROM audit_log "
                "WHERE object_type='life_record'"
            )
        )
        assert "原始私人记录正文" not in audit_text
        assert "更正后的私人记录正文" not in audit_text
        refs = connection.execute(
            "SELECT object_refs_json FROM deletion_log ORDER BY created_at DESC LIMIT 1"
        ).fetchone()[0]
        assert record_id in refs
        assert "私人记录正文" not in refs
    finally:
        connection.close()


def test_life_record_validation_and_date_filter_limits(tmp_path) -> None:
    database = tmp_path / "life-record-validation.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        response = client.post(
            "/v1/life-records",
            json=_payload(entry_date="2026-02-30"),
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "bad-date"},
        )
        assert response.status_code == 400
        invalid_timezone = client.post(
            "/v1/life-records",
            json=_payload(timezone="Mars/NoPlace"),
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "bad-timezone"},
        )
        assert invalid_timezone.status_code == 400
        partial_range = client.get("/v1/life-records?start_date=2026-11-29")
        assert partial_range.status_code == 400


def test_life_record_conversation_use_is_explicit_versioned_and_idempotent(tmp_path) -> None:
    database = tmp_path / "life-record-consent.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        record = client.post(
            "/v1/life-records",
            json=_payload(conversation_use_enabled=True),
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "consent-create"},
        )
        assert record.status_code == 201
        assert record.json()["conversation_use_enabled"] is True

        opt_out_body = {
            **_payload(content="授权已撤销"),
            "revision": record.json()["revision"],
            "conversation_use_enabled": False,
        }
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "consent-revoke"}
        revoked = client.put(
            f"/v1/life-records/{record.json()['id']}", json=opt_out_body, headers=headers
        )
        assert revoked.status_code == 200
        assert revoked.json()["conversation_use_enabled"] is False
        assert revoked.json()["revision"] == 2
        assert client.put(
            f"/v1/life-records/{record.json()['id']}", json=opt_out_body, headers=headers
        ).json() == revoked.json()

        legacy_client_update = client.put(
            f"/v1/life-records/{record.json()['id']}",
            json={**_payload(content="旧客户端更正"), "revision": 2},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "consent-legacy-update"},
        )
        assert legacy_client_update.status_code == 200
        assert legacy_client_update.json()["conversation_use_enabled"] is False


def test_conversation_retrieval_uses_only_relevant_authorized_records(tmp_path) -> None:
    from app.life_records import retrieve_conversation_life_records

    database = tmp_path / "life-record-retrieval.db"
    connection = open_database(database)
    try:
        migrate(connection)
        records = [
            ("allowed-match", "2026-11-29", "Asia/Shanghai", "考试安排", "操作系统考试安排在十二月五日。", 1),
            ("denied-match", "2026-11-29", "Asia/Shanghai", "考试安排", "另一门考试安排在十二月六日。", 0),
            ("allowed-unrelated", "2026-11-28", "Asia/Shanghai", "晚餐", "周末打算和朋友吃火锅。", 1),
            ("allowed-older", "2026-11-27", "Asia/Shanghai", "学习目标", "本周复习数据结构。", 1),
        ]
        connection.executemany(
            "INSERT INTO life_records(id,entry_date,timezone,title,content,conversation_use_enabled,"
            "revision,created_at,updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
            [
                (*record, NOW.isoformat(), NOW.isoformat())
                for record in records
            ],
        )

        relevant = retrieve_conversation_life_records(
            connection,
            query="操作系统考试安排是什么时候",
        )
        assert [item["source_id"] for item in relevant] == ["allowed-match"]
        assert "十二月五日" in relevant[0]["content"]
        assert "denied-match" not in {item["source_id"] for item in relevant}
        assert "allowed-unrelated" not in {item["source_id"] for item in relevant}

        recalled = retrieve_conversation_life_records(
            connection,
            query="你记得我吗",
            max_hits=2,
        )
        assert [item["source_id"] for item in recalled] == [
            "allowed-match",
            "allowed-unrelated",
        ]
        full_context = retrieve_conversation_life_records(
            connection,
            query="操作系统考试安排是什么时候",
            include_unapproved_records=True,
        )
        assert {item["source_id"] for item in full_context} >= {
            "allowed-match",
            "denied-match",
        }
        assert retrieve_conversation_life_records(
            connection,
            query="操作系统考试安排是什么时候",
            max_characters=10,
        ) == []
    finally:
        connection.close()

