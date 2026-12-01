from fastapi.testclient import TestClient
from struct import unpack

from app.main import create_app


def test_home_and_static_assets_are_served_without_authentication(tmp_path) -> None:
    client = TestClient(create_app(db_path=tmp_path / "unused.db"))

    page = client.get("/")
    assert page.status_code == 200
    assert "<html lang=\"zh-CN\">" in page.text
    assert 'id="runtime-model-label"' in page.text
    assert "id=\"login-form\"" in page.text
    assert "id=\"message-form\"" in page.text
    assert "id=\"memory-panel\"" in page.text
    assert "明确说“记住”才会生成候选" in page.text
    assert "同一字段的记忆，等你核对" in page.text
    assert "它不知道两句话是不是同一个意思" in page.text
    assert '<link rel="manifest" href="/manifest.webmanifest">' in page.text
    assert 'id="install-app-button"' in page.text
    assert 'id="dashboard-runtime"' in page.text
    assert 'id="dashboard-memories"' in page.text
    assert 'id="dashboard-intentions"' in page.text
    assert 'id="dashboard-cost"' in page.text
    assert 'id="dashboard-autonomy-health"' in page.text
    assert 'id="dashboard-today-groups"' in page.text
    assert 'id="dashboard-today-status"' in page.text
    assert "未标日期的事项不推断为今天" in page.text
    assert 'data-dashboard-action="schedule"' in page.text
    assert 'data-dashboard-action="intention"' in page.text
    assert 'data-dashboard-action="record"' in page.text
    assert 'data-dashboard-action="review"' in page.text
    assert 'data-dashboard-action="permissions"' in page.text
    assert 'id="intention-due" name="due_at" type="datetime-local"' in page.text
    assert 'id="world-start" name="start_date" type="date"' in page.text
    assert 'id="world-start-month" name="start_month" type="month"' in page.text
    assert "个人数据由服务器提供" in page.text
    assert "待办、目标与自主跟进" in page.text
    assert 'id="life-review-form"' in page.text
    assert 'id="life-review-month"' in page.text
    assert 'id="life-review-overview"' in page.text
    assert 'id="life-record-form"' in page.text
    assert 'id="life-record-conversation-use"' in page.text
    assert 'id="research-source-mode"' in page.text
    assert 'value="discover" disabled' in page.text
    assert "本条记录可按相关性进入后续聊天上下文" in page.text
    assert "撤销后不再纳入" in page.text
    assert "入选正文会发送给 DeepSeek" in page.text
    assert 'id="life-record-list"' in page.text
    assert 'value="status_history"' in page.text
    assert 'value="user_records"' in page.text
    assert "生活回顾需单独勾选" in page.text
    assert "选择日期和记录来源" in page.text

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.json()["display"] == "standalone"
    assert [icon["sizes"] for icon in manifest.json()["icons"]] == ["192x192", "512x512"]
    for size in (192, 512):
        icon = client.get(f"/static/loverghost-icon-{size}.png")
        assert icon.status_code == 200
        assert unpack(">II", icon.content[16:24]) == (size, size)

    service_worker = client.get("/sw.js")
    assert service_worker.status_code == 200
    assert 'const CACHE_NAME = "loverghost-shell-v26"' in service_worker.text
    assert service_worker.headers["service-worker-allowed"] == "/"
    assert "url.pathname.startsWith(\"/v1/\")" in service_worker.text
    assert '"/v1/admin/overview"' not in service_worker.text
    assert "Cache-Control" in service_worker.text

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert "prefers-reduced-motion" in stylesheet.text
    assert "@media (max-width: 680px)" in stylesheet.text

    favicon = client.get("/static/mark.svg")
    assert favicon.status_code == 200
    assert "<svg" in favicon.text

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "content.textContent = item.content" in script.text
    assert "innerHTML" not in script.text
    assert '"/v1/deletions/preview"' in script.text
    assert 'method: "PUT"' in script.text
    assert "我的待办 / 目标" in script.text
    assert "LoverGhost 自主跟进" in script.text
    assert '"/v1/life-review"' in script.text
    assert "function setLifeReviewCurrentMonth()" in script.text
    assert 'task.paused_reason === "source_evidence_deleted"' in script.text
    assert 'learningTransitionButton(task, "pause", "暂停课程", learningEnabled)' in script.text
    assert 'learningTransitionButton(task, "resume", "恢复课程", learningEnabled)' in script.text
    assert 'timeZone: timezone' in script.text
    assert "function shiftLifeReviewDate(value, days)" in script.text
    assert "lifeReviewMonthButton.addEventListener(\"click\", setLifeReviewCurrentMonth)" in script.text
    assert '"/v1/life-records?limit=50"' in script.text
    assert '"/v1/life-records"' in script.text
    assert '"DELETE"' in script.text
    assert '"/v1/memories/consolidation-candidates?limit=30"' in script.text
    assert "confirm_same_meaning: true" in script.text
    assert "autonomy_worker_last_success_at" in script.text
    assert "autonomy_worker_total_ticks" in script.text
    assert '"/v1/world/events?limit=100"' in script.text
    assert '"/v1/intentions?limit=100"' in script.text
    assert "function renderDashboardToday(events, intentions)" in script.text
    assert 'complete.textContent = "我已完成"' in script.text
    assert 'changeIntention(entry.intention, "complete", complete, { refreshDashboard: true })' in script.text
    assert 'complete.textContent = "确认日程已完成"' in script.text
    assert 'changeWorldEventStatus(entry.event, "completed", complete, { refreshDashboard: true })' in script.text
    assert 'void openDashboardEditor("world_event", entry.event.id, edit.textContent)' in script.text
    assert 'void openDashboardEditor("intention", entry.intention.id, edit.textContent)' in script.text
    assert 'async function openDashboardEditor(sourceType, sourceId, actionLabel)' in script.text
    assert 'memoryRequest("/v1/intentions?limit=100")' in script.text
    assert "function localDateTimeToUtc(value)" in script.text
    assert 'form.get(precision === "month" ? "start_month" : "start_date")' in script.text
    assert "function openDashboardQuickAction(action)" in script.text
    assert 'disclosure.open = true' in script.text
    assert 'review: { workspace: "state", focus: "#life-review-start" }' in script.text
    assert 'permissions: { workspace: "admin", focus: "#autonomy-enabled-input" }' in script.text
    assert 'const leftPriority = left.status === "ongoing" ? 0 : left.overdue ? 2 : 1' in script.text
    assert "leftDistance >= 0 && rightDistance < 0" in script.text
    assert "itemTitle.textContent = entry.title" in script.text
    assert "conversation_use_enabled: lifeRecordConversationUse.checked" in script.text
    assert "聊天参考${record.conversation_use_enabled" in script.text
    assert 'id="server-full-context-access"' in page.text
    assert 'id="check-research-readiness"' in page.text
    assert 'id="research-readiness-status"' in page.text
    assert "example.org" in page.text
    assert "check-research-readiness" in page.text
    assert 'memoryRequest("/v1/admin/research-readiness/check", { method: "POST" })' in script.text
    assert "function renderResearchReadiness(report)" in script.text
    assert '"练习并对照"' in script.text
    assert '`${root}/practice`' in script.text
    assert 'practice_success_rate' in script.text
    assert "full_context_access_enabled: serverFullContextAccessInput.checked" in script.text
    assert "相关片段可能发送给当前模型提供方" in script.text
    assert 'review.overview.metrics' in script.text
    assert 'review.overview.status_timeline' in script.text
    assert 'className = "life-review-timeline"' in script.text
    assert 'function renderSkillPreviewForm(skill, root)' in script.text
    assert 'function updateResearchMode(' in script.text
    assert 'source_mode: sourceMode' in script.text
    assert '不会发送聊天记录或个人记忆' in script.text
    assert 'memoryRequest(`${root}/preview`' in script.text
    assert 'status_change' in script.text
    assert "状态变化或观察" in script.text
    assert 'lifeReviewSourceLabel(sourceType)' in script.text
    assert 'method: "POST"' in script.text
    assert ".intention-edit-form" in stylesheet.text
