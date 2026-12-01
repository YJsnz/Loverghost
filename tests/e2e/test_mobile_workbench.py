from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import socket
import threading
import time
from zoneinfo import ZoneInfo
from uuid import uuid4

import pytest
import uvicorn
from playwright.sync_api import Browser, expect, sync_playwright

from app.auth.admin import initialize_admin
from app.autonomy.health import (
    record_session_started,
    record_session_stopped,
    record_tick_failed,
    record_tick_started,
)
from app.autonomy.preferences import (
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.main import create_app
from app.memory.store import propose_memory
from app.settings import load_settings
from app.storage.db import migrate, open_database


ADMIN_PASSWORD = "合成浏览器验收-不含真实数据-123"


class MobileServerAddress(str):
    def __new__(cls, value: str, database, app):
        instance = super().__new__(cls, value)
        instance.database = database
        instance.app = app
        return instance


@pytest.fixture
def mobile_server(tmp_path, monkeypatch) -> Iterator[str]:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "mock")
    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "false")
    settings = load_settings()
    settings = settings.model_copy(
        update={
            "autonomy": settings.autonomy.model_copy(update={"enabled": False}),
            "learning": settings.learning.model_copy(update={"enabled": False}),
            "web_read": settings.web_read.model_copy(update={"enabled": False}),
            "channels": settings.channels.model_copy(
                update={"wechat_enabled": False, "wechat_proactive_enabled": False}
            ),
        }
    )

    database = tmp_path / "mobile-workbench.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, ADMIN_PASSWORD)
    finally:
        connection.close()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    app = create_app(settings=settings, db_path=database)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="critical",
            access_log=False,
        )
    )
    thread = threading.Thread(target=server.run, name="loverghost-mobile-e2e", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)

    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("temporary mobile E2E server did not become ready")

    try:
        yield MobileServerAddress(f"http://127.0.0.1:{port}", database, app)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=5)
        assert not thread.is_alive(), "temporary mobile E2E server did not stop"


@pytest.fixture
def mobile_search_server(tmp_path, monkeypatch) -> Iterator[str]:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "mock")
    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "false")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-key")
    settings = load_settings()
    settings = settings.model_copy(update={
        "autonomy": settings.autonomy.model_copy(update={
            "enabled": True, "allowed_categories": ["cognitive_research"],
        }),
        "learning": settings.learning.model_copy(update={"enabled": True}),
        "web_read": settings.web_read.model_copy(update={"enabled": True}),
        "web_search": settings.web_search.model_copy(update={"enabled": True}),
        "channels": settings.channels.model_copy(update={
            "wechat_enabled": False, "wechat_proactive_enabled": False,
        }),
    })

    database = tmp_path / "mobile-search-workbench.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, ADMIN_PASSWORD)
    finally:
        connection.close()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    server = uvicorn.Server(uvicorn.Config(
        create_app(settings=settings, db_path=database), host="127.0.0.1", port=port,
        log_level="critical", access_log=False,
    ))
    thread = threading.Thread(target=server.run, name="loverghost-search-e2e", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("temporary source-search E2E server did not become ready")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=5)
        assert not thread.is_alive(), "temporary source-search E2E server did not stop"


@pytest.fixture
def mobile_autonomy_server(tmp_path, monkeypatch) -> Iterator[tuple[str, str]]:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "mock")
    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "false")
    base = load_settings()
    settings = base.model_copy(update={
        "autonomy": base.autonomy.model_copy(update={
            "enabled": True,
            "allowed_categories": ["intention_reminder"],
            "tick_seconds": 60,
        }),
        "learning": base.learning.model_copy(update={"enabled": False}),
        "web_read": base.web_read.model_copy(update={"enabled": False}),
        "channels": base.channels.model_copy(update={
            "wechat_enabled": False,
            "wechat_proactive_enabled": False,
        }),
    })

    database = tmp_path / "mobile-autonomy-workbench.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, ADMIN_PASSWORD)
        current = get_autonomy_profile(connection, settings=settings)
        profile = current.profile.model_copy(update={
            "autonomy_enabled": True,
            "allowed_categories": ["intention_reminder"],
            "max_nonessential_messages_daily": min(
                1, settings.autonomy.max_nonessential_messages_daily
            ),
        })
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=profile,
            ),
            settings=settings,
            now=datetime.now(timezone.utc),
        )
        created_at = datetime.now(timezone.utc).isoformat()
        connection.execute(
            "INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
            "VALUES ('mobile-pending-action','notify','synthetic_e2e','[]',?,'pending',?)",
            (json.dumps({"category": "intention_reminder"}), created_at),
        )
        connection.execute(
            "INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
            "VALUES ('mobile-pending-outbox','mobile-pending-action','personal_wechat','owner',?,'pending',?,?)",
            (json.dumps({"category": "intention_reminder"}), created_at, created_at),
        )
    finally:
        connection.close()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    server = uvicorn.Server(uvicorn.Config(
        create_app(settings=settings, db_path=database), host="127.0.0.1", port=port,
        log_level="critical", access_log=False,
    ))
    thread = threading.Thread(target=server.run, name="loverghost-autonomy-e2e", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("temporary autonomy E2E server did not become ready")
    try:
        yield f"http://127.0.0.1:{port}", str(database)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=5)
        assert not thread.is_alive(), "temporary autonomy E2E server did not stop"


@contextmanager
def mobile_page(base_url: str):
    with sync_playwright() as playwright:
        browser: Browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            timezone_id="Asia/Shanghai",
        )
        page = context.new_page()
        page_errors: list[str] = []
        resource_failures: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        def capture_failed_response(response) -> None:
            expected_unauthenticated_session = (
                response.status == 401 and response.url.endswith("/v1/auth/session")
            )
            if response.status >= 400 and not expected_unauthenticated_session:
                resource_failures.append(f"{response.status} {response.url}")

        page.on("response", capture_failed_response)

        try:
            page.goto(base_url, wait_until="domcontentloaded")
            expect(page.locator("#login-view")).to_be_visible()
            page.locator("#password-input").fill(ADMIN_PASSWORD)
            page.locator("#login-form button[type='submit']").click()
            expect(page.locator("#chat-view")).to_be_visible()
            page.locator("#admin-tab").click()
            expect(page.locator("#admin-status")).to_contain_text("schema v")
            yield page, page_errors, resource_failures
        finally:
            context.close()
            browser.close()


@pytest.mark.browser_e2e
def test_mobile_can_resend_chat_after_terminal_empty_provider_reply(mobile_server: str) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        submitted: list[dict[str, object]] = []
        state = {"first_failed": False, "second_complete": False}
        event_ids = [
            "e2e-empty-provider-reply",
            "e2e-resend-success",
        ]

        def history_response():
            messages = []
            for index, submission in enumerate(submitted):
                event_id = event_ids[index]
                is_second_done = index == 1 and state["second_complete"]
                messages.append({
                    "id": f"message-user-{index}",
                    "role": "user",
                    "content": submission["body"]["text"],
                    "created_at": "2026-11-29T12:00:00+00:00",
                    "delivery_status": "received",
                    "event_id": event_id,
                    "event_status": (
                        "dead" if index == 0 and state["first_failed"]
                        else "done" if is_second_done
                        else "pending"
                    ),
                    "error_code": "provider_empty_response" if index == 0 else None,
                    "action_id": None,
                    "feedback_kind": None,
                })
                if is_second_done:
                    messages.append({
                        "id": "message-assistant-recovered",
                        "role": "assistant",
                        "content": "已恢复正常回复。",
                        "created_at": "2026-11-29T12:00:01+00:00",
                        "delivery_status": "available",
                        "event_id": event_id,
                        "event_status": "done",
                        "error_code": None,
                        "action_id": None,
                        "feedback_kind": None,
                    })
            return {"messages": messages, "next_cursor": None}

        def handle_chat(route):
            request = route.request
            if request.method == "POST":
                submitted.append({
                    "key": request.headers.get("idempotency-key"),
                    "body": request.post_data_json,
                })
                index = len(submitted) - 1
                route.fulfill(
                    status=202,
                    content_type="application/json",
                    body=json.dumps({
                        "event_id": event_ids[index],
                        "message_id": f"message-user-{index}",
                        "status": "pending",
                    }),
                )
                return
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(history_response(), ensure_ascii=False),
            )

        def handle_event(route):
            event_id = route.request.url.rsplit("/", 1)[-1]
            if event_id == event_ids[0]:
                state["first_failed"] = True
                result = {
                    "event_id": event_id,
                    "status": "dead",
                    "error_code": "provider_empty_response",
                }
            else:
                state["second_complete"] = True
                result = {"event_id": event_id, "status": "done", "error_code": None}
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(result),
            )

        page.route("**/v1/chat/messages*", handle_chat)
        page.route("**/v1/chat/events/**", handle_event)
        page.locator("#chat-tab").click()
        page.locator("#message-input").fill("权限设置后聊天恢复测试")
        page.locator("#send-button").click()

        expect(page.locator("#activity-text")).to_contain_text(
            "本次已停止且不会自动重试"
        )
        retry_button = page.locator("#retry-button")
        expect(retry_button).to_be_visible()
        expect(retry_button).to_have_text("重新发送这条消息")

        retry_button.click()
        expect(page.get_by_text("已恢复正常回复。", exact=True)).to_be_visible(timeout=5000)
        assert len(submitted) == 2
        assert submitted[1]["key"] != submitted[0]["key"]
        assert submitted[1]["body"] == submitted[0]["body"]
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_autonomy_panel_explains_disabled_server_ceiling(mobile_server: str) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        expect(page.locator("#autonomy-enabled-input")).to_be_disabled()
        assert page.locator("#autonomy-category-fieldset").evaluate("element => element.disabled")
        expect(page.locator("#autonomy-policy-effective")).to_contain_text(
            "服务器总上限尚未开放自主行为"
        )
        expect(page.locator("#save-autonomy-profile")).to_be_enabled()
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_can_adjust_server_ceiling_without_enabling_personal_autonomy(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        full_context_toggle = page.locator("#server-full-context-access")
        save_server_policy = page.locator("#save-server-policy")
        expect(full_context_toggle).to_be_checked()
        server_toggle = page.locator("#server-autonomy-enabled")
        personal_toggle = page.locator("#autonomy-enabled-input")
        expect(server_toggle).not_to_be_checked()
        expect(personal_toggle).to_be_disabled()

        page.on("dialog", lambda dialog: dialog.accept())
        server_toggle.check()
        page.locator('#server-category-list input[value="intention_reminder"]').check()
        page.locator("#server-max-messages").fill("4")
        page.locator("#save-server-policy").click()

        expect(page.locator("#server-policy-status")).to_contain_text(
            "服务器总上限已保存并即时应用"
        )
        expect(server_toggle).to_be_checked()
        expect(personal_toggle).to_be_enabled()
        expect(personal_toggle).not_to_be_checked()

        full_context_toggle.uncheck()
        save_server_policy.click()
        expect(save_server_policy).to_be_enabled()
        expect(full_context_toggle).not_to_be_checked()
        full_context_toggle.check()
        save_server_policy.click()
        expect(save_server_policy).to_be_enabled()
        expect(full_context_toggle).to_be_checked()

        connection = open_database(mobile_server.database)
        try:
            row = connection.execute(
                "SELECT revision,value_json FROM settings WHERE key='admin.server_policy.v1'"
            ).fetchone()
            assert row["revision"] == 3
            policy = json.loads(row["value_json"])["policy"]
            assert policy["autonomy_enabled"] is True
            assert policy["full_context_access_enabled"] is True
            assert policy["allowed_categories"] == ["intention_reminder"]
            assert policy["max_nonessential_messages_daily"] == 4
            assert connection.execute(
                "SELECT COUNT(*) FROM audit_log WHERE operation='server_policy.updated'"
            ).fetchone()[0] == 3
            assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        finally:
            connection.close()

        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_quick_action_creates_and_corrects_private_life_record(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        page.locator('[data-dashboard-action="record"]').click()
        expect(page.locator("#life-record-content")).to_be_focused()
        expect(page.locator("#life-record-conversation-use")).not_to_be_checked()

        page.locator("#life-record-date").fill(
            datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        )
        page.locator("#life-record-timezone").fill("Asia/Shanghai")
        page.locator("#life-record-title").fill("自动化合成记录")
        page.locator("#life-record-content").fill("今天完成了手机工作台浏览器回归。")
        page.locator("#life-record-submit").click()

        record = page.locator(".life-record-card").filter(has_text="自动化合成记录")
        expect(record).to_contain_text("修订 1")
        expect(record).to_contain_text("聊天参考未授权")

        record.get_by_role("button", name="更正记录").click()
        page.locator("#life-record-content").fill("今天完成了手机工作台自动化浏览器回归。")
        page.locator("#life-record-submit").click()

        record = page.locator(".life-record-card").filter(has_text="自动化合成记录")
        expect(record).to_contain_text("修订 2")
        expect(record).to_contain_text("自动化浏览器回归")

        today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        page.locator("#life-review-start").fill(today)
        page.locator("#life-review-end").fill(today)
        page.locator('input[name="source"][value="user_records"]').check()
        page.locator("#life-review-submit").click()
        review = page.locator(".life-review-overview-group").filter(has_text="我的日常记录")
        expect(review).to_contain_text("记录历史尚未覆盖此范围")

        connection = open_database(mobile_server.database)
        try:
            connection.execute(
                "UPDATE schema_migrations SET applied_at=? WHERE version=16",
                ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
            )
        finally:
            connection.close()
        page.locator("#life-review-submit").click()
        expect(review).to_contain_text("记录条数：本期 1 / 上期 0 / 变化 +1")
        expect(review).to_contain_text("有记录的日期数：本期 1 / 上期 0 / 变化 +1")
        review.locator(".life-review-period-sources button.life-review-source").first.click()
        expect(page.locator(".life-record-card").filter(has_text="自动化合成记录")).to_contain_text("修订 2")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_quick_action_schedule_can_be_confirmed_from_dashboard(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        title = "自动化合成日程"
        page.locator('[data-dashboard-action="schedule"]').click()
        expect(page.locator("#world-title")).to_be_focused()
        page.locator("#world-title").fill(title)
        page.locator("#world-precision").select_option("date")
        page.locator("#world-start").fill(
            datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        )
        page.locator("#world-timezone").fill("Asia/Shanghai")
        page.locator("#world-event-form button[type='submit']").click()
        expect(page.locator("#world-event-list")).to_contain_text(title)

        page.locator("#admin-tab").click()
        complete = page.get_by_role("button", name=f"确认日程已完成：{title}")
        expect(complete).to_be_visible()
        complete.click()
        expect(page.locator("#dashboard-today-groups")).not_to_contain_text(title)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_life_review_shows_source_linked_local_status_timeline(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        title = "自动化合成回顾日程"

        page.locator('[data-dashboard-action="schedule"]').click()
        page.locator("#world-title").fill(title)
        page.locator("#world-precision").select_option("date")
        page.locator("#world-start").fill(today)
        page.locator("#world-timezone").fill("Asia/Shanghai")
        page.locator("#world-event-form button[type='submit']").click()
        expect(page.locator("#world-event-list")).to_contain_text(title)

        page.locator("#admin-tab").click()
        page.get_by_role("button", name=f"确认日程已完成：{title}").click()
        expect(page.locator("#dashboard-today-groups")).not_to_contain_text(title)

        page.locator("#state-tab").click()
        page.locator("#life-review-start").fill(today)
        page.locator("#life-review-end").fill(today)
        page.locator('input[name="source"][value="status_history"]').check()
        page.locator("#life-review-submit").click()

        timeline = page.locator(".life-review-timeline")
        expect(timeline).to_contain_text(today)
        expect(timeline).to_contain_text("新建 1 项")
        expect(timeline).to_contain_text("状态变更 1 项")
        expect(timeline).to_contain_text("查看来源：生活安排")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_life_review_shows_and_opens_intention_progress_sources(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        title = "自动化合成目标进展"
        page.locator("#state-tab").click()
        page.get_by_text("创建持久意图", exact=True).click()
        page.locator("#intention-title").fill(title)
        page.locator("#intention-goal").fill("验证本期目标进度回顾与来源打开。")
        page.locator("#intention-form button[type='submit']").click()

        intention = page.locator(".intention-record").filter(has_text=title)
        expect(intention).to_contain_text("待确认")
        intention.get_by_role("button", name="确认并启用").click()
        expect(intention).to_contain_text("待执行")
        intention.get_by_role("button", name="我已完成").click()
        expect(page.locator("#state-intentions")).not_to_contain_text(title)

        page.locator("#life-review-start").fill(today)
        page.locator("#life-review-end").fill(today)
        page.locator('input[name="source"][value="status_history"]').check()
        page.locator("#life-review-submit").click()

        progress = page.locator(".life-review-overview-group").filter(
            has_text="待办与目标进展"
        )
        expect(progress).to_contain_text("本期新建：1 项")
        expect(progress).to_contain_text("本期状态有变化：1 项")
        expect(progress).to_contain_text("本期标记完成：1 项")
        expect(progress).to_contain_text("范围涉及且当前未结束：0 项")
        expect(progress).to_contain_text("与上一等长周期比较")
        expect(progress).to_contain_text("状态历史尚未覆盖此范围")

        connection = open_database(mobile_server.database)
        try:
            connection.execute(
                "UPDATE schema_migrations SET applied_at=? WHERE version=15",
                ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
            )
        finally:
            connection.close()
        page.locator("#life-review-submit").click()
        expect(progress).to_contain_text("新建：本期 1 / 上期 0 / 变化 +1")
        expect(progress).to_contain_text("状态变化：本期 1 / 上期 0 / 变化 +1")
        expect(progress).to_contain_text("确认完成：本期 1 / 上期 0 / 变化 +1")
        progress.locator(".life-review-period-sources button.life-review-source").first.click()
        archived = page.locator("#state-intentions .intention-record").filter(has_text=title)
        expect(archived).to_contain_text("已完成")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_growth_panel_can_preview_only_manually_approved_skill(
    mobile_server: str,
) -> None:
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        page.locator("#growth-tab").click()
        page.locator("#skill-id").fill("mobile_preview")
        page.locator("#skill-name").fill("合成文本摘录")
        page.locator("#skill-max-chars").fill("120")
        page.locator("#skill-create-form button[type='submit']").click()

        skill = page.locator("#skill-list .growth-record").filter(has_text="合成文本摘录")
        expect(skill).to_contain_text("待评估")
        practice = skill.locator(".skill-practice-form")
        practice.get_by_label("练习输入").fill("hello\tworld")
        practice.get_by_label("期望输出").fill("hello world")
        practice.get_by_role("button", name="练习并对照").click()
        expect(practice.locator(".skill-preview-result")).to_contain_text("这次练习通过")
        expect(skill).to_contain_text("用户样例练习 1 次")
        skill.get_by_role("button", name="运行固定评估").click()
        expect(skill).to_contain_text("待人工审核")
        skill.get_by_role("button", name="人工批准此版本").click()
        expect(skill.locator(".skill-preview-form")).to_be_visible()

        source = "<img src=x onerror=alert(1)> Hello <b>world</b>"
        skill.locator(".skill-preview-form textarea").fill(source)
        skill.get_by_role("button", name="预览文本").click()
        output = skill.locator(".skill-preview-form .skill-preview-result")
        expect(output).to_have_text("<img src=x onerror=alert(1)> Hello <b>world</b>")
        expect(output.locator("img, b")).to_have_count(0)
        expect(skill).to_contain_text("输入和结果不会保存")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_memory_card_shows_consolidated_source_count(mobile_server: str) -> None:
    now = datetime.now(timezone.utc)
    timestamp = now.isoformat()
    connection = open_database(mobile_server.database)
    try:
        event_ids = [str(uuid4()), str(uuid4())]
        for index, event_id in enumerate(event_ids):
            connection.execute(
                "INSERT INTO events(id,kind,source,dedupe_key,occurred_at,received_at,"
                "correlation_id,payload_json,status) "
                "VALUES (?,'message.received','test',?,?,?,?,?,'done')",
                (
                    event_id,
                    f"synthetic-memory-evidence-{index}",
                    timestamp,
                    timestamp,
                    str(uuid4()),
                    '{"synthetic":true}',
                ),
            )
            propose_memory(
                connection,
                memory_type="profile",
                subject="user",
                predicate="preference",
                object_value={"value": "合成测试偏好"},
                source_event_id=event_id,
                explicit=True,
                confidence=1.0,
                importance=0.5,
                now=now,
            )
        connection.commit()
    finally:
        connection.close()

    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        page.locator("#memory-tab").click()
        card = page.locator("#memory-list .memory-card")
        expect(card).to_have_count(1)
        expect(card).to_contain_text("有 2 个来源事件")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_requires_explicit_confirmation_before_merging_memory_candidates(
    mobile_server: str,
) -> None:
    now = datetime.now(timezone.utc)
    timestamp = now.isoformat()
    connection = open_database(mobile_server.database)
    try:
        memory_ids = []
        for index, value in enumerate(("喜欢青绿色的清晨", "偏爱深蓝色的夜晚")):
            event_id = str(uuid4())
            connection.execute(
                "INSERT INTO events(id,kind,source,dedupe_key,occurred_at,received_at,"
                "correlation_id,payload_json,status) "
                "VALUES (?,'message.received','test',?,?,?,?,?,'done')",
                (event_id, f"merge-candidate-{index}", timestamp, timestamp, str(uuid4()), '{"synthetic":true}'),
            )
            memory_ids.append(propose_memory(
                connection,
                memory_type="profile",
                subject="user",
                predicate="preference",
                object_value={"value": value},
                source_event_id=event_id,
                explicit=True,
                confidence=1.0,
                importance=0.5,
                now=now,
            ))
        connection.execute("UPDATE memories SET status='active' WHERE id=?", (memory_ids[0],))
        connection.commit()
    finally:
        connection.close()

    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        page.locator("#memory-tab").click()
        candidate = page.locator("#memory-consolidation-list .memory-consolidation-card")
        expect(candidate).to_have_count(1)
        expect(candidate).to_contain_text("系统未判定二者等价")
        page.once("dialog", lambda dialog: dialog.accept())
        candidate.get_by_role("button", name="确认是同一事实并归并").click()
        expect(page.locator("#memory-consolidation-list .memory-consolidation-card")).to_have_count(0)
        expect(page.locator("#memory-list .memory-card")).to_have_count(1)
        expect(page.locator("#memory-list .memory-card")).to_contain_text("有 2 个来源事件")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_research_discovery_discloses_query_and_cost(mobile_search_server: str) -> None:
    with mobile_page(mobile_search_server) as (page, page_errors, resource_failures):
        page.locator("#cognition-tab").click()
        discovery = page.locator('#research-source-mode option[value="discover"]')
        expect(discovery).to_be_enabled()
        page.locator("#research-source-mode").select_option("discover")
        expect(page.locator("#research-urls-wrap")).to_be_hidden()
        disclosure = page.locator("#research-search-disclosure")
        expect(disclosure).to_contain_text("只会把上方研究问题发送给 Brave Search")
        expect(disclosure).to_contain_text("不会发送聊天记录或个人记忆")
        expect(disclosure).to_contain_text("¥0.10")
        expect(page.locator("#research-confirm-label")).to_contain_text("理解搜索可能计费")
        confirmation = page.locator("#research-confirm")
        confirmation.check()
        page.locator("#research-question").fill("另一个合成研究问题")
        expect(confirmation).not_to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_autonomy_revocation_cancels_pending_outbound_action(
    mobile_autonomy_server: tuple[str, str],
) -> None:
    base_url, database = mobile_autonomy_server
    with mobile_page(base_url) as (page, page_errors, resource_failures):
        enabled = page.locator("#autonomy-enabled-input")
        effective = page.locator("#autonomy-policy-effective")
        expect(enabled).to_be_checked()
        expect(effective).to_contain_text("已启用")

        enabled.uncheck()
        expect(enabled).not_to_be_checked()
        with page.expect_response(
            lambda response: response.url.endswith("/v1/admin/autonomy-profile")
            and response.request.method == "PUT"
        ) as save_response:
            page.locator("#save-autonomy-profile").click()
        saved = save_response.value
        assert saved.request.post_data_json["profile"]["autonomy_enabled"] is False
        assert saved.json()["profile"]["autonomy_enabled"] is False

        expect(effective).to_have_text("自主行为当前关闭。")
        expect(page.locator("#autonomy-profile-status")).to_contain_text("已撤销 1 条待发送消息")
        connection = open_database(database)
        try:
            assert connection.execute(
                "SELECT status FROM outbox WHERE id='mobile-pending-outbox'"
            ).fetchone()[0] == "cancelled"
            assert connection.execute(
                "SELECT status FROM actions WHERE id='mobile-pending-action'"
            ).fetchone()[0] == "cancelled"
        finally:
            connection.close()

        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_research_readiness_does_not_probe_disabled_services(
    mobile_server: str, monkeypatch,
) -> None:
    from app.admin import research_readiness

    probes = []
    monkeypatch.setattr(
        research_readiness,
        "probe_public_https",
        lambda host: probes.append(host),
    )
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        page.locator("#admin-tab").click()
        page.locator("#check-research-readiness").click()
        result = page.locator("#research-readiness-status")
        expect(result).to_contain_text("后台研究：未就绪")
        expect(result).to_contain_text("权限未启用")
        expect(result).to_contain_text("Mock 模式")
        expect(result).to_contain_text("没有调用模型/搜索 API")
        assert probes == []
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page_errors == []
        assert resource_failures == []


@pytest.mark.browser_e2e
def test_mobile_dashboard_explains_sanitized_autonomy_worker_failures(mobile_server: str) -> None:
    connection = open_database(mobile_server.database)
    now = datetime(2026, 12, 1, 11, 59, tzinfo=timezone.utc)
    try:
        record_session_started(connection, now=now)
        record_tick_started(connection, now=now)
        record_tick_failed(connection, error_code="storage_error", now=now)
        record_tick_started(connection, now=now)
        record_tick_failed(connection, error_code="storage_error", now=now)
        record_session_stopped(connection, now=now)
    finally:
        connection.close()
    with mobile_page(mobile_server) as (page, page_errors, resource_failures):
        health = page.locator("#dashboard-autonomy-health")
        expect(health).to_contain_text("连续 2 轮失败")
        expect(health).to_contain_text("存储异常")
        expect(health).to_contain_text("服务启动 1 次")
        expect(health).to_contain_text("已运行 2 轮")
        assert "secret" not in health.inner_text().lower()
        assert page_errors == []
        assert resource_failures == []
