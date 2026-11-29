from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
import socket
import threading
import time
from zoneinfo import ZoneInfo

import pytest
import uvicorn
from playwright.sync_api import Browser, expect, sync_playwright

from app.auth.admin import initialize_admin
from app.main import create_app
from app.settings import load_settings
from app.storage.db import migrate, open_database


ADMIN_PASSWORD = "合成浏览器验收-不含真实数据-123"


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
        yield f"http://127.0.0.1:{port}"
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
            expect(page.locator("#dashboard-health")).not_to_have_text("读取中")
            yield page, page_errors, resource_failures
        finally:
            context.close()
            browser.close()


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
        skill.get_by_role("button", name="运行固定评估").click()
        expect(skill).to_contain_text("待人工审核")
        skill.get_by_role("button", name="人工批准此版本").click()
        expect(skill.locator(".skill-preview-form")).to_be_visible()

        source = "<img src=x onerror=alert(1)> Hello <b>world</b>"
        skill.locator(".skill-preview-form textarea").fill(source)
        skill.get_by_role("button", name="预览文本").click()
        output = skill.locator(".skill-preview-result")
        expect(output).to_have_text("<img src=x onerror=alert(1)> Hello <b>world</b>")
        expect(output.locator("img, b")).to_have_count(0)
        expect(skill).to_contain_text("输入和结果不会保存")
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
