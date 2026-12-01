from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.intentions import create_intention, transition_intention
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    AutonomyProfileViolation,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.clock import FakeClock
from app.autonomy.worker import AutonomyWorker
from app.main import create_app
from app.settings import load_settings
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
PASSWORD = "Synthetic-Autonomy-Profile-Test"


def _settings(*, categories: list[str] | None = None, wechat: bool = False):
    base = load_settings()
    return base.model_copy(
        update={
            "autonomy": base.autonomy.model_copy(
                update={
                    "enabled": True,
                    "allowed_categories": categories or ["intention_reminder", "cognitive_share"],
                    "max_nonessential_messages_daily": 2,
                    "min_message_interval_minutes": 120,
                }
            ),
            "channels": base.channels.model_copy(
                update={
                    "wechat_enabled": wechat,
                    "wechat_proactive_enabled": wechat,
                }
            ),
        }
    )


def _database(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()


def _profile(
    *,
    enabled: bool = True,
    categories: list[str] | None = None,
    wechat: bool = False,
    quiet_start: str = "22:30",
    quiet_end: str = "08:00",
    max_research_tasks_daily: int | None = None,
):
    return AutonomyProfile(
        autonomy_enabled=enabled,
        allowed_categories=categories or ["intention_reminder"],
        max_nonessential_messages_daily=1,
        minimum_interval_minutes=180,
        quiet_start=quiet_start,
        quiet_end=quiet_end,
        max_research_tasks_daily=max_research_tasks_daily,
        wechat_proactive_enabled=wechat,
    )


def test_calendar_reminder_can_be_authorized_as_its_own_wechat_category() -> None:
    settings = _settings(categories=["calendar_reminder"], wechat=True)
    profile = _profile(categories=["calendar_reminder"], wechat=True)
    assert profile.allowed_categories == ["calendar_reminder"]
    assert profile.wechat_proactive_enabled is True
    assert "calendar_reminder" in settings.autonomy.allowed_categories


def test_profile_api_requires_auth_and_csrf_and_persists_revision_across_restart(tmp_path) -> None:
    database = tmp_path / "autonomy-profile.db"
    _database(database)
    settings = _settings()

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        assert client.get("/v1/admin/autonomy-profile").status_code == 401
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        default = client.get("/v1/admin/autonomy-profile")
        assert default.status_code == 200
        assert default.headers["cache-control"] == "no-store"
        assert default.json()["state"] == "default"
        assert default.json()["effective"]["autonomy_enabled"] is False
        payload = {
            "revision": 0,
            "ceiling_fingerprint": default.json()["ceiling_fingerprint"],
            "profile": _profile().model_dump(),
        }
        no_csrf = client.put("/v1/admin/autonomy-profile", json=payload)
        assert no_csrf.status_code == 403
        saved = client.put(
            "/v1/admin/autonomy-profile",
            json=payload,
            headers={"X-CSRF-Token": csrf},
        )
        assert saved.status_code == 200
        assert saved.headers["cache-control"] == "no-store"
        assert saved.json()["revision"] == 1
        assert saved.json()["state"] == "configured"
        assert saved.json()["effective"]["autonomy_enabled"] is True
        assert saved.json()["effective"]["allowed_categories"] == ["intention_reminder"]
        stale = client.put(
            "/v1/admin/autonomy-profile",
            json=payload,
            headers={"X-CSRF-Token": csrf},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "profile_revision_conflict"

    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        restored = client.get("/v1/admin/autonomy-profile").json()
        assert restored["revision"] == 1
        assert restored["effective"]["autonomy_enabled"] is True
        connection = open_database(database)
        try:
            assert connection.execute(
                "SELECT COUNT(*) FROM audit_log WHERE operation='autonomy.profile.updated'"
            ).fetchone()[0] == 1
        finally:
            connection.close()


def test_server_limits_reject_expansion_and_research_without_both_capabilities(tmp_path) -> None:
    database = tmp_path / "autonomy-limits.db"
    _database(database)
    settings = _settings(categories=["intention_reminder", "cognitive_research"])
    with TestClient(create_app(settings=settings, db_path=database, clock=FakeClock(NOW))) as client:
        csrf = client.post("/v1/auth/login", json={"password": PASSWORD}).json()["csrf_token"]
        fingerprint = client.get("/v1/admin/autonomy-profile").json()["ceiling_fingerprint"]
        base = _profile().model_dump()
        for changed, code in (
            ({"max_nonessential_messages_daily": 3}, "daily_limit_exceeds_server_cap"),
            ({"minimum_interval_minutes": 30}, "message_interval_below_server_floor"),
            ({"quiet_start": "23:00"}, "quiet_hours_below_server_floor"),
            ({"max_research_tasks_daily": 1}, "research_daily_limit_exceeds_server_cap"),
            ({"allowed_categories": ["cognitive_research"]}, "category_not_server_allowed"),
            ({"allowed_categories": ["learning_practice"]}, "category_not_server_allowed"),
            ({"daily_model_budget_micro": settings.budget.daily_micro + 1}, "daily_budget_exceeds_server_cap"),
            ({"monthly_model_budget_micro": settings.budget.monthly_micro + 1}, "monthly_budget_exceeds_server_cap"),
        ):
            response = client.put(
                "/v1/admin/autonomy-profile",
                json={
                    "revision": 0,
                    "ceiling_fingerprint": fingerprint,
                    "profile": {**base, **changed},
                },
                headers={"X-CSRF-Token": csrf},
            )
            assert response.status_code == 400
            assert response.json()["error"]["code"] == code


def test_personal_model_budgets_are_persisted_and_clamped_to_server_limits(tmp_path) -> None:
    database = tmp_path / "autonomy-budget-profile.db"
    _database(database)
    settings = _settings()
    connection = open_database(database)
    try:
        original = get_autonomy_profile(connection, settings=settings)
        profile = _profile().model_copy(update={
            "daily_model_budget_micro": settings.budget.daily_micro // 2,
            "monthly_model_budget_micro": settings.budget.monthly_micro // 2,
        })
        saved = update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0, ceiling_fingerprint=original.ceiling_fingerprint, profile=profile
            ),
            settings=settings,
            now=NOW,
        )
        assert saved.profile.daily_model_budget_micro == settings.budget.daily_micro // 2
        assert saved.profile.monthly_model_budget_micro == settings.budget.monthly_micro // 2
        assert saved.effective.daily_model_budget_micro == settings.budget.daily_micro // 2
        assert saved.effective.monthly_model_budget_micro == settings.budget.monthly_micro // 2
        restored = get_autonomy_profile(connection, settings=settings)
        assert restored.revision == 1
        assert restored.effective.daily_model_budget_micro == settings.budget.daily_micro // 2
        assert restored.effective.monthly_model_budget_micro == settings.budget.monthly_micro // 2
    finally:
        connection.close()


def test_personal_research_quota_is_capped_by_server_settings(tmp_path) -> None:
    database = tmp_path / "autonomy-research-quota.db"
    _database(database)
    base = _settings(categories=["intention_reminder", "cognitive_research"])
    settings = base.model_copy(
        update={
            "learning": base.learning.model_copy(update={"enabled": True, "max_tasks_daily": 3}),
            "web_read": base.web_read.model_copy(update={"enabled": True}),
        }
    )
    connection = open_database(database)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        assert current.limits.max_research_tasks_daily == 3
        saved = update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=_profile(
                    categories=["cognitive_research"],
                    max_research_tasks_daily=2,
                ),
            ),
            settings=settings,
            now=NOW,
        )
        assert saved.profile.max_research_tasks_daily == 2
        assert saved.effective.max_research_tasks_daily == 2
        try:
            update_autonomy_profile(
                connection,
                update=AutonomyProfileUpdate(
                    revision=saved.revision,
                    ceiling_fingerprint=current.ceiling_fingerprint,
                    profile=_profile(
                        categories=["cognitive_research"],
                        max_research_tasks_daily=4,
                    ),
                ),
                settings=settings,
                now=NOW,
            )
        except AutonomyProfileViolation as exc:
            assert exc.code == "research_daily_limit_exceeds_server_cap"
        else:
            raise AssertionError("personal research quota must not exceed the server cap")
    finally:
        connection.close()


def test_legacy_profile_without_personal_budgets_inherits_server_limits(tmp_path) -> None:
    database = tmp_path / "legacy-autonomy-profile.db"
    _database(database)
    settings = _settings()
    connection = open_database(database)
    try:
        fingerprint = get_autonomy_profile(connection, settings=settings).ceiling_fingerprint
        legacy_profile = {
            "autonomy_enabled": False,
            "allowed_categories": [],
            "max_nonessential_messages_daily": 0,
            "minimum_interval_minutes": settings.autonomy.min_message_interval_minutes,
            "wechat_proactive_enabled": False,
        }
        connection.execute(
            "INSERT INTO settings(key,value_json,revision,updated_at) VALUES (?,?,1,?)",
            (
                "autonomy.user_profile.v1",
                json.dumps({"version": 1, "ceiling_fingerprint": fingerprint, "profile": legacy_profile}),
                NOW.isoformat(),
            ),
        )
        snapshot = get_autonomy_profile(connection, settings=settings)
        assert snapshot.state == "configured"
        assert snapshot.profile.quiet_start == settings.autonomy.quiet_start
        assert snapshot.profile.quiet_end == settings.autonomy.quiet_end
        assert snapshot.effective.daily_model_budget_micro == settings.budget.daily_micro
        assert snapshot.effective.monthly_model_budget_micro == settings.budget.monthly_micro
    finally:
        connection.close()


def test_changed_server_ceiling_fails_closed_until_admin_reviews_profile(tmp_path) -> None:
    database = tmp_path / "autonomy-review.db"
    _database(database)
    settings = _settings()
    connection = open_database(database)
    try:
        original = get_autonomy_profile(connection, settings=settings)
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=original.ceiling_fingerprint,
                profile=_profile(),
            ),
            settings=settings,
            now=NOW,
        )
        lowered = settings.model_copy(
            update={
                "autonomy": settings.autonomy.model_copy(
                    update={"max_nonessential_messages_daily": 1}
                )
            }
        )
        snapshot = get_autonomy_profile(connection, settings=lowered)
        assert snapshot.state == "review_required"
        assert snapshot.effective.autonomy_enabled is False
        try:
            update_autonomy_profile(
                connection,
                update=AutonomyProfileUpdate(
                    revision=1,
                    ceiling_fingerprint=original.ceiling_fingerprint,
                    profile=_profile(),
                ),
                settings=lowered,
                now=NOW,
            )
        except AutonomyProfileViolation as exc:
            assert exc.code == "server_policy_changed"
        else:
            raise AssertionError("an old page must not bypass changed server ceilings")
    finally:
        connection.close()


def test_profile_reduction_cancels_withdrawn_pending_actions_but_keeps_sending_unknown(tmp_path) -> None:
    database = tmp_path / "autonomy-revoke.db"
    _database(database)
    settings = _settings(wechat=True)
    connection = open_database(database)
    try:
        fingerprint = get_autonomy_profile(connection, settings=settings).ceiling_fingerprint
        previous = AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=["intention_reminder", "cognitive_share"],
            max_nonessential_messages_daily=2,
            minimum_interval_minutes=120,
            wechat_proactive_enabled=True,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0, ceiling_fingerprint=fingerprint, profile=previous
            ),
            settings=settings,
            now=NOW,
        )
        for action_id, outbox_id, state in (
            ("action-pending", "outbox-pending", "pending"),
            ("action-sending", "outbox-sending", "sending"),
        ):
            connection.execute(
                "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
                "VALUES (?, 'notify', 'test', '[]', ?, 'pending', ?)",
                (action_id, json.dumps({"category": "cognitive_share"}), NOW.isoformat()),
            )
            connection.execute(
                "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
                "VALUES (?,?, 'personal_wechat', 'owner', ?, ?, ?, ?)",
                (
                    outbox_id,
                    action_id,
                    json.dumps({"category": "cognitive_share"}),
                    state,
                    NOW.isoformat(),
                    NOW.isoformat(),
                ),
            )
        updated = previous.model_copy(
            update={
                "allowed_categories": ["intention_reminder"],
                "wechat_proactive_enabled": False,
            }
        )
        result = update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=1, ceiling_fingerprint=fingerprint, profile=updated
            ),
            settings=settings,
            now=NOW,
        )
        assert result.cancelled_pending_count == 1
        assert connection.execute(
            "SELECT status FROM outbox WHERE id='outbox-pending'"
        ).fetchone()[0] == "cancelled"
        assert connection.execute(
            "SELECT status FROM outbox WHERE id='outbox-sending'"
        ).fetchone()[0] == "sending"
    finally:
        connection.close()


def test_personal_quiet_hours_can_extend_but_not_shrink_server_window_across_midnight(tmp_path) -> None:
    database = tmp_path / "autonomy-quiet-window.db"
    _database(database)
    base = _settings()
    settings = base.model_copy(
        update={
            "autonomy": base.autonomy.model_copy(
                update={"quiet_start": "23:00", "quiet_end": "06:00"}
            )
        }
    )
    connection = open_database(database)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        wider = _profile(quiet_start="22:00", quiet_end="07:00")
        saved = update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=wider,
            ),
            settings=settings,
            now=NOW,
        )
        assert saved.effective.quiet_start == "22:00"
        assert saved.effective.quiet_end == "07:00"
        try:
            update_autonomy_profile(
                connection,
                update=AutonomyProfileUpdate(
                    revision=1,
                    ceiling_fingerprint=current.ceiling_fingerprint,
                    profile=_profile(quiet_start="23:30", quiet_end="06:00"),
                ),
                settings=settings,
                now=NOW,
            )
        except AutonomyProfileViolation as exc:
            assert exc.code == "quiet_hours_below_server_floor"
        else:
            raise AssertionError("a personal quiet window must not narrow the server window")
    finally:
        connection.close()


def test_shortening_personal_quiet_window_cancels_pending_outbox(tmp_path) -> None:
    database = tmp_path / "autonomy-quiet-revoke.db"
    _database(database)
    settings = _settings()
    connection = open_database(database)
    try:
        fingerprint = get_autonomy_profile(connection, settings=settings).ceiling_fingerprint
        previous = _profile(quiet_start="21:00", quiet_end="09:00")
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0, ceiling_fingerprint=fingerprint, profile=previous
            ),
            settings=settings,
            now=NOW,
        )
        connection.execute(
            "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('action-quiet', 'notify', 'test', '[]', ?, 'pending', ?)",
            (json.dumps({"category": "cognitive_share"}), NOW.isoformat()),
        )
        connection.execute(
            "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
            "VALUES ('outbox-quiet', 'action-quiet', 'personal_wechat', 'owner', ?, 'pending', ?, ?)",
            (json.dumps({"category": "cognitive_share"}), NOW.isoformat(), NOW.isoformat()),
        )
        updated = previous.model_copy(update={"quiet_start": "22:00", "quiet_end": "08:30"})
        result = update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=1, ceiling_fingerprint=fingerprint, profile=updated
            ),
            settings=settings,
            now=NOW,
        )
        assert result.cancelled_pending_count == 1
        assert connection.execute(
            "SELECT status FROM outbox WHERE id='outbox-quiet'"
        ).fetchone()[0] == "cancelled"
    finally:
        connection.close()


def test_worker_uses_personal_quiet_hours_for_due_reminder_gate(tmp_path) -> None:
    database = tmp_path / "autonomy-quiet-worker.db"
    _database(database)
    settings = _settings(categories=["intention_reminder"])
    connection = open_database(database)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        intention = create_intention(
            connection,
            title="检查明天安排",
            goal="到期时提醒我看一下明天的计划",
            scope={"kind": "local_reminder"},
            due_at="2026-11-29T12:05:00+00:00",
            expires_at=None,
            priority=2,
            idempotency_key="personal-quiet-reminder",
            now=NOW,
        )
        from app.autonomy.intentions import transition_intention

        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="personal-quiet-reminder-start",
            now=NOW,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=_profile(quiet_start="19:00", quiet_end="09:00"),
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()
    clock = FakeClock(NOW)
    worker = AutonomyWorker(database, clock, enabled=True, settings=settings)
    clock.advance(minutes=6)
    assert worker.run_once() == 1
    connection = open_database(database)
    try:
        action = connection.execute(
            "SELECT reason_code FROM actions WHERE intention_id=?", (intention["id"],)
        ).fetchone()
        assert action["reason_code"] == "quiet_hours"
        assert connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    finally:
        connection.close()


def test_disabling_profile_prevents_worker_from_delivering_prepared_message(tmp_path) -> None:
    database = tmp_path / "autonomy-worker-revoke.db"
    _database(database)
    settings = _settings(categories=["intention_reminder"])
    clock = FakeClock(NOW)
    connection = open_database(database)
    try:
        fingerprint = get_autonomy_profile(connection, settings=settings).ceiling_fingerprint
        intention = create_intention(
            connection,
            title="确认本周安排",
            goal="到期时提醒我确认日程",
            scope={"kind": "local_reminder"},
            due_at="2026-11-29T12:05:00+00:00",
            expires_at=None,
            priority=2,
            idempotency_key="worker-profile-revoke",
            now=NOW,
        )
        transition_intention(
            connection,
            intention_id=intention["id"],
            revision=1,
            action="start",
            idempotency_key="worker-profile-start",
            now=NOW,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=0, ceiling_fingerprint=fingerprint, profile=_profile()
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()
    worker = AutonomyWorker(database, clock, enabled=True, settings=settings)
    clock.advance(minutes=6)
    assert worker.run_once() == 1
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "pending"
        stopped = AutonomyProfile(
            autonomy_enabled=False,
            allowed_categories=[],
            max_nonessential_messages_daily=0,
            minimum_interval_minutes=120,
            wechat_proactive_enabled=False,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=1, ceiling_fingerprint=fingerprint, profile=stopped
            ),
            settings=settings,
            now=clock.now(),
        )
    finally:
        connection.close()
    assert worker.run_once() == 0
    connection = open_database(database)
    try:
        assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "cancelled"
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()
