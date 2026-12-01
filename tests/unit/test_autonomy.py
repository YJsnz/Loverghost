from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.intentions import create_intention, feedback_score_adjustment, process_due_intentions
from app.autonomy.policy import NotificationContext, notification_gate
from app.clock import FakeClock
from app.main import create_app
from app.storage.db import migrate, open_database
from autonomy_test_support import configured_worker


PASSWORD = "合成测试密码-自主行为abc"
NOW = datetime(2026, 5, 1, 12, tzinfo=timezone.utc)


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _login(client: TestClient) -> str:
    response = client.post("/v1/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def _create_due_intention(path, now: datetime, *, key: str = "intent-create") -> dict:
    connection = open_database(path)
    try:
        return create_intention(
            connection,
            title="复习考试安排",
            goal="到期时提醒我检查复习计划",
            scope={"kind": "local_reminder"},
            due_at=(now + timedelta(minutes=5)).isoformat(),
            expires_at=None,
            priority=2,
            idempotency_key=key,
            now=now,
        )
    finally:
        connection.close()


def test_intention_api_is_protected_idempotent_and_revision_guarded(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/intentions").status_code == 401
        assert client.get("/v1/intentions/unknown").status_code == 401
        csrf = _login(client)
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "create-intention-1"}
        payload = {
            "title": "复习考试",
            "goal": "到期时提示我检查计划",
            "scope": {"kind": "local_reminder"},
            "due_at": "2026-05-01T12:05:00+00:00",
            "priority": 3,
        }
        created = client.post("/v1/intentions", json=payload, headers=headers)
        assert created.status_code == 201
        assert created.json()["status"] == "proposed"
        assert created.json()["revision"] == 1
        assert client.post("/v1/intentions", json=payload, headers=headers).json()["id"] == created.json()["id"]
        conflict = client.post(
            "/v1/intentions",
            json={**payload, "goal": "其他目标"},
            headers=headers,
        )
        assert conflict.status_code == 409
        started = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 1, "action": "start"},
            headers={**headers, "Idempotency-Key": "start-intention-1"},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "ready"
        assert started.json()["revision"] == 2
        replay = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 1, "action": "start"},
            headers={**headers, "Idempotency-Key": "start-intention-1"},
        )
        assert replay.status_code == 200
        assert replay.json()["revision"] == 2
        stale = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 1, "action": "cancel"},
            headers={**headers, "Idempotency-Key": "cancel-stale"},
        )
        assert stale.status_code == 409
        paused = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 2, "action": "pause"},
            headers={**headers, "Idempotency-Key": "pause-intention"},
        )
        assert paused.json()["status"] == "paused"
        resumed = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 3, "action": "resume"},
            headers={**headers, "Idempotency-Key": "resume-intention"},
        )
        assert resumed.json()["status"] == "ready"
        completed = client.post(
            f"/v1/intentions/{created.json()['id']}/transition",
            json={"revision": 4, "action": "complete"},
            headers={**headers, "Idempotency-Key": "complete-intention"},
        )
        assert completed.json()["status"] == "succeeded"
        assert completed.json()["evidence"][0]["kind"] == "explicit_user_completion"
        archived = client.get(f"/v1/intentions/{created.json()['id']}")
        assert archived.status_code == 200
        assert archived.headers["cache-control"] == "no-store"
        assert archived.json()["status"] == "succeeded"
        assert client.get("/v1/intentions/missing-intention").status_code == 404
        connection = open_database(database)
        try:
            history = list(
                connection.execute(
                    "SELECT previous_status,status,revision,record_kind FROM life_status_history "
                    "WHERE subject_type='intention' AND subject_id=? ORDER BY revision",
                    (created.json()["id"],),
                )
            )
            assert [tuple(row) for row in history] == [
                (None, "proposed", 1, "created"),
                ("proposed", "ready", 2, "changed"),
                ("ready", "paused", 3, "changed"),
                ("paused", "ready", 4, "changed"),
                ("ready", "succeeded", 5, "changed"),
            ]
        finally:
            connection.close()
        assert client.get("/v1/intentions").json()["intentions"] == []


def test_user_intention_edit_is_protected_idempotent_versioned_and_withdraws_old_notice(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        payload = {
            "revision": 1,
            "title": "复习期末考试",
            "goal": "每周复习两章并检查进度",
            "due_at": "2026-05-03T09:00:00+08:00",
            "expires_at": None,
            "priority": 4,
        }
        assert client.put(
            "/v1/intentions/missing-item",
            json=payload,
            headers={"Idempotency-Key": "unauthenticated-edit"},
        ).status_code == 401
        csrf = _login(client)
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "create-editable-intention"}
        created = client.post(
            "/v1/intentions",
            json={
                "title": "复习考试",
                "goal": "检查复习计划",
                "scope": {"kind": "local_reminder"},
                "due_at": "2026-05-02T09:00:00+08:00",
                "priority": 2,
            },
            headers=headers,
        )
        assert created.status_code == 201
        intention_id = created.json()["id"]
        assert client.put(
            f"/v1/intentions/{intention_id}",
            json=payload,
            headers={"Idempotency-Key": "bad-csrf-edit"},
        ).status_code == 403

        edit_headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "edit-intention-proposed"}
        updated = client.put(
            f"/v1/intentions/{intention_id}", json=payload, headers=edit_headers
        )
        assert updated.status_code == 200
        assert updated.json()["title"] == payload["title"]
        assert updated.json()["goal"] == payload["goal"]
        assert updated.json()["status"] == "proposed"
        assert updated.json()["revision"] == 2
        assert datetime.fromisoformat(updated.json()["due_at"]) == datetime(
            2026, 5, 3, 1, tzinfo=timezone.utc
        )
        assert client.put(
            f"/v1/intentions/{intention_id}", json=payload, headers=edit_headers
        ).json() == updated.json()
        assert client.put(
            f"/v1/intentions/{intention_id}",
            json={**payload, "goal": "另一个目标"},
            headers=edit_headers,
        ).status_code == 409
        assert client.put(
            f"/v1/intentions/{intention_id}",
            json={**payload, "revision": 1},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "stale-intention-edit"},
        ).status_code == 409

        started = client.post(
            f"/v1/intentions/{intention_id}/transition",
            json={"revision": 2, "action": "start"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "start-editable-intention"},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "ready"
        connection = open_database(database)
        try:
            connection.execute(
                "INSERT INTO actions(id,intention_id,kind,reason_code,evidence_json,decision_json,status,created_at) "
                "VALUES ('edit-action',?,'notify','scheduled_reminder','[]','{}','pending',?)",
                (intention_id, NOW.isoformat()),
            )
            connection.execute(
                "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
                "VALUES ('edit-outbox','edit-action','web','primary','{}','pending',?,?)",
                (NOW.isoformat(), NOW.isoformat()),
            )
            connection.commit()
        finally:
            connection.close()

        next_payload = {
            **payload,
            "revision": 3,
            "title": "每周复习期末考试",
            "due_at": "2026-05-05T10:00:00+08:00",
        }
        ready_edit = client.put(
            f"/v1/intentions/{intention_id}",
            json=next_payload,
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "edit-intention-ready"},
        )
        assert ready_edit.status_code == 200
        assert ready_edit.json()["status"] == "ready"
        assert ready_edit.json()["revision"] == 4
        assert datetime.fromisoformat(ready_edit.json()["next_run_at"]) == datetime(
            2026, 5, 5, 2, tzinfo=timezone.utc
        )
        connection = open_database(database)
        try:
            assert connection.execute(
                "SELECT status FROM actions WHERE id='edit-action'"
            ).fetchone()[0] == "cancelled"
            assert connection.execute(
                "SELECT status FROM outbox WHERE id='edit-outbox'"
            ).fetchone()[0] == "cancelled"
            assert connection.execute(
                "SELECT COUNT(*) FROM audit_log WHERE object_id=? AND operation='intention.updated'",
                (intention_id,),
            ).fetchone()[0] == 2
        finally:
            connection.close()
        paused = client.post(
            f"/v1/intentions/{intention_id}/transition",
            json={"revision": 4, "action": "pause"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pause-editable-intention"},
        )
        assert paused.status_code == 200
        paused_edit = client.put(
            f"/v1/intentions/{intention_id}",
            json={**next_payload, "revision": 5, "goal": "暂停期间更新目标描述"},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "edit-paused-intention"},
        )
        assert paused_edit.status_code == 200
        assert paused_edit.json()["status"] == "paused"
        assert paused_edit.json()["revision"] == 6
        assert paused_edit.json()["next_run_at"] is None

        connection = open_database(database)
        try:
            assert connection.execute(
                "SELECT COUNT(*) FROM audit_log WHERE object_id=? AND operation='intention.updated'",
                (intention_id,),
            ).fetchone()[0] == 3
            connection.execute("UPDATE intentions SET origin='autonomous' WHERE id=?", (intention_id,))
            connection.commit()
        finally:
            connection.close()
        assert client.put(
            f"/v1/intentions/{intention_id}",
            json={**next_payload, "revision": 6},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "edit-autonomous-intention"},
        ).status_code == 409

        running = client.post(
            "/v1/intentions",
            json={
                "title": "不可编辑的执行任务",
                "goal": "仅用于状态保护测试",
                "scope": {"kind": "local_reminder"},
                "due_at": None,
                "priority": 1,
            },
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "create-running-test-item"},
        )
        running_id = running.json()["id"]
        connection = open_database(database)
        try:
            connection.execute("UPDATE intentions SET status='running' WHERE id=?", (running_id,))
            connection.commit()
        finally:
            connection.close()
        assert client.put(
            f"/v1/intentions/{running_id}",
            json={**payload, "revision": 1},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "edit-running-intention"},
        ).status_code == 409


def test_cancellation_withdraws_pending_outbox_and_terminal_intent_cannot_resume(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    intention = _create_due_intention(database, NOW, key="cancel-outbox-intention")
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        ready = transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="start-cancel-outbox",
            now=NOW,
        )
        connection.execute(
            "INSERT INTO actions(id,intention_id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('action-cancel',?,'notify','scheduled_reminder','[]','{}','pending',?)",
            (intention["id"], NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
            "VALUES ('outbox-cancel','action-cancel','web','primary','{}','pending',?,?)",
            (NOW.isoformat(), NOW.isoformat()),
        )
        cancelled = transition_intention(
            connection,
            intention_id=intention["id"],
            revision=ready["revision"],
            action="cancel",
            idempotency_key="cancel-outbox",
            now=NOW,
        )
        assert cancelled["status"] == "cancelled"
        assert connection.execute("SELECT status FROM outbox WHERE id='outbox-cancel'").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM actions WHERE id='action-cancel'").fetchone()[0] == "cancelled"
        try:
            transition_intention(
                connection,
                intention_id=intention["id"],
                revision=cancelled["revision"],
                action="resume",
                idempotency_key="try-revive-cancelled",
                now=NOW,
            )
        except ValueError:
            pass
        else:
            raise AssertionError("cancelled intentions must not be revived")
    finally:
        connection.close()


def test_fake_clock_scheduler_records_due_once_without_claiming_execution(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    clock = FakeClock(NOW)
    intention = _create_due_intention(database, NOW)
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        ready = transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="start-before-schedule",
            now=clock.now(),
        )
        assert ready["status"] == "ready"
    finally:
        connection.close()
    scheduler = configured_worker(database, clock, enabled=True, tick_seconds=180)
    assert scheduler.run_once() == 0
    clock.advance(minutes=6)
    assert scheduler.run_once() == 1
    assert scheduler.run_once() == 0

    connection = open_database(database)
    try:
        row = connection.execute("SELECT status,revision FROM intentions WHERE id=?", (intention["id"],)).fetchone()
        assert tuple(row) == ("waiting", 3)
        actions = list(connection.execute("SELECT id,status,decision_json FROM actions WHERE intention_id=?", (intention["id"],)))
        assert len(actions) == 1
        assert actions[0]["status"] == "prepared"
        decision = json.loads(actions[0]["decision_json"])
        assert decision["goal_executed"] is False
        assert decision["message_sent"] is False
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()

    restarted = open_database(database)
    try:
        assert restarted.execute("SELECT status FROM intentions WHERE id=?", (intention["id"],)).fetchone()[0] == "waiting"
    finally:
        restarted.close()


def test_scheduler_is_inert_when_autonomy_is_disabled_and_expires_deterministically(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    intention = _create_due_intention(database, NOW, key="due-but-disabled")
    clock = FakeClock(NOW + timedelta(minutes=6))
    assert configured_worker(database, clock, enabled=False).run_once() == 0
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM intentions WHERE id=?", (intention["id"],)).fetchone()[0] == "proposed"
        assert connection.execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 0
        connection.execute(
            "UPDATE intentions SET status='ready',expires_at=? WHERE id=?",
            ((NOW + timedelta(minutes=1)).isoformat(), intention["id"]),
        )
        assert process_due_intentions(connection, now=clock.now(), autonomy_enabled=True) == 0
        assert connection.execute("SELECT status FROM intentions WHERE id=?", (intention["id"],)).fetchone()[0] == "expired"
    finally:
        connection.close()


def test_authorized_intention_reminder_waits_one_tick_then_delivers_to_local_web(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    clock = FakeClock(NOW)
    intention = _create_due_intention(database, NOW)
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="start-local-notice",
            now=NOW,
        )
    finally:
        connection.close()
    scheduler = configured_worker(
        database,
        clock,
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    clock.advance(minutes=6)
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "pending"
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()
    assert scheduler.run_once() == 1
    assert scheduler.run_once() == 0
    connection = open_database(database)
    try:
        outbox = connection.execute("SELECT status,message_id FROM outbox").fetchone()
        assert outbox["status"] == "sent"
        message = connection.execute(
            "SELECT role,channel,content FROM messages WHERE id=?", (outbox["message_id"],)
        ).fetchone()
        assert tuple(message) == (
            "assistant",
            "web",
            "到期提醒：复习考试安排。请检查当前状态；系统没有执行该目标。",
        )
        history = connection.execute(
            "SELECT action_id FROM outbox WHERE message_id=?", (outbox["message_id"],)
        ).fetchone()
        assert history["action_id"] is not None
        decision = json.loads(
            connection.execute(
                "SELECT decision_json FROM actions WHERE id=?", (history["action_id"],)
            ).fetchone()[0]
        )
        assert decision["message_sent"] == 1
        assert connection.execute("SELECT COUNT(*) FROM outbox WHERE channel!='web'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1
    finally:
        connection.close()


def test_scheduler_competes_due_reminders_and_processes_one_at_a_time(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    first = _create_due_intention(database, NOW, key="competing-reminder-low")
    second = _create_due_intention(database, NOW, key="competing-reminder-high")
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        for identity, key in ((first['id'], 'start-reminder-low'), (second['id'], 'start-reminder-high')):
            transition_intention(
                connection,
                intention_id=identity,
                revision=1,
                action="start",
                idempotency_key=key,
                now=NOW,
            )
        connection.execute("UPDATE intentions SET priority=4 WHERE id=?", (second['id'],))
    finally:
        connection.close()

    clock = FakeClock(NOW)
    scheduler = configured_worker(
        database,
        clock,
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    clock.advance(minutes=6)
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT status FROM intentions WHERE id=?", (second['id'],)
        ).fetchone()[0] == 'waiting'
        assert connection.execute(
            "SELECT status FROM intentions WHERE id=?", (first['id'],)
        ).fetchone()[0] == 'ready'
    finally:
        connection.close()

    assert scheduler.run_once() == 2  # Deliver the first local notice, then process the next due item.
    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM intentions WHERE status='waiting'"
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM cognitive_decisions WHERE action='intention_reminder'"
        ).fetchone()[0] == 2
    finally:
        connection.close()


def test_user_cancellation_is_rechecked_before_local_outbox_delivery(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    clock = FakeClock(NOW)
    intention = _create_due_intention(database, NOW, key="cancel-pending-local-notice")
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="start-before-local-cancel",
            now=NOW,
        )
    finally:
        connection.close()
    scheduler = configured_worker(
        database,
        clock,
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    clock.advance(minutes=6)
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        waiting = connection.execute(
            "SELECT revision FROM intentions WHERE id=?", (intention["id"],)
        ).fetchone()[0]
        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=waiting,
            action="cancel",
            idempotency_key="cancel-before-local-send",
            now=clock.now(),
        )
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
    finally:
        connection.close()
    assert scheduler.run_once() == 0
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()


def test_silent_tick_does_not_create_followup_action_or_negative_feedback(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    scheduler = configured_worker(
        database,
        FakeClock(NOW),
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    assert scheduler.run_once() == 0
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 0
    finally:
        connection.close()


def test_notification_policy_enforces_every_hard_gate_and_timezone() -> None:
    base = NotificationContext(
        autonomy_enabled=True,
        category_allowed=True,
        category_stopped=False,
        quiet_start="22:30",
        quiet_end="08:00",
        timezone="Asia/Shanghai",
        daily_sent=0,
        max_daily=2,
        minutes_since_last=180,
        minimum_interval_minutes=120,
        budget_available_micro=100,
        estimated_cost_micro=10,
    )
    assert notification_gate(NOW, base) == "allowed"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "autonomy_enabled": False})) == "autonomy_disabled"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "category_allowed": False})) == "category_not_authorized"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "category_stopped": True})) == "category_stopped_by_user"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "daily_sent": 2})) == "daily_limit"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "minutes_since_last": 3})) == "minimum_interval"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "estimated_cost_micro": 101})) == "budget_exhausted"
    assert notification_gate(NOW, base.__class__(**{**base.__dict__, "budget_available_micro": None})) == "budget_unknown"
    quiet_now = datetime(2026, 5, 1, 15, tzinfo=timezone.utc)
    assert notification_gate(quiet_now, base) == "quiet_hours"


def test_due_intention_quiet_hours_records_denial_without_outbox(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    late_now = datetime(2026, 5, 1, 15, tzinfo=timezone.utc)
    intention = _create_due_intention(database, late_now, key="quiet-intention")
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="start-quiet-intention",
            now=late_now,
        )
    finally:
        connection.close()
    scheduler = configured_worker(
        database,
        FakeClock(late_now + timedelta(minutes=6)),
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        action = connection.execute(
            "SELECT reason_code,decision_json,status FROM actions WHERE intention_id=?",
            (intention["id"],),
        ).fetchone()
        assert action["reason_code"] == "quiet_hours"
        assert action["status"] == "prepared"
        assert json.loads(action["decision_json"])["reason_code"] == "quiet_hours"
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_stop_feedback_idempotently_blocks_action_category(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    connection = open_database(database)
    try:
        connection.execute(
            "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('action-1','notify', 'scheduled_reminder','[]',?,'prepared',?)",
            (json.dumps({"category": "reminder"}), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('action-2','notify', 'scheduled_reminder','[]',?,'pending',?)",
            (json.dumps({"category": "reminder"}), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
            "VALUES ('outbox-2','action-2','web','primary','{}','pending',?,?)",
            (NOW.isoformat(), NOW.isoformat()),
        )
        from app.autonomy.intentions import record_feedback

        first = record_feedback(
            connection,
            action_id="action-1",
            kind="stop",
            idempotency_key="feedback-stop-1",
            now=NOW,
        )
        replay = record_feedback(
            connection,
            action_id="action-1",
            kind="stop",
            idempotency_key="feedback-stop-1",
            now=NOW,
        )
        assert replay == first
        assert connection.execute(
            "SELECT category FROM autonomy_category_blocks WHERE source_feedback_id=?",
            (first["id"],),
        ).fetchone()[0] == "reminder"
        assert connection.execute("SELECT status FROM outbox WHERE id='outbox-2'").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT status FROM actions WHERE id='action-2'").fetchone()[0] == "cancelled"
        from app.emotion.continuity import get_affective_state

        affect = get_affective_state(connection, now=NOW)
        assert affect.last_tone == "boundary"
        assert affect.last_source_key == f"feedback:{first['id']}"
        assert connection.execute("SELECT count(*) FROM affective_sources").fetchone()[0] == 1
    finally:
        connection.close()


def test_explicit_helpful_and_irrelevant_feedback_adjust_expression_tone(tmp_path) -> None:
    from app.autonomy.intentions import record_feedback
    from app.emotion.continuity import get_affective_state

    database = tmp_path / "feedback-tone.db"
    _database(database)
    connection = open_database(database)
    try:
        for action_id, kind, expected_tone in (
            ("helpful-action", "helpful", "warm"),
            ("irrelevant-action", "irrelevant", "neutral"),
        ):
            connection.execute(
                "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
                "VALUES (?, 'notify','test','[]',?,'sent',?)",
                (action_id, json.dumps({"category": "cognitive_share"}), NOW.isoformat()),
            )
            record_feedback(
                connection, action_id=action_id, kind=kind,
                idempotency_key=f"key-{action_id}", now=NOW,
            )
            state = get_affective_state(connection, now=NOW)
            assert state.last_tone == expected_tone
            assert state.last_source_key.startswith("feedback:")
    finally:
        connection.close()


def test_feedback_adjustment_waits_for_ten_samples_and_is_time_segmented(tmp_path) -> None:
    from app.autonomy.intentions import record_feedback

    database = tmp_path / "lifeagent.db"
    _database(database)
    connection = open_database(database)
    try:
        def submit(category: str, kind: str, number: int) -> None:
            action_id = f"feedback-{category}-{number}"
            decision = {"category": category, "time_segment": "morning"}
            connection.execute(
                "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
                "VALUES (?, 'notify','test','[]',?,'prepared',?)",
                (action_id, json.dumps(decision), NOW.isoformat()),
            )
            record_feedback(
                connection,
                action_id=action_id,
                kind=kind,
                idempotency_key=f"{action_id}-key",
                now=NOW,
            )

        for number in range(1, 10):
            submit("helpful", "helpful", number)
        assert feedback_score_adjustment(
            connection, category="helpful", time_segment="morning"
        ) == 0.0
        submit("helpful", "helpful", 10)
        helpful_adjustment = feedback_score_adjustment(
            connection, category="helpful", time_segment="morning"
        )
        assert 0 < helpful_adjustment <= 0.1
        assert feedback_score_adjustment(
            connection, category="helpful", time_segment="evening"
        ) == 0.0

        for number in range(1, 11):
            submit("noisy", "disturbing", number)
        noisy_adjustment = feedback_score_adjustment(
            connection, category="noisy", time_segment="morning"
        )
        assert -0.1 <= noisy_adjustment < 0
        assert connection.execute(
            "SELECT sample_count FROM autonomy_feedback_stats WHERE category='noisy' AND time_segment='morning'"
        ).fetchone()[0] == 10
    finally:
        connection.close()


def test_negative_feedback_below_threshold_blocks_local_reminder(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    intention = _create_due_intention(database, NOW, key="low-score-reminder")
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="low-score-start",
            now=NOW,
        )
        connection.execute(
            "INSERT INTO autonomy_feedback_stats(category,time_segment,alpha,beta,sample_count,updated_at) "
            "VALUES ('intention_reminder','evening',1,11,10,?)",
            (NOW.isoformat(),),
        )
    finally:
        connection.close()
    clock = FakeClock(NOW + timedelta(minutes=6))
    scheduler = configured_worker(
        database,
        clock,
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        action = connection.execute(
            "SELECT score,reason_code,decision_json,status FROM actions WHERE intention_id=?",
            (intention["id"],),
        ).fetchone()
        assert action["reason_code"] == "score_below_threshold"
        assert action["status"] == "prepared"
        assert action["score"] < 0.45
        assert json.loads(action["decision_json"])["goal_executed"] is False
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_negative_feedback_is_rechecked_before_pending_notice_delivery(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    intention = _create_due_intention(database, NOW, key="late-negative-feedback")
    clock = FakeClock(NOW + timedelta(minutes=6))
    scheduler = configured_worker(
        database,
        clock,
        enabled=True,
        allowed_categories=("intention_reminder",),
        budget_available_micro=100,
    )
    connection = open_database(database)
    try:
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="late-negative-start",
            now=NOW,
        )
    finally:
        connection.close()
    assert scheduler.run_once() == 1
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "pending"
        connection.execute(
            "INSERT INTO autonomy_feedback_stats(category,time_segment,alpha,beta,sample_count,updated_at) "
            "VALUES ('intention_reminder','evening',1,11,10,?)",
            (clock.now().isoformat(),),
        )
    finally:
        connection.close()

    assert scheduler.run_once() == 0
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        action = connection.execute(
            "SELECT status,reason_code FROM actions WHERE intention_id=?", (intention["id"],)
        ).fetchone()
        assert tuple(action) == ("denied", "score_below_threshold")
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()


def test_feedback_api_requires_csrf_and_replays_same_feedback(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _database(database)
    connection = open_database(database)
    try:
        connection.execute(
            "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('feedback-action','prepare','intention_due','[]','{}','prepared',?)",
            (NOW.isoformat(),),
        )
    finally:
        connection.close()
    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        csrf = _login(client)
        payload = {"action_id": "feedback-action", "kind": "helpful"}
        denied = client.post(
            "/v1/feedback",
            json=payload,
            headers={"Idempotency-Key": "feedback-api-key"},
        )
        assert denied.status_code == 403
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "feedback-api-key"}
        created = client.post("/v1/feedback", json=payload, headers=headers)
        replay = client.post("/v1/feedback", json=payload, headers=headers)
        assert created.status_code == 201
        assert replay.status_code == 201
        assert replay.json() == created.json()


def test_authorized_learning_candidate_starts_only_the_selected_task_locally(tmp_path) -> None:
    from app.autonomy.preferences import (
        AutonomyProfile,
        AutonomyProfileUpdate,
        get_autonomy_profile,
        update_autonomy_profile,
    )
    from app.autonomy.worker import AutonomyWorker
    from app.growth.learning import create_learning_task
    from app.settings import load_settings

    database = tmp_path / "autonomy-learning-candidate.db"
    _database(database)
    base = load_settings()
    settings = base.model_copy(
        update={
            "autonomy": base.autonomy.model_copy(
                update={"enabled": True, "allowed_categories": ["learning_practice"]}
            ),
            "learning": base.learning.model_copy(update={"enabled": True, "max_tasks_daily": 1}),
        }
    )
    connection = open_database(database)
    try:
        initial = get_autonomy_profile(connection, settings=settings)
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=initial.ceiling_fingerprint,
                profile=AutonomyProfile(
                    autonomy_enabled=True,
                    allowed_categories=["learning_practice"],
                    max_nonessential_messages_daily=1,
                    minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
                ),
            ),
            settings=settings,
            now=NOW,
        )
        task = create_learning_task(
            connection,
            goal="整理一份已经登记的练习任务",
            goal_value=1.0,
            knowledge_gap=1.0,
            loss_previous=0.0,
            loss_recent=0.0,
            estimated_cost_micro=100,
            idempotency_key="autonomy-learning-task",
            now=NOW,
        )
        connection.execute(
            "INSERT INTO cognitive_drives VALUES (1,0.1,0.1,0.8,1.0,0.0,0.9,?)",
            (NOW.isoformat(),),
        )
    finally:
        connection.close()

    worker = AutonomyWorker(database, FakeClock(NOW), enabled=True, settings=settings)
    assert worker.run_once() == 0
    assert worker._cognitive_choice == {
        "action": "learning_practice",
        "reason_code": "learning_task_selected_by_competition",
        "learning_task_id": task["id"],
    }
    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT status FROM learning_tasks WHERE id=?", (task["id"],)
        ).fetchone()[0] == "active"
        assert connection.execute(
            "SELECT learning_task_id FROM cognitive_decisions WHERE action='learning_practice'"
        ).fetchone()[0] == task["id"]
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM tool_runs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_learning_start_rechecks_policy_revision_inside_start_transaction(tmp_path, monkeypatch) -> None:
    from app.autonomy.preferences import (
        AutonomyProfile,
        AutonomyProfileUpdate,
        get_autonomy_profile,
        update_autonomy_profile,
    )
    from app.autonomy import worker as worker_module
    from app.growth.learning import create_learning_task
    from app.settings import load_settings

    database = tmp_path / "autonomy-learning-policy-race.db"
    _database(database)
    base = load_settings()
    settings = base.model_copy(
        update={
            "autonomy": base.autonomy.model_copy(
                update={"enabled": True, "allowed_categories": ["learning_practice"]}
            ),
            "learning": base.learning.model_copy(update={"enabled": True, "max_tasks_daily": 1}),
        }
    )
    connection = open_database(database)
    try:
        initial = get_autonomy_profile(connection, settings=settings)
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=initial.ceiling_fingerprint,
                profile=AutonomyProfile(
                    autonomy_enabled=True,
                    allowed_categories=["learning_practice"],
                    max_nonessential_messages_daily=1,
                    minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
                ),
            ),
            settings=settings,
            now=NOW,
        )
        task = create_learning_task(
            connection,
            goal="竞态下的合成学习任务",
            goal_value=1.0,
            knowledge_gap=1.0,
            loss_previous=0.0,
            loss_recent=0.0,
            estimated_cost_micro=100,
            idempotency_key="autonomy-learning-policy-race",
            now=NOW,
        )
        connection.execute(
            "INSERT INTO cognitive_drives VALUES (1,0.1,0.1,0.8,1.0,0.0,0.9,?)",
            (NOW.isoformat(),),
        )
    finally:
        connection.close()

    original_get_profile = worker_module.get_autonomy_profile
    reads = 0

    def change_revision_at_start(connection, **kwargs):
        nonlocal reads
        reads += 1
        snapshot = original_get_profile(connection, **kwargs)
        if reads == 3:
            return snapshot.model_copy(update={"revision": snapshot.revision + 1})
        return snapshot

    monkeypatch.setattr(worker_module, "get_autonomy_profile", change_revision_at_start)
    worker = worker_module.AutonomyWorker(database, FakeClock(NOW), enabled=True, settings=settings)
    assert worker.run_once() == 0
    assert reads >= 3
    assert worker._cognitive_choice == {
        "action": "wait",
        "reason_code": "learning_task_start_blocked",
    }
    connection = open_database(database)
    try:
        assert connection.execute(
            "SELECT status FROM learning_tasks WHERE id=?", (task["id"],)
        ).fetchone()[0] == "proposed"
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM tool_runs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()
