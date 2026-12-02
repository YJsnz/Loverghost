const loginView = document.querySelector("#login-view");
const chatView = document.querySelector("#chat-view");
const logoutButton = document.querySelector("#logout-button");
const runtimeModelLabel = document.querySelector("#runtime-model-label");
const installAppButton = document.querySelector("#install-app-button");
const installDialog = document.querySelector("#install-dialog");
const loginForm = document.querySelector("#login-form");
const loginError = document.querySelector("#login-error");
const passwordInput = document.querySelector("#password-input");
const messageForm = document.querySelector("#message-form");
const messageInput = document.querySelector("#message-input");
const messageList = document.querySelector("#message-list");
const emptyState = document.querySelector("#empty-state");
const activityLine = document.querySelector("#activity-line");
const activityText = document.querySelector("#activity-text");
const retryButton = document.querySelector("#retry-button");
const sendButton = document.querySelector("#send-button");
const loadOlderButton = document.querySelector("#load-older-button");
const chatPanel = document.querySelector("#chat-panel");
const memoryPanel = document.querySelector("#memory-panel");
const cognitionPanel = document.querySelector("#cognition-panel");
const chatTab = document.querySelector("#chat-tab");
const memoryTab = document.querySelector("#memory-tab");
const stateTab = document.querySelector("#state-tab");
const cognitionTab = document.querySelector("#cognition-tab");
const growthTab = document.querySelector("#growth-tab");
const adminTab = document.querySelector("#admin-tab");
const statePanel = document.querySelector("#state-panel");
const cognitionNotice = document.querySelector("#cognition-notice");
const cognitionDrives = document.querySelector("#cognition-drives");
const cognitionDrivesEmpty = document.querySelector("#cognition-drives-empty");
const cognitionThoughts = document.querySelector("#cognition-thoughts");
const cognitionThoughtsEmpty = document.querySelector("#cognition-thoughts-empty");
const cognitionConsolidation = document.querySelector("#cognition-consolidation");
const cognitionGates = document.querySelector("#cognition-gates");
const researchForm = document.querySelector("#research-form");
const researchThoughtSelect = document.querySelector("#research-thought");
const researchQuestionInput = document.querySelector("#research-question");
const researchSourceMode = document.querySelector("#research-source-mode");
const researchUrlsWrap = document.querySelector("#research-urls-wrap");
const researchUrls = document.querySelector("#research-urls");
const researchSearchDisclosure = document.querySelector("#research-search-disclosure");
const researchConfirm = document.querySelector("#research-confirm");
const researchConfirmLabel = document.querySelector("#research-confirm-label");
const researchSubmit = document.querySelector("#research-submit");
const cognitionResearch = document.querySelector("#cognition-research");
const cognitionResearchEmpty = document.querySelector("#cognition-research-empty");
const refreshCognitionButton = document.querySelector("#refresh-cognition");
const growthPanel = document.querySelector("#growth-panel");
const adminPanel = document.querySelector("#admin-panel");
const memoryList = document.querySelector("#memory-list");
const memoryEmpty = document.querySelector("#memory-empty");
const memoryConsolidationList = document.querySelector("#memory-consolidation-list");
const memoryConsolidationEmpty = document.querySelector("#memory-consolidation-empty");
const memoryCount = document.querySelector("#memory-count");
const memorySearch = document.querySelector("#memory-search");
const memoryNotice = document.querySelector("#memory-notice");
const memoryCreateForm = document.querySelector("#memory-create-form");
const refreshMemoriesButton = document.querySelector("#refresh-memories");
const refreshStateButton = document.querySelector("#refresh-state");
const stateNotice = document.querySelector("#state-notice");
const stateIdentity = document.querySelector("#state-identity");
const stateCapabilities = document.querySelector("#state-capabilities");
const stateLimitations = document.querySelector("#state-limitations");
const stateIntentions = document.querySelector("#state-intentions");
const intentionsEmpty = document.querySelector("#intentions-empty");
const intentionForm = document.querySelector("#intention-form");
const lifeRecordForm = document.querySelector("#life-record-form");
const lifeRecordDate = document.querySelector("#life-record-date");
const lifeRecordTimezone = document.querySelector("#life-record-timezone");
const lifeRecordTitle = document.querySelector("#life-record-title");
const lifeRecordContent = document.querySelector("#life-record-content");
const lifeRecordConversationUse = document.querySelector("#life-record-conversation-use");
const lifeRecordSubmit = document.querySelector("#life-record-submit");
const lifeRecordCancel = document.querySelector("#life-record-cancel");
const lifeRecordNotice = document.querySelector("#life-record-notice");
const lifeRecordList = document.querySelector("#life-record-list");
const lifeRecordCount = document.querySelector("#life-record-count");
const lifeRecordsEmpty = document.querySelector("#life-records-empty");
const lifeReviewForm = document.querySelector("#life-review-form");
const lifeReviewStart = document.querySelector("#life-review-start");
const lifeReviewEnd = document.querySelector("#life-review-end");
const lifeReviewTimezone = document.querySelector("#life-review-timezone");
const lifeReviewTodayButton = document.querySelector("#life-review-today");
const lifeReviewWeekButton = document.querySelector("#life-review-week");
const lifeReviewMonthButton = document.querySelector("#life-review-month");
const lifeReviewSubmit = document.querySelector("#life-review-submit");
const lifeReviewNotice = document.querySelector("#life-review-notice");
const lifeReviewResults = document.querySelector("#life-review-results");
const lifeReviewMethod = document.querySelector("#life-review-method");
const lifeReviewOverview = document.querySelector("#life-review-overview");
const lifeReviewFacts = document.querySelector("#life-review-facts");
const lifeReviewFactsEmpty = document.querySelector("#life-review-facts-empty");
const lifeReviewSuggestions = document.querySelector("#life-review-suggestions");
const lifeReviewSuggestionsEmpty = document.querySelector("#life-review-suggestions-empty");
const lifeReviewLimitations = document.querySelector("#life-review-limitations");
const stateActivities = document.querySelector("#state-activities");
const activitiesEmpty = document.querySelector("#activities-empty");
const worldEventList = document.querySelector("#world-event-list");
const worldEventsEmpty = document.querySelector("#world-events-empty");
const worldEventCount = document.querySelector("#world-event-count");
const worldEventForm = document.querySelector("#world-event-form");
const worldStartInput = document.querySelector("#world-start");
const worldEndInput = document.querySelector("#world-end");
const worldStartMonthInput = document.querySelector("#world-start-month");
const worldEndMonthInput = document.querySelector("#world-end-month");
const worldDateFields = document.querySelector("#world-date-fields");
const worldMonthFields = document.querySelector("#world-month-fields");
const worldPrecisionInput = document.querySelector("#world-precision");
const worldTimezoneInput = document.querySelector("#world-timezone");
const growthCapabilities = document.querySelector("#growth-capabilities");
const growthNotice = document.querySelector("#growth-notice");
const sourceReadForm = document.querySelector("#source-read-form");
const sourceList = document.querySelector("#source-list");
const sourceEmpty = document.querySelector("#source-empty");
const sourceSearch = document.querySelector("#source-search");
const refreshGrowthButton = document.querySelector("#refresh-growth");
const learningTaskForm = document.querySelector("#learning-task-form");
const learningList = document.querySelector("#learning-list");
const learningEmpty = document.querySelector("#learning-empty");
const recommendLearningButton = document.querySelector("#recommend-learning");
const learningRecommendation = document.querySelector("#learning-recommendation");
const skillCreateForm = document.querySelector("#skill-create-form");
const skillList = document.querySelector("#skill-list");
const skillEmpty = document.querySelector("#skill-empty");
const toolRunList = document.querySelector("#tool-run-list");
const toolRunsEmpty = document.querySelector("#tool-runs-empty");
const refreshAdminButton = document.querySelector("#refresh-admin");
const exportAdminButton = document.querySelector("#export-admin");
const adminStatus = document.querySelector("#admin-status");
const adminNotice = document.querySelector("#admin-notice");
const adminWorkers = document.querySelector("#admin-workers");
const adminBudgets = document.querySelector("#admin-budgets");
const adminQueues = document.querySelector("#admin-queues");
const adminTools = document.querySelector("#admin-tools");
const adminAuditList = document.querySelector("#admin-audit-list");
const adminAuditEmpty = document.querySelector("#admin-audit-empty");
const serverPolicyForm = document.querySelector("#server-policy-form");
const serverPolicyStatus = document.querySelector("#server-policy-status");
const serverAutonomyEnabledInput = document.querySelector("#server-autonomy-enabled");
const serverFullContextAccessInput = document.querySelector("#server-full-context-access");
const serverCategoryList = document.querySelector("#server-category-list");
const serverLearningEnabledInput = document.querySelector("#server-learning-enabled");
const serverLearningLimitInput = document.querySelector("#server-learning-limit");
const serverWebReadEnabledInput = document.querySelector("#server-web-read-enabled");
const serverWebReadLimitInput = document.querySelector("#server-web-read-limit");
const serverWebSearchEnabledInput = document.querySelector("#server-web-search-enabled");
const serverSearchCapability = document.querySelector("#server-search-capability");
const serverSearchDailyLimitInput = document.querySelector("#server-search-daily-limit");
const serverSearchMonthlyLimitInput = document.querySelector("#server-search-monthly-limit");
const checkResearchReadinessButton = document.querySelector("#check-research-readiness");
const researchReadinessStatus = document.querySelector("#research-readiness-status");
const serverDailyBudgetInput = document.querySelector("#server-daily-budget");
const serverMonthlyBudgetInput = document.querySelector("#server-monthly-budget");
const serverMaxMessagesInput = document.querySelector("#server-max-messages");
const serverMinIntervalInput = document.querySelector("#server-min-interval");
const serverQuietStartInput = document.querySelector("#server-quiet-start");
const serverQuietEndInput = document.querySelector("#server-quiet-end");
const serverWechatEnabledInput = document.querySelector("#server-wechat-enabled");
const serverWechatProactiveInput = document.querySelector("#server-wechat-proactive");
const serverWechatCapability = document.querySelector("#server-wechat-capability");
const serverPolicyEffective = document.querySelector("#server-policy-effective");
const saveServerPolicyButton = document.querySelector("#save-server-policy");
const refreshServerPolicyButton = document.querySelector("#refresh-server-policy");
const autonomyProfileForm = document.querySelector("#autonomy-policy-form");
const autonomyProfileStatus = document.querySelector("#autonomy-profile-status");
const autonomyEnabledInput = document.querySelector("#autonomy-enabled-input");
const autonomyCategoryFieldset = document.querySelector("#autonomy-category-fieldset");
const autonomyCategoryList = document.querySelector("#autonomy-category-list");
const autonomyCategoryNote = document.querySelector("#autonomy-category-note");
const autonomyDailyLimitInput = document.querySelector("#autonomy-daily-limit");
const autonomyDailyCapNote = document.querySelector("#autonomy-daily-cap-note");
const autonomyMinIntervalInput = document.querySelector("#autonomy-min-interval");
const autonomyIntervalFloorNote = document.querySelector("#autonomy-interval-floor-note");
const autonomyResearchLimitInput = document.querySelector("#autonomy-research-limit");
const autonomyResearchLimitNote = document.querySelector("#autonomy-research-limit-note");
const autonomyQuietStartInput = document.querySelector("#autonomy-quiet-start");
const autonomyQuietEndInput = document.querySelector("#autonomy-quiet-end");
const autonomyQuietNote = document.querySelector("#autonomy-quiet-note");
const autonomyDailyBudgetInput = document.querySelector("#autonomy-daily-budget");
const autonomyDailyBudgetNote = document.querySelector("#autonomy-daily-budget-note");
const autonomyMonthlyBudgetInput = document.querySelector("#autonomy-monthly-budget");
const autonomyMonthlyBudgetNote = document.querySelector("#autonomy-monthly-budget-note");
const autonomyWechatInput = document.querySelector("#autonomy-wechat-proactive");
const autonomyPolicyEffective = document.querySelector("#autonomy-policy-effective");
const saveAutonomyProfileButton = document.querySelector("#save-autonomy-profile");
const refreshAutonomyProfileButton = document.querySelector("#refresh-autonomy-profile");
const dashboardSignal = document.querySelector("#dashboard-signal");
const dashboardHealth = document.querySelector("#dashboard-health");
const dashboardRuntime = document.querySelector("#dashboard-runtime");
const dashboardMemories = document.querySelector("#dashboard-memories");
const dashboardIntentions = document.querySelector("#dashboard-intentions");
const dashboardCost = document.querySelector("#dashboard-cost");
const dashboardCostDetail = document.querySelector("#dashboard-cost-detail");
const dashboardModel = document.querySelector("#dashboard-model");
const dashboardWechat = document.querySelector("#dashboard-wechat");
const dashboardWechatDetail = document.querySelector("#dashboard-wechat-detail");
const dashboardAutonomy = document.querySelector("#dashboard-autonomy");
const dashboardAutonomyHealth = document.querySelector("#dashboard-autonomy-health");
const dashboardLearning = document.querySelector("#dashboard-learning");
const dashboardProactive = document.querySelector("#dashboard-proactive");
const dashboardTodayGroups = document.querySelector("#dashboard-today-groups");
const dashboardTodayStatus = document.querySelector("#dashboard-today-status");
const dashboardTodayEmpty = document.querySelector("#dashboard-today-empty");
const refreshDashboardTodayButton = document.querySelector("#refresh-dashboard-today");
const dashboardTodayManageButton = document.querySelector("#dashboard-today-manage");
const dashboardQuickActionButtons = document.querySelectorAll("[data-dashboard-action]");

const conversationId = "primary";
let csrfToken = null;
let nextCursor = null;
let pendingInstallPrompt = null;
let autonomyProfileRevision = 0;
let autonomyCeilingFingerprint = "";
let currentWechatProactivePreference = false;
let serverPolicyRevision = 0;
let currentServerPolicy = null;
let pendingSubmission = null;
let failedRetrySubmission = null;
let failedRetryEventId = null;
let activeWatchId = null;
let memorySearchTimer = null;
let growthSearchTimer = null;
let pendingWorldEvent = null;
let pendingIntention = null;
let pendingLifeRecord = null;
let editingLifeRecord = null;
const pendingIntentionTransitions = new Map();
const pendingIntentionUpdates = new Map();
const pendingWorldEventTransitions = new Map();
const pendingLifeRecordDeletions = new Map();
const pendingFeedback = new Map();
const pendingGrowthRequests = new Map();

function showLogin(message = "") {
  csrfToken = null;
  chatView.hidden = true;
  loginView.hidden = false;
  logoutButton.hidden = true;
  loginError.textContent = message;
  loginError.hidden = !message;
}

function showChat() {
  loginView.hidden = true;
  chatView.hidden = false;
  logoutButton.hidden = false;
  const phoneAdmin = window.matchMedia("(max-width: 680px), (display-mode: standalone)").matches;
  setWorkspace(phoneAdmin ? "admin" : "chat");
  void loadCognition();
  if (!phoneAdmin) messageInput.focus({ preventScroll: true });
}

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  pendingInstallPrompt = event;
  installAppButton.hidden = false;
});

window.addEventListener("appinstalled", () => {
  pendingInstallPrompt = null;
  installAppButton.hidden = true;
});

const isAppleMobile = /iPhone|iPad|iPod/i.test(navigator.userAgent)
  || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
if (isAppleMobile
  && !window.matchMedia("(display-mode: standalone)").matches) {
  installAppButton.hidden = false;
}

installAppButton.addEventListener("click", async () => {
  if (pendingInstallPrompt) {
    await pendingInstallPrompt.prompt();
    await pendingInstallPrompt.userChoice;
    pendingInstallPrompt = null;
    installAppButton.hidden = true;
    return;
  }
  if (typeof installDialog.showModal === "function") installDialog.showModal();
});

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
      // The control panel remains usable when the browser or hosting context blocks PWA support.
    });
  });
}

function setWorkspace(tab) {
  const showMemories = tab === "memory";
  const showState = tab === "state";
  const showCognition = tab === "cognition";
  const showGrowth = tab === "growth";
  const showAdmin = tab === "admin";
  const adminWasAlreadySelected = showAdmin
    && adminTab.getAttribute("aria-selected") === "true";
  chatPanel.hidden = showMemories || showState || showCognition || showGrowth || showAdmin;
  memoryPanel.hidden = !showMemories;
  statePanel.hidden = !showState;
  cognitionPanel.hidden = !showCognition;
  growthPanel.hidden = !showGrowth;
  adminPanel.hidden = !showAdmin;
  chatTab.classList.toggle("is-active", !showMemories && !showState && !showCognition && !showGrowth && !showAdmin);
  memoryTab.classList.toggle("is-active", showMemories);
  stateTab.classList.toggle("is-active", showState);
  cognitionTab.classList.toggle("is-active", showCognition);
  growthTab.classList.toggle("is-active", showGrowth);
  adminTab.classList.toggle("is-active", showAdmin);
  chatTab.setAttribute("aria-selected", String(!showMemories && !showState && !showCognition && !showGrowth && !showAdmin));
  memoryTab.setAttribute("aria-selected", String(showMemories));
  stateTab.setAttribute("aria-selected", String(showState));
  cognitionTab.setAttribute("aria-selected", String(showCognition));
  growthTab.setAttribute("aria-selected", String(showGrowth));
  adminTab.setAttribute("aria-selected", String(showAdmin));
  if (showMemories) return loadMemories();
  if (showState) return loadWorldState();
  if (showCognition) return loadCognition();
  if (showGrowth) return loadGrowth();
  if (showAdmin) return adminWasAlreadySelected ? Promise.resolve() : loadAdmin();
  return Promise.resolve();
}

function setMemoryNotice(message, kind = "normal") {
  memoryNotice.textContent = message;
  memoryNotice.hidden = !message;
  memoryNotice.classList.toggle("is-error", kind === "error");
}

async function memoryRequest(url, options = {}) {
  const response = await fetch(url, {
    credentials: "same-origin",
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.method && options.method !== "GET" ? { "X-CSRF-Token": csrfToken || "" } : {}),
      ...(options.headers || {}),
    },
  });
  if (response.status === 401) {
    showLogin("登录已过期，请重新登录。");
    throw new Error("登录已过期");
  }
  if (!response.ok) throw new Error(await readError(response));
  return response.status === 204 ? null : response.json();
}

function memoryStatusLabel(status) {
  return ({ proposed: "待确认", active: "已确认", superseded: "已更正", rejected: "已拒绝" })[status] || status;
}

function memoryText(memory) {
  const value = memory.object?.value;
  const detail = typeof value === "string" ? value : JSON.stringify(memory.object);
  const label = ({ preference: "偏好", goal: "目标", plan: "计划" })[memory.predicate] || memory.predicate;
  return `你 · ${label}：${detail || "（无内容）"}`;
}

function addMemoryButton(container, label, handler, danger = false) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  if (danger) button.classList.add("danger");
  button.addEventListener("click", handler);
  container.append(button);
  return button;
}

function renderMemory(memory) {
  const item = document.createElement("li");
  item.className = "memory-card";
  const top = document.createElement("div");
  top.className = "memory-card-top";
  const statement = document.createElement("p");
  statement.className = "memory-statement";
  statement.textContent = memoryText(memory);
  const status = document.createElement("span");
  status.className = `memory-status ${memory.status}`;
  status.textContent = memoryStatusLabel(memory.status);
  top.append(statement, status);
  item.append(top);

  const meta = document.createElement("div");
  meta.className = "memory-meta";
  const type = document.createElement("span");
  type.textContent = memory.type;
  const source = document.createElement("span");
  const evidenceIds = Array.isArray(memory.evidence_event_ids) ? memory.evidence_event_ids : [];
  source.textContent = memory.evidence_count > 1
    ? `有 ${memory.evidence_count} 个来源事件（${evidenceIds.slice(0, 3).map((id) => id.slice(0, 8)).join("、")}${memory.evidence_count > evidenceIds.length ? "…" : ""}）`
    : memory.source_event_id
      ? `来源事件 ${memory.source_event_id.slice(0, 8)}`
      : "来源：你在记忆页添加或更正";
  meta.append(type, source);
  item.append(meta);

  const actions = document.createElement("div");
  actions.className = "memory-actions";
  if (memory.status === "proposed") {
    addMemoryButton(actions, "确认使用", () => changeMemory(memory, "confirm"));
    addMemoryButton(actions, "拒绝", () => changeMemory(memory, "reject"), true);
  }
  if (memory.status === "active") {
    addMemoryButton(actions, "更正", () => showCorrectionForm(item, memory));
    addMemoryButton(actions, "删除", () => showDeletionReview(item, memory), true);
  }
  if (actions.childElementCount) item.append(actions);
  memoryList.append(item);
}

async function loadMemories() {
  const params = new URLSearchParams({ limit: "100" });
  const query = memorySearch.value.trim();
  if (query) params.set("query", query);
  refreshMemoriesButton.disabled = true;
  try {
    const result = await memoryRequest(`/v1/memories?${params}`);
    memoryList.replaceChildren();
    for (const memory of result.memories) renderMemory(memory);
    memoryCount.textContent = `${result.memories.length} 条`;
    memoryEmpty.hidden = result.memories.length > 0;
    setMemoryNotice("");
  } catch (error) {
    if (csrfToken !== null) setMemoryNotice(error.message || "无法读取记忆。", "error");
  }
  try {
    const review = await memoryRequest("/v1/memories/consolidation-candidates?limit=30");
    memoryConsolidationList.replaceChildren();
    for (const candidate of review.candidates) renderMemoryConsolidationCandidate(candidate);
    memoryConsolidationEmpty.hidden = review.candidates.length > 0;
  } catch (error) {
    memoryConsolidationList.replaceChildren();
    memoryConsolidationEmpty.hidden = false;
    memoryConsolidationEmpty.textContent = error.message || "暂时无法读取待核对项。";
  } finally {
    refreshMemoriesButton.disabled = false;
  }
}

function renderMemoryConsolidationCandidate(candidate) {
  const item = document.createElement("li");
  item.className = "memory-consolidation-card";
  const first = document.createElement("p");
  first.textContent = `保留：${memoryText(candidate.primary)}`;
  const second = document.createElement("p");
  second.textContent = `待归并：${memoryText(candidate.candidate)}`;
  const reason = document.createElement("p");
  reason.textContent = candidate.review_reason;
  const merge = addMemoryButton(item, "确认是同一事实并归并", async () => {
    const accepted = window.confirm(
      "你确认这两条表达的是同一个事实吗？归并后第一条保留为主记录，第二条标为历史；双方的来源会一起保留，可在删除预览中查看。"
    );
    if (!accepted) return;
    merge.disabled = true;
    try {
      await memoryRequest(`/v1/memories/${encodeURIComponent(candidate.primary.id)}/merge`, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey() },
        body: JSON.stringify({
          primary_revision: candidate.primary.revision,
          duplicate_memory_id: candidate.candidate.id,
          duplicate_revision: candidate.candidate.revision,
          confirm_same_meaning: true,
        }),
      });
      await loadMemories();
      setMemoryNotice("已按你的确认归并，主记录和原始来源都保留了。 ");
    } catch (error) {
      merge.disabled = false;
      setMemoryNotice(error.message || "记忆归并失败，请刷新后重新核对。", "error");
    }
  });
  first.className = "memory-statement";
  second.className = "memory-statement";
  reason.className = "memory-meta";
  item.prepend(first, second, reason);
  memoryConsolidationList.append(item);
}

function setStateNotice(message, kind = "normal") {
  stateNotice.textContent = message;
  stateNotice.hidden = !message;
  stateNotice.classList.toggle("is-error", kind === "error");
}

function appendStateFact(list, value) {
  const item = document.createElement("li");
  item.textContent = value;
  list.append(item);
}

function worldEventStatus(event) {
  if (event.status === "cancelled") return "已取消";
  if (event.status === "completed") return "已完成";
  if (event.status === "ongoing") return "进行中";
  if (event.status === "unknown") return "状态未知";
  return "计划中";
}

function renderWorldEvent(event) {
  const item = document.createElement("li");
  item.className = "world-event-card";
  item.dataset.lifeReviewSourceType = "world_event";
  item.dataset.lifeReviewSourceId = event.id;
  const top = document.createElement("div");
  top.className = "world-event-top";
  const title = document.createElement("p");
  title.className = "world-event-title";
  title.textContent = event.title;
  const status = document.createElement("span");
  status.className = `world-event-status${event.overdue ? " overdue" : ""}`;
  status.textContent = event.overdue ? `${worldEventStatus(event)} · 日期已过` : worldEventStatus(event);
  top.append(title, status);
  item.append(top);

  const date = event.start_at || (event.time_precision === "unknown" ? "日期尚未确定" : "日期未指定");
  const dateDetail = event.time_precision === "month" ? `${date}（仅精确到月份）` : date;
  const range = event.end_at && event.end_at !== event.start_at ? ` 至 ${event.end_at}` : "";
  const meta = document.createElement("p");
  meta.className = "world-event-meta";
  meta.textContent = `${dateDetail}${range} · ${event.timezone}`;
  item.append(meta);

  const source = event.evidence?.find((evidence) => evidence.source_event_id)?.source_event_id;
  if (source) {
    const evidence = document.createElement("p");
    evidence.className = "world-event-meta";
    evidence.textContent = `来源对话 ${source.slice(0, 8)}`;
    item.append(evidence);
  }
  const correction = event.evidence?.find(
    (evidence) => evidence.kind === "administrator_correction" && evidence.supersedes_event_id,
  );
  if (correction) {
    const history = document.createElement("details");
    history.className = "world-event-history";
    const summary = document.createElement("summary");
    summary.textContent = "查看更正前版本";
    const historyContent = document.createElement("div");
    history.append(summary, historyContent);
    let loaded = false;
    history.addEventListener("toggle", () => {
      if (history.open && !loaded) {
        loaded = true;
        void appendWorldEventHistory(correction.supersedes_event_id, historyContent, 1);
      }
    });
    item.append(history);
  }
  const actions = document.createElement("div");
  actions.className = "world-event-actions";
  if (["planned", "ongoing", "unknown"].includes(event.status) && !event.superseded_by) {
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "编辑 / 改期";
    edit.addEventListener("click", () => showWorldCorrectionForm(item, event));
    actions.append(edit);
  }
  if (event.status === "planned") {
    addWorldStatusButton(actions, event, "进行中", "ongoing");
    addWorldStatusButton(actions, event, "标记完成", "completed");
    addWorldStatusButton(actions, event, "取消安排", "cancelled");
  } else if (event.status === "ongoing") {
    addWorldStatusButton(actions, event, "标记完成", "completed");
    addWorldStatusButton(actions, event, "取消安排", "cancelled");
  } else if (event.status === "unknown") {
    addWorldStatusButton(actions, event, "恢复为计划中", "planned");
    addWorldStatusButton(actions, event, "取消安排", "cancelled");
  } else if (event.status === "completed" || (event.status === "cancelled" && !event.superseded_by)) {
    addWorldStatusButton(actions, event, "恢复为计划中", "planned");
  }
  if (actions.childElementCount) item.append(actions);
  worldEventList.append(item);
}

async function appendWorldEventHistory(eventId, container, depth) {
  if (depth > 8) {
    const limit = document.createElement("p");
    limit.className = "world-event-meta";
    limit.textContent = "更正历史超过页面展示层数。";
    container.append(limit);
    return;
  }
  try {
    const event = await memoryRequest(`/v1/world/events/${encodeURIComponent(eventId)}`);
    const version = document.createElement("section");
    version.className = "world-event-history-version";
    const title = document.createElement("p");
    title.textContent = `历史版本 ${depth}：${event.title} · ${worldEventStatus(event)}`;
    const date = event.start_at || "日期尚未确定";
    const precision = event.time_precision === "month" ? "（仅精确到月份）" : "";
    const meta = document.createElement("p");
    meta.className = "world-event-meta";
    meta.textContent = `${date}${precision} · ${event.timezone} · 修订 ${event.revision}`;
    version.append(title, meta);
    const prior = event.evidence?.find(
      (evidence) => evidence.kind === "administrator_correction" && evidence.supersedes_event_id,
    );
    if (prior) {
      const older = document.createElement("button");
      older.type = "button";
      older.className = "world-event-history-older";
      older.textContent = "展开更早版本";
      const olderContent = document.createElement("div");
      older.addEventListener("click", async () => {
        older.disabled = true;
        await appendWorldEventHistory(prior.supersedes_event_id, olderContent, depth + 1);
        older.replaceWith(olderContent);
      }, { once: true });
      version.append(older, olderContent);
    }
    container.append(version);
  } catch (error) {
    const message = document.createElement("p");
    message.className = "world-event-meta";
    message.textContent = error.message || "暂时无法读取更正历史。";
    container.append(message);
  }
}

function showWorldCorrectionForm(card, worldEvent) {
  card.querySelector(".world-event-edit-form")?.remove();
  const form = document.createElement("form");
  form.className = "world-event-edit-form";
  const hint = document.createElement("p");
  hint.className = "state-form-hint";
  hint.textContent = "保存会生成一个更正版本并保留旧记录；旧版本尚未发送的自动跟进会撤销。";
  form.append(hint);

  const addField = (labelText, name, value, placeholder = "") => {
    const label = document.createElement("label");
    label.textContent = labelText;
    const input = document.createElement("input");
    input.name = name;
    input.value = value || "";
    input.maxLength = name === "title" ? 120 : name === "timezone" ? 80 : 10;
    input.required = name === "title" || name === "timezone";
    if (placeholder) input.placeholder = placeholder;
    form.append(label, input);
    return input;
  };
  const title = addField("事项", "title", worldEvent.title);
  const start = addField("开始日期或月份", "start_at", worldEvent.start_at, "2026-12-15 或 2026-12");
  const end = addField("结束日期或月份（可选）", "end_at", worldEvent.end_at);
  const precisionLabel = document.createElement("label");
  precisionLabel.textContent = "日期精度";
  const precision = document.createElement("select");
  precision.name = "time_precision";
  for (const [value, text] of [["date", "具体日期"], ["month", "仅知道月份"], ["unknown", "日期尚未确定"]]) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    option.selected = value === worldEvent.time_precision;
    precision.append(option);
  }
  form.append(precisionLabel, precision);
  const timezone = addField("时区", "timezone", worldEvent.timezone, "Asia/Shanghai");
  const buttons = document.createElement("div");
  buttons.className = "world-event-edit-actions";
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "保存更正";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "取消编辑";
  cancel.addEventListener("click", () => form.remove());
  buttons.append(save, cancel);
  form.append(buttons);

  const syncPrecision = () => {
    const known = precision.value !== "unknown";
    start.required = known;
    start.disabled = !known;
    end.disabled = !known;
    if (!known) {
      start.value = "";
      end.value = "";
    }
  };
  precision.addEventListener("change", syncPrecision);
  syncPrecision();

  let pending = null;
  form.addEventListener("input", () => { pending = null; });
  form.addEventListener("change", () => { pending = null; });
  form.addEventListener("submit", async (submitEvent) => {
    submitEvent.preventDefault();
    if (!pending) {
      const values = new FormData(form);
      const timePrecision = String(values.get("time_precision"));
      pending = {
        key: idempotencyKey(),
        body: {
          revision: worldEvent.revision,
          title: String(values.get("title") || "").trim(),
          start_at: timePrecision === "unknown" ? null : String(values.get("start_at") || "").trim() || null,
          end_at: timePrecision === "unknown" ? null : String(values.get("end_at") || "").trim() || null,
          time_precision: timePrecision,
          timezone: String(values.get("timezone") || "").trim(),
        },
      };
    }
    save.disabled = true;
    try {
      await memoryRequest(`/v1/world/events/${encodeURIComponent(worldEvent.id)}`, {
        method: "PUT",
        headers: { "Idempotency-Key": pending.key },
        body: JSON.stringify(pending.body),
      });
      pending = null;
      setStateNotice("安排更正已保存；旧记录保留在历史中，尚未发送的旧版跟进已撤销。 ");
      await loadWorldState();
    } catch (error) {
      setStateNotice(`${error.message || "安排更正失败"}；保持内容不变重试会复用同一请求键。`, "error");
    } finally {
      save.disabled = false;
    }
  });
  card.append(form);
  title.focus({ preventScroll: true });
}

async function changeWorldEventStatus(worldEvent, status, button, { refreshDashboard = false } = {}) {
  const requestId = `${worldEvent.id}:${worldEvent.revision}:${status}`;
  if (!pendingWorldEventTransitions.has(requestId)) {
    pendingWorldEventTransitions.set(requestId, {
      key: idempotencyKey(),
      body: { revision: worldEvent.revision, status },
    });
  }
  const request = pendingWorldEventTransitions.get(requestId);
  button.disabled = true;
  try {
    await memoryRequest(`/v1/world/events/${encodeURIComponent(worldEvent.id)}`, {
      method: "PATCH",
      headers: { "Idempotency-Key": request.key },
      body: JSON.stringify(request.body),
    });
    pendingWorldEventTransitions.delete(requestId);
    setStateNotice(`安排状态已更新为“${worldEventStatus({status})}”。`);
    await loadWorldState();
    if (refreshDashboard) await loadDashboardToday();
  } catch (error) {
    const message = `${error.message || "安排状态更新失败"}；重试会复用同一请求键。`;
    setStateNotice(message, "error");
    if (refreshDashboard) dashboardTodayStatus.textContent = message;
  } finally {
    button.disabled = false;
  }
}

function addWorldStatusButton(container, worldEvent, label, status) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => {
    void changeWorldEventStatus(worldEvent, status, button);
  });
  container.append(button);
}

function syncWorldDatePrecision() {
  const precision = worldPrecisionInput.value;
  const useDate = precision === "date";
  const useMonth = precision === "month";
  const dateKnown = useDate || useMonth;
  worldDateFields.hidden = !useDate;
  worldMonthFields.hidden = !useMonth;
  worldStartInput.required = useDate;
  worldStartInput.disabled = !useDate;
  worldEndInput.disabled = !useDate;
  worldStartMonthInput.required = useMonth;
  worldStartMonthInput.disabled = !useMonth;
  worldEndMonthInput.disabled = !useMonth;
  document.querySelector("#world-date-help").textContent = dateKnown
    ? "日期按设备时区记录，不会推断具体时刻。"
    : "日期不确定时选择此项；系统会保存未知，不会替你猜日期或时刻。";
  if (!dateKnown) {
    worldStartInput.value = "";
    worldEndInput.value = "";
    worldStartMonthInput.value = "";
    worldEndMonthInput.value = "";
  }
}

function renderVerifiedActivity(activity) {
  const item = document.createElement("li");
  item.className = "state-activity";
  item.dataset.lifeReviewSourceType = "tool_run";
  item.dataset.lifeReviewSourceId = activity.activity_id;
  const summary = document.createElement("p");
  summary.textContent = `${activity.tool_name} · ${activity.tool_version}`;
  const evidence = document.createElement("p");
  evidence.className = "state-activity-meta";
  evidence.textContent = `证据：${activity.evidence_ids.join("、")} · ${activity.verified_at}`;
  item.append(summary, evidence);
  stateActivities.append(item);
}

function learningTransitionButton(task, action, label, learningEnabled) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "intention-action";
  button.textContent = label;
  button.disabled = action === "resume" && !learningEnabled;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const result = await growthPost(
        `/v1/learning/tasks/${encodeURIComponent(task.id)}/${action}`,
        undefined,
        action,
      );
      setGrowthNotice(action === "pause"
        ? "课程已暂停，不会进入自主候选。"
        : result.status === "proposed"
          ? "课程已恢复为待选状态；仍需通过权限和预算检查。"
          : "课程已恢复为进行中，可继续登记练习结果。");
      await loadGrowth();
    } catch (error) {
      setGrowthNotice(error.message || "课程状态更新失败。", "error");
    } finally {
      button.disabled = action === "resume" && !learningEnabled;
    }
  });
  return button;
}

function renderIntention(intention) {
  const item = document.createElement("li");
  item.className = "intention-record";
  item.dataset.lifeReviewSourceType = "intention";
  item.dataset.lifeReviewSourceId = intention.id;
  const status = ({ proposed: "待确认", ready: "待执行", running: "执行中", waiting: "等待你处理", blocked: "受阻", paused: "已暂停", succeeded: "已完成", failed: "失败", cancelled: "已取消", expired: "已过期" })[intention.status] || intention.status;
  const owner = document.createElement("p");
  owner.className = "intention-record-origin";
  owner.textContent = intention.origin === "user" ? "我的待办 / 目标" : "LoverGhost 自主跟进";
  const title = document.createElement("p");
  title.className = "intention-record-title";
  title.textContent = `${intention.title} · ${status}`;
  const goal = document.createElement("p");
  goal.className = "intention-record-meta";
  goal.textContent = intention.goal;
  item.append(owner, title, goal);
  if (intention.due_at) {
    const due = document.createElement("p");
    due.className = "intention-record-meta";
    due.textContent = `到期：${intention.due_at}`;
    item.append(due);
  }
  const actions = document.createElement("div");
  actions.className = "intention-actions";
  if (intention.origin === "user" && ["proposed", "ready", "paused"].includes(intention.status)) {
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "intention-action";
    edit.textContent = "编辑事项";
    edit.addEventListener("click", () => {
      const existing = item.querySelector(".intention-edit-form");
      if (existing) {
        existing.remove();
        edit.setAttribute("aria-expanded", "false");
        return;
      }
      const form = createIntentionEditForm(intention);
      item.append(form);
      edit.setAttribute("aria-expanded", "true");
    });
    edit.setAttribute("aria-expanded", "false");
    actions.append(edit);
  }
  const buttons = {
    proposed: [["确认并启用", "start"], ["取消", "cancel"]],
    ready: [["暂停", "pause"], ["我已完成", "complete"], ["取消", "cancel"]],
    running: [["我已完成", "complete"], ["取消", "cancel"]],
    waiting: [["暂停", "pause"], ["我已完成", "complete"], ["取消", "cancel"]],
    blocked: [["我已完成", "complete"], ["取消", "cancel"]],
    paused: [["恢复", "resume"], ["我已完成", "complete"], ["取消", "cancel"]],
  }[intention.status] || [];
  for (const [label, action] of buttons) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "intention-action";
    button.textContent = label;
    button.addEventListener("click", () => void changeIntention(intention, action, button));
    actions.append(button);
  }
  if (actions.childElementCount) item.append(actions);
  stateIntentions.append(item);
  return item;
}

function localDateTimeValue(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "";
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.valueOf() - offset).toISOString().slice(0, 16);
}

function localDateTimeToUtc(value) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) throw new Error("到期时间无效，请重新选择。");
  if (localDateTimeValue(parsed.toISOString()) !== value) {
    throw new Error("所选本地时间不存在（可能遇到夏令时切换），请换一个时间。");
  }
  return parsed.toISOString();
}

function createIntentionEditForm(intention) {
  const form = document.createElement("form");
  form.className = "intention-edit-form";
  const fields = [
    ["事项名称", "title", "text", intention.title],
    ["目标描述", "goal", "textarea", intention.goal],
    ["到期时间（本地时间，可选）", "due_at", "datetime-local", localDateTimeValue(intention.due_at)],
  ];
  const controls = {};
  for (const [labelText, name, type, value] of fields) {
    const label = document.createElement("label");
    const id = `intention-${name}-${intention.id}`;
    label.htmlFor = id;
    label.textContent = labelText;
    let input;
    if (type === "textarea") {
      input = document.createElement("textarea");
      input.rows = 3;
      input.maxLength = 1000;
    } else {
      input = document.createElement("input");
      input.type = type;
      if (type === "text") input.maxLength = 240;
    }
    input.id = id;
    input.name = name;
    input.required = name !== "due_at";
    input.value = value;
    controls[name] = input;
    form.append(label, input);
  }

  const priorityLabel = document.createElement("label");
  priorityLabel.htmlFor = `intention-priority-${intention.id}`;
  priorityLabel.textContent = "优先级";
  const priority = document.createElement("select");
  priority.id = priorityLabel.htmlFor;
  priority.name = "priority";
  for (let score = 0; score <= 5; score += 1) {
    const option = document.createElement("option");
    option.value = String(score);
    option.textContent = ["稍后处理", "低", "普通", "较高", "高", "最优先"][score];
    option.selected = score === intention.priority;
    priority.append(option);
  }
  controls.priority = priority;
  form.append(priorityLabel, priority);

  const hint = document.createElement("p");
  hint.className = "state-form-hint";
  hint.textContent = "修改后会更新提醒时间并撤销尚未发送的旧提醒。已开始执行或已结束的事项不能在此编辑。";
  const actions = document.createElement("div");
  actions.className = "intention-edit-actions";
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "保存修改";
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "收起";
  close.addEventListener("click", () => {
    pendingIntentionUpdates.delete(intention.id);
    const card = form.closest(".intention-record");
    form.remove();
    const trigger = card?.querySelector('.intention-actions button[aria-expanded="true"]');
    trigger?.setAttribute("aria-expanded", "false");
  });
  actions.append(save, close);
  form.append(hint, actions);
  form.addEventListener("input", () => pendingIntentionUpdates.delete(intention.id));
  form.addEventListener("change", () => pendingIntentionUpdates.delete(intention.id));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void submitIntentionEdit(intention, form, save, controls);
  });
  return form;
}

async function loadWorldState() {
  refreshStateButton.disabled = true;
  try {
    const [state, events, intentions, lifeRecords] = await Promise.all([
      memoryRequest("/v1/state"),
      memoryRequest("/v1/world/events?limit=100"),
      memoryRequest("/v1/intentions?limit=100"),
      memoryRequest("/v1/life-records?limit=50"),
    ]);
    stateIdentity.textContent = `${state.identity_id} · ${state.persona_version} · 修订 ${state.revision}`;
    stateCapabilities.replaceChildren();
    for (const capability of state.capabilities) appendStateFact(stateCapabilities, capability);
    stateLimitations.replaceChildren();
    for (const limitation of state.known_limitations) appendStateFact(stateLimitations, limitation);
    stateIntentions.replaceChildren();
    for (const intention of intentions.intentions) renderIntention(intention);
    intentionsEmpty.hidden = intentions.intentions.length > 0;
    stateActivities.replaceChildren();
    for (const activity of state.recent_verified_activities) renderVerifiedActivity(activity);
    activitiesEmpty.hidden = state.recent_verified_activities.length > 0;
    worldEventList.replaceChildren();
    for (const event of events.events) renderWorldEvent(event);
    worldEventCount.textContent = `${events.events.length} 项`;
    worldEventsEmpty.hidden = events.events.length > 0;
    lifeRecordList.replaceChildren();
    for (const record of lifeRecords.records) renderLifeRecord(record);
    updateLifeRecordCount();
    lifeRecordsEmpty.hidden = lifeRecords.records.length > 0;
    setStateNotice("");
  } catch (error) {
    if (csrfToken !== null) setStateNotice(error.message || "无法读取生活状态。", "error");
  } finally {
    refreshStateButton.disabled = false;
  }
}

function setCognitionNotice(message, kind = "normal") {
  cognitionNotice.textContent = message;
  cognitionNotice.hidden = !message;
  cognitionNotice.classList.toggle("is-error", kind === "error");
}

const driveLabels = {
  curiosity: "好奇探索",
  social: "交流倾向",
  goal: "目标推进",
  learning: "学习需求",
  reflection: "反思整理",
  energy: "认知资源",
};

function renderCognitionDrives(drives) {
  cognitionDrives.replaceChildren();
  cognitionDrivesEmpty.hidden = Boolean(drives);
  if (!drives) return;
  for (const [key, label] of Object.entries(driveLabels)) {
    const value = Math.max(0, Math.min(1, Number(drives[key] ?? 0)));
    const row = document.createElement("div");
    row.className = "cognition-drive";
    const name = document.createElement("span");
    name.textContent = label;
    const meter = document.createElement("div");
    meter.className = "cognition-meter";
    meter.setAttribute("role", "meter");
    meter.setAttribute("aria-label", label);
    meter.setAttribute("aria-valuemin", "0");
    meter.setAttribute("aria-valuemax", "100");
    meter.setAttribute("aria-valuenow", String(Math.round(value * 100)));
    const fill = document.createElement("span");
    fill.style.width = `${Math.round(value * 100)}%`;
    meter.append(fill);
    const score = document.createElement("span");
    score.className = "cognition-drive-score";
    score.textContent = `${Math.round(value * 100)}%`;
    row.append(name, meter, score);
    cognitionDrives.append(row);
  }
}

function cognitionStatus(status) {
  return ({
    queued: "排队中", reading: "读取获准资料", thinking: "整理证据",
    completed: "已完成", blocked: "已阻止", unknown: "结果未知，未重试",
    cancelled: "已取消",
  })[status] || status;
}

function renderCognitionThought(thought) {
  const item = document.createElement("li");
  item.className = "cognition-record";
  const heading = document.createElement("div");
  heading.className = "cognition-record-heading";
  const title = document.createElement("strong");
  title.textContent = ({ question: "待确认疑问", reflection: "整理思绪", exploration: "探索线索" })[thought.kind] || "持久思绪";
  const status = document.createElement("span");
  status.className = "cognition-status";
  status.textContent = ({ open: "待推进", prepared: "等待新证据", paused: "已暂停" })[thought.status] || thought.status;
  heading.append(title, status);
  const note = document.createElement("p");
  note.textContent = thought.note;
  const meta = document.createElement("p");
  meta.className = "cognition-meta";
  meta.textContent = `优先级 ${Math.round(thought.priority * 100)}% · 有效至 ${thought.expires_at}`;
  item.append(heading, note, meta);
  cognitionThoughts.append(item);
}

function renderCognitionResearch(job) {
  const item = document.createElement("li");
  item.className = "cognition-record";
  const heading = document.createElement("div");
  heading.className = "cognition-record-heading";
  const title = document.createElement("strong");
  title.textContent = job.question;
  const status = document.createElement("span");
  status.className = `cognition-status ${job.status === "unknown" || job.status === "blocked" ? "is-warning" : ""}`;
  status.textContent = cognitionStatus(job.status);
  heading.append(title, status);
  item.append(heading);
  if (job.result?.summary) {
    const summary = document.createElement("p");
    summary.textContent = job.result.summary;
    item.append(summary);
    if (job.result.open_questions?.length) {
      const open = document.createElement("p");
      open.className = "cognition-meta";
      open.textContent = `仍待解决：${job.result.open_questions.join("；")}`;
      item.append(open);
    }
  }
  const meta = document.createElement("p");
  meta.className = "cognition-meta";
  meta.textContent = `深度 ${job.depth} · ${job.evidence_id ? `证据 ${job.evidence_id}` : `任务 ${job.id.slice(0, 8)}`}${job.error_code ? ` · ${job.error_code}` : ""}`;
  item.append(meta);
  if (job.urls?.length) {
    const sources = document.createElement("p");
    sources.className = "cognition-meta";
    sources.textContent = job.source_mode === "discover"
      ? `按已确认问题发现的来源：${job.urls.join(" · ")}`
      : `已确认地址：${job.urls.join(" · ")}`;
    item.append(sources);
  }
  if (["queued", "blocked", "unknown"].includes(job.status)) {
    const actions = document.createElement("div");
    actions.className = "cognition-actions";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "intention-action";
    cancel.textContent = "取消任务";
    cancel.addEventListener("click", () => void cancelResearch(job.id, cancel));
    actions.append(cancel);
    item.append(actions);
  }
  cognitionResearch.append(item);
}

function renderConsolidation(summary, enabled) {
  if (!summary) {
    cognitionConsolidation.textContent = enabled
      ? "暂无巩固记录。到达配置的本地时间后，会整理前一日有来源的学习练习记录。"
      : "本地经历巩固当前未授权；开启自主循环并同时允许 memory_consolidation 后才会运行。";
    return;
  }
  const outcome = summary.status === "empty"
    ? "该日没有通过来源校验的学习经历"
    : summary.status === "limit_exceeded"
      ? `超过单日整理上限 ${summary.daily_experience_limit} 条，未保存部分结果`
      : `${summary.experience_count} 条经历 · 成功 ${summary.succeeded_count} · 失败 ${summary.failed_count}`;
  const evidenceCount = (summary.records || []).reduce(
    (count, record) => count + (Array.isArray(record.evidence) ? record.evidence.length : 0), 0,
  );
  cognitionConsolidation.textContent = `${summary.local_date}（${summary.timezone}）：${outcome} · ${evidenceCount} 条证据引用。来源被撤回时会使巩固记录失效。`;
}

async function loadCognition() {
  refreshCognitionButton.disabled = true;
  try {
    const data = await memoryRequest("/v1/cognition");
    const capabilities = data.capabilities || {};
    runtimeModelLabel.textContent = capabilities.model_provider === "deepseek"
      ? `DeepSeek · ${capabilities.model_id}`
      : capabilities.model_provider === "mock" ? "本地 · Mock" : "模型状态未知";
    const researchGate = capabilities.research_enabled
      ? "研究配置已启用。每项任务都需确认问题与来源方式；读取及模型费用按当前预算门控。"
      : "后台研究当前未启用。它默认关闭；启用需由管理员修改自主、学习、公开资料读取及认知研究类别配置后重启。";
    const searchAvailable = capabilities.source_discovery_enabled === true;
    const searchOption = researchSourceMode.querySelector('option[value="discover"]');
    searchOption.disabled = !searchAvailable;
    if (!searchAvailable && researchSourceMode.value === "discover") researchSourceMode.value = "provided_urls";
    const estimatedSearchCost = (Number(capabilities.search_estimated_cost_micro_cny || 0) / 1_000_000).toFixed(2);
    const searchLimits = `每日 ${capabilities.search_max_queries_daily ?? 0} 次、每月 ${capabilities.search_max_queries_monthly ?? 0} 次`;
    researchSourceMode.dataset.searchCost = estimatedSearchCost;
    researchSourceMode.dataset.searchLimits = searchLimits;
    searchOption.textContent = searchAvailable
      ? `让 LoverGhost 搜索（${searchLimits}）`
      : "让 LoverGhost 搜索（需配置搜索服务）";
    const shareGate = capabilities.share_policy_enabled
      ? `分享策略类别已允许；微信通道${capabilities.wechat_share_enabled ? "配置为开启，但真实送达未验收" : "仍未开启"}，分享还会经过意图审批和发送安全门。`
      : "主动分享类别尚未授权；结论不会自动生成外发消息。";
    cognitionGates.textContent = `${researchGate} ${shareGate}`;
    renderCognitionDrives(data.drives);
    renderConsolidation(data.latest_consolidation, capabilities.consolidation_enabled === true);
    cognitionThoughts.replaceChildren();
    for (const thought of data.thoughts) renderCognitionThought(thought);
    cognitionThoughtsEmpty.hidden = data.thoughts.length > 0;
    const selectedThought = researchThoughtSelect.value;
    researchThoughtSelect.replaceChildren();
    for (const thought of data.thoughts) {
      const option = document.createElement("option");
      option.value = thought.id;
      option.textContent = `${thought.kind === "question" ? "疑问" : "思绪"} · ${thought.note.slice(0, 72)}`;
      researchThoughtSelect.append(option);
    }
    if (selectedThought && data.thoughts.some((thought) => thought.id === selectedThought)) {
      researchThoughtSelect.value = selectedThought;
    }
    researchThoughtSelect.disabled = data.thoughts.length === 0;
    researchSubmit.disabled = !capabilities.research_enabled || data.thoughts.length === 0;
    cognitionResearch.replaceChildren();
    for (const job of data.research) renderCognitionResearch(job);
    cognitionResearchEmpty.hidden = data.research.length > 0;
    updateResearchMode(searchAvailable, estimatedSearchCost, searchLimits);
    setCognitionNotice("");
  } catch (error) {
    runtimeModelLabel.textContent = "模型状态未知";
    if (csrfToken !== null) setCognitionNotice(error.message || "无法读取自主认知状态。", "error");
  } finally {
    refreshCognitionButton.disabled = false;
  }
}

async function submitResearch(event) {
  event.preventDefault();
  const form = new FormData(researchForm);
  const question = String(form.get("question") || "").trim();
  const sourceMode = String(form.get("source_mode") || "provided_urls");
  const urls = sourceMode === "discover"
    ? []
    : String(form.get("urls") || "").split(/\r?\n/).map((url) => url.trim()).filter(Boolean);
  if (sourceMode === "provided_urls" && (urls.length < 1 || urls.length > 3)) {
    setCognitionNotice("请填写 1 到 3 个 HTTPS 地址，每行一个。", "error");
    return;
  }
  try {
    if (sourceMode === "provided_urls") {
      for (const rawUrl of urls) {
        const url = new URL(rawUrl);
        if (url.protocol !== "https:" || url.username || url.password) throw new Error("只接受不含账号密码的 HTTPS 地址。");
      }
    }
    const request = {
      thought_id: String(form.get("thought_id") || ""),
      question,
      source_mode: sourceMode,
      urls,
    };
    const result = await growthPost("/v1/cognition/research", request, "approved-research");
    researchForm.reset();
    setCognitionNotice(`研究任务 ${result.id.slice(0, 8)} 已排队。可以在下方查看状态并取消尚未开始的任务。`);
    await loadCognition();
  } catch (error) {
    setCognitionNotice(error.message || "研究任务未能排队。", "error");
  }
}

function updateResearchMode(
  searchAvailable = !researchSourceMode.querySelector('option[value="discover"]').disabled,
  estimatedSearchCost = researchSourceMode.dataset.searchCost || "0.10",
  searchLimits = researchSourceMode.dataset.searchLimits || "每日 1 次、每月 20 次",
) {
  const discover = researchSourceMode.value === "discover";
  researchUrlsWrap.hidden = discover;
  researchUrls.required = !discover;
  researchSearchDisclosure.hidden = !discover;
  researchSearchDisclosure.textContent = discover
    ? `确认后，只会把上方研究问题发送给 Brave Search 用于发现来源；不会发送聊天记录或个人记忆。每次搜索预计 ¥${estimatedSearchCost}，限制为${searchLimits}，并计入后台预算；候选页面随后由 LoverGhost 的安全读取器访问。`
    : "";
  researchConfirmLabel.textContent = discover
    ? "我确认把这个研究问题发送给外部搜索服务；理解搜索可能计费，并允许读取发现的公开来源及将摘录发送给当前模型。"
    : "我确认这些地址，并允许在研究配置启用时读取资料摘录、发送给当前模型处理。";
  researchConfirm.checked = false;
  researchConfirm.disabled = discover && !searchAvailable;
}

async function cancelResearch(researchId, button) {
  button.disabled = true;
  try {
    await memoryRequest(`/v1/cognition/research/${encodeURIComponent(researchId)}/cancel`, { method: "POST" });
    setCognitionNotice("研究任务已取消；外部读取结果未知的任务不会自动重试。");
    await loadCognition();
  } catch (error) {
    setCognitionNotice(error.message || "无法取消研究任务。", "error");
  } finally {
    button.disabled = false;
  }
}

function setGrowthNotice(message, kind = "normal") {
  growthNotice.textContent = message;
  growthNotice.hidden = !message;
  growthNotice.classList.toggle("is-error", kind === "error");
}

async function growthPost(url, body, requestTag = "") {
  const requestId = `${url}:${requestTag}:${JSON.stringify(body || {})}`;
  if (!pendingGrowthRequests.has(requestId)) {
    pendingGrowthRequests.set(requestId, idempotencyKey());
  }
  const result = await memoryRequest(url, {
    method: "POST",
    headers: { "Idempotency-Key": pendingGrowthRequests.get(requestId) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  pendingGrowthRequests.delete(requestId);
  return result;
}

function growthStatus(status) {
  return ({
    succeeded: "成功",
    failed: "失败",
    denied: "安全策略拒绝",
    unknown: "结果未知",
    redacted: "来源已删除",
    proposed: "待选择",
    active: "进行中",
    completed: "已完成",
    paused: "已暂停",
    candidate: "待评估",
    pending_review: "待人工审核",
    approved: "已批准",
    stale: "旧版本",
    rejected: "未通过",
  })[status] || status;
}

function renderPublicSource(source) {
  const item = document.createElement("li");
  item.className = "growth-record";
  const heading = document.createElement("div");
  heading.className = "growth-record-heading";
  const title = document.createElement("h4");
  title.textContent = source.title;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "intention-action danger";
  remove.textContent = "删除资料";
  remove.addEventListener("click", async () => {
    if (!window.confirm("删除已保存的来源摘录与对应证据，可以重新读取。确定删除吗？")) return;
    remove.disabled = true;
    try {
      await memoryRequest(`/v1/sources/${encodeURIComponent(source.id)}`, { method: "DELETE" });
      setGrowthNotice("资料摘录已删除，关联工具结果已脱敏。 ");
      await loadGrowth();
    } catch (error) {
      setGrowthNotice(error.message || "资料删除失败。", "error");
    } finally {
      remove.disabled = false;
    }
  });
  heading.append(title, remove);
  const link = document.createElement("a");
  link.className = "growth-source-link";
  link.textContent = source.url;
  try {
    const parsed = new URL(source.url);
    if (parsed.protocol === "https:") {
      link.href = parsed.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
  } catch {
    link.removeAttribute("href");
  }
  const excerpt = document.createElement("p");
  excerpt.className = "growth-excerpt";
  excerpt.textContent = source.excerpt;
  const meta = document.createElement("p");
  meta.className = "growth-meta";
  meta.textContent = `证据 ${source.evidence_id.slice(0, 8)} · SHA-256 ${source.sha256.slice(0, 12)} · ${source.fetched_at}`;
  item.append(heading, link, excerpt, meta);
  sourceList.append(item);
}

function renderLearningTask(task, toolRuns, learningEnabled) {
  const item = document.createElement("li");
  item.className = "growth-record";
  const heading = document.createElement("div");
  heading.className = "growth-record-heading";
  const title = document.createElement("h4");
  title.textContent = task.goal;
  const status = document.createElement("span");
  status.className = `memory-status ${task.status}`;
  status.textContent = growthStatus(task.status);
  heading.append(title, status);
  item.append(heading);
  const detail = document.createElement("p");
  detail.className = "growth-meta";
  detail.textContent = `练习 ${task.attempts}/3 · 目标价值 ${task.goal_value.toFixed(1)} · 知识缺口 ${task.knowledge_gap.toFixed(1)}${task.selected_score === null ? "" : ` · 课程分 ${task.selected_score.toFixed(3)}`}`;
  item.append(detail);
  if (task.paused_reason) {
    const paused = document.createElement("p");
    paused.className = "growth-meta";
    paused.textContent = task.paused_reason === "source_evidence_deleted"
      ? "关联资料已删除，原学习证据已撤销；请基于新资料重新登记任务。"
      : "连续三次失败，任务已暂停；不会自动重试。";
    item.append(paused);
  }
  const actions = document.createElement("div");
  actions.className = "growth-actions";
  if (task.status === "proposed") {
    const start = document.createElement("button");
    start.type = "button";
    start.className = "intention-action";
    start.textContent = learningEnabled ? "开始登记练习" : "课程登记已关闭";
    start.disabled = !learningEnabled;
    start.addEventListener("click", async () => {
      start.disabled = true;
      try {
        await growthPost(`/v1/learning/tasks/${encodeURIComponent(task.id)}/start`, undefined, "start");
        setGrowthNotice("课程已标记为进行中；工具不会由此自动运行，登记练习时必须引用已完成的工具记录。 ");
        await loadGrowth();
      } catch (error) {
        setGrowthNotice(error.message || "无法启动课程任务。", "error");
      } finally {
        start.disabled = !learningEnabled;
      }
    });
    actions.append(start);
    actions.append(learningTransitionButton(task, "pause", "暂停课程", learningEnabled));
  }
  if (task.status === "active") {
    const select = document.createElement("select");
    select.className = "growth-evidence-select";
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = "选择已完成的工具结果";
    select.append(placeholder);
    for (const run of toolRuns.filter((candidate) => ["succeeded", "failed"].includes(candidate.status))) {
      const option = document.createElement("option");
      option.value = run.id;
      option.textContent = `${run.source_title || run.id.slice(0, 8)} · ${growthStatus(run.status)}`;
      select.append(option);
    }
    const record = document.createElement("button");
    record.type = "button";
    record.className = "intention-action";
    record.textContent = "记录练习结果";
    record.disabled = !learningEnabled || (!select.value && select.options.length < 2);
    select.addEventListener("change", () => { record.disabled = !learningEnabled || !select.value; });
    record.addEventListener("click", async () => {
      if (!select.value) return;
      record.disabled = true;
      try {
        const result = await growthPost(
          `/v1/learning/tasks/${encodeURIComponent(task.id)}/attempts`,
          { tool_run_id: select.value },
          `attempt:${select.value}`,
        );
        setGrowthNotice(result.status === "paused" ? "连续三次失败，任务已暂停。" : "已依据工具运行记录保存练习结果。 ");
        await loadGrowth();
      } catch (error) {
        setGrowthNotice(error.message || "无法记录练习结果。", "error");
      } finally {
        record.disabled = false;
      }
    });
    actions.append(select, record, learningTransitionButton(task, "pause", "暂停课程", learningEnabled));
  }
  if (task.status === "paused" && task.paused_reason === "user_paused") {
    actions.append(learningTransitionButton(task, "resume", "恢复课程", learningEnabled));
  }
  if (actions.childElementCount) item.append(actions);
  learningList.append(item);
}

function skillActionButton(container, label, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "intention-action";
  button.textContent = label;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await handler();
      await loadGrowth();
    } catch (error) {
      setGrowthNotice(error.message || "技能状态更新失败。", "error");
    } finally {
      button.disabled = false;
    }
  });
  container.append(button);
}

function renderSkillPreviewForm(skill, root) {
  const form = document.createElement("form");
  form.className = "growth-form skill-preview-form";
  const inputId = `skill-preview-${skill.skill_id}-${skill.version}`;
  const label = document.createElement("label");
  label.htmlFor = inputId;
  label.textContent = "手动试用文本（输入和结果不会保存）";
  const input = document.createElement("textarea");
  input.id = inputId;
  input.name = "text";
  input.maxLength = 12000;
  input.rows = 3;
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.className = "primary-button";
  submit.textContent = "预览文本";
  const output = document.createElement("pre");
  output.className = "growth-excerpt skill-preview-result";
  output.setAttribute("aria-live", "polite");
  output.hidden = true;
  form.append(label, input, submit, output);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    output.hidden = true;
    try {
      const preview = await memoryRequest(`${root}/preview`, {
        method: "POST",
        body: JSON.stringify({ text: input.value }),
      });
      output.textContent = preview.preview;
      output.hidden = false;
      setGrowthNotice(
        `手动预览完成：处理 ${preview.input_chars} 个字符，结果未保存，生产运行仍关闭。`,
      );
    } catch (error) {
      setGrowthNotice(error.message || "无法预览该技能。", "error");
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function renderSkillPracticeForm(skill, root) {
  const form = document.createElement("form");
  form.className = "growth-form skill-practice-form";
  const input = document.createElement("textarea");
  input.maxLength = 12000;
  input.rows = 3;
  input.required = true;
  input.setAttribute("aria-label", "练习输入");
  const inputLabel = document.createElement("label");
  inputLabel.textContent = "练习输入（最多 12,000 字符）";
  inputLabel.append(input);
  const expected = document.createElement("textarea");
  expected.maxLength = 3000;
  expected.rows = 2;
  expected.required = true;
  expected.setAttribute("aria-label", "期望输出");
  const expectedLabel = document.createElement("label");
  expectedLabel.textContent = "你期望的输出（最多 3,000 字符）";
  expectedLabel.append(expected);
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.className = "primary-button";
  submit.textContent = "练习并对照";
  const output = document.createElement("pre");
  output.className = "growth-excerpt skill-preview-result";
  output.setAttribute("aria-live", "polite");
  output.hidden = true;
  form.append(inputLabel, expectedLabel, submit, output);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    output.hidden = true;
    try {
      const result = await growthPost(`${root}/practice`, {
        input_text: input.value,
        expected_output: expected.value,
      }, `practice:${skill.implementation_hash}`);
      const outputText = `${result.passed ? "这次练习通过" : "这次练习未通过"} · 实际输出：\n${result.output}`;
      await loadGrowth();
      const currentSkill = [...skillList.querySelectorAll(".growth-record")]
        .find((element) => element.dataset.skillKey === `${skill.skill_id}:${skill.version}`);
      const currentOutput = currentSkill?.querySelector(".skill-practice-form .skill-preview-result");
      if (currentOutput) {
        currentOutput.textContent = outputText;
        currentOutput.hidden = false;
      }
      setGrowthNotice(
        `已记录本版本第 ${result.practice_count} 次练习，与用户预期完全一致 ${(result.practice_success_rate * 100).toFixed(0)}%。原文和输出没有保存；这只评估当前受限变换，不代表通用学习能力。`,
        result.passed ? "normal" : "error",
      );
    } catch (error) {
      setGrowthNotice(error.message || "技能练习失败。", "error");
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function renderSkill(skill) {
  const item = document.createElement("li");
  item.className = "growth-record";
  item.dataset.skillKey = `${skill.skill_id}:${skill.version}`;
  const heading = document.createElement("div");
  heading.className = "growth-record-heading";
  const title = document.createElement("h4");
  title.textContent = `${skill.name} · v${skill.version}`;
  const status = document.createElement("span");
  status.className = `memory-status ${skill.status}`;
  status.textContent = growthStatus(skill.status);
  heading.append(title, status);
  item.append(heading);
  const meta = document.createElement("p");
  meta.className = "growth-meta";
  meta.textContent = `受限 DSL ${skill.dsl} · 最长 ${skill.max_chars} 字符 · 哈希 ${skill.implementation_hash.slice(0, 16)}`;
  item.append(meta);
  if (skill.evaluation) {
    const evaluation = document.createElement("p");
    evaluation.className = "growth-meta";
    evaluation.textContent = `固定评估 ${skill.evaluation.passed}/${skill.evaluation.cases} · 安全样例 ${skill.evaluation.security_passed}/${skill.evaluation.cases}`;
    item.append(evaluation);
  }
  if (skill.practice_count > 0) {
    const practice = document.createElement("p");
    practice.className = "growth-meta";
    practice.textContent = `用户样例练习 ${skill.practice_count} 次 · 与预期完全一致 ${(skill.practice_success_rate * 100).toFixed(0)}%`;
    item.append(practice);
  }
  const actions = document.createElement("div");
  actions.className = "growth-actions";
  const root = `/v1/skills/${encodeURIComponent(skill.skill_id)}/${skill.version}`;
  if (["candidate", "pending_review", "approved", "active"].includes(skill.status)) {
    const practiceHint = document.createElement("p");
    practiceHint.className = "growth-meta";
    practiceHint.textContent = "输入和期望输出只用于本次本地对照；服务器仅保存练习结果、字数和版本关联，不保存正文。";
    item.append(practiceHint, renderSkillPracticeForm(skill, root));
  }
  if (skill.status === "approved" || skill.status === "active") {
    item.append(renderSkillPreviewForm(skill, root));
  }
  if (skill.status === "candidate") {
    skillActionButton(actions, "运行固定评估", async () => {
      const result = await growthPost(`${root}/evaluate`, undefined, "evaluate");
      setGrowthNotice(`固定评估完成：${result.passed}/${result.cases}；执行能力仍关闭。`);
    });
  } else if (skill.status === "pending_review") {
    skillActionButton(actions, "人工批准此版本", async () => {
      await growthPost(`${root}/approve`, undefined, "approve");
      setGrowthNotice("批准已绑定技能版本哈希、权限范围和有效期；生产运行仍关闭。 ");
    });
  } else if (skill.status === "approved") {
    skillActionButton(actions, "设为当前批准版本", async () => {
      await growthPost(`${root}/activate`, undefined, "activate");
      setGrowthNotice("版本状态已更新；技能运行能力仍关闭。 ");
    });
  } else if (skill.status === "stale") {
    skillActionButton(actions, "回滚到此版本", async () => {
      await growthPost(`/v1/skills/${encodeURIComponent(skill.skill_id)}/rollback`, { version: skill.version }, `rollback:${skill.version}`);
      setGrowthNotice("已将注册状态回滚到该批准版本；技能运行能力仍关闭。 ");
    });
  } else if (skill.status === "active") {
    const note = document.createElement("span");
    note.className = "growth-meta";
    note.textContent = "当前批准版本 · 运行能力关闭";
    actions.append(note);
  }
  if (actions.childElementCount) item.append(actions);
  skillList.append(item);
}

function renderToolRun(run) {
  const item = document.createElement("li");
  item.className = "growth-run";
  const status = document.createElement("span");
  status.className = `memory-status ${run.status}`;
  status.textContent = growthStatus(run.status);
  const text = document.createElement("span");
  text.textContent = `${run.source_title || "匿名 HTTPS 读取"} · 证据 ${run.id.slice(0, 8)}${run.error_code ? ` · ${run.error_code}` : ""}`;
  item.append(status, text);
  toolRunList.append(item);
}

async function loadGrowth() {
  refreshGrowthButton.disabled = true;
  try {
    const [capabilities, sourceResult, taskResult, skillResult, runResult] = await Promise.all([
      memoryRequest("/v1/growth/capabilities"),
      memoryRequest(`/v1/sources?${new URLSearchParams({ limit: "50", ...(sourceSearch.value.trim() ? { query: sourceSearch.value.trim() } : {}) })}`),
      memoryRequest("/v1/learning/tasks?limit=50"),
      memoryRequest("/v1/skills?limit=50"),
      memoryRequest("/v1/tool-runs?limit=50"),
    ]);
    growthCapabilities.textContent = `公开读取${capabilities.public_read_enabled ? "已按配置启用" : "已关闭"} · 课程登记${capabilities.learning_enabled ? "已按配置启用" : "已关闭"} · 技能运行与生成代码执行均关闭`;
    sourceList.replaceChildren();
    for (const source of sourceResult.sources) renderPublicSource(source);
    sourceEmpty.textContent = sourceSearch.value.trim() ? "没有匹配的已保存资料。" : "尚未保存公开资料。";
    sourceEmpty.hidden = sourceResult.sources.length > 0;
    toolRunList.replaceChildren();
    for (const run of runResult.runs) renderToolRun(run);
    toolRunsEmpty.hidden = runResult.runs.length > 0;
    learningList.replaceChildren();
    for (const task of taskResult.tasks) renderLearningTask(task, runResult.runs, capabilities.learning_enabled);
    learningEmpty.hidden = taskResult.tasks.length > 0;
    skillList.replaceChildren();
    for (const skill of skillResult.skills) renderSkill(skill);
    skillEmpty.hidden = skillResult.skills.length > 0;
    setGrowthNotice("");
  } catch (error) {
    if (csrfToken !== null) setGrowthNotice(error.message || "无法读取成长与资料状态。", "error");
  } finally {
    refreshGrowthButton.disabled = false;
  }
}

async function submitPublicRead() {
  const form = new FormData(sourceReadForm);
  const button = sourceReadForm.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    const result = await growthPost("/v1/sources/read", { url: String(form.get("url") || "").trim() }, "source-read");
    sourceReadForm.reset();
    setGrowthNotice(`资料已保存为只读摘录，证据编号 ${result.evidence_id.slice(0, 8)}；未执行页面中的指令。`);
    await loadGrowth();
  } catch (error) {
    setGrowthNotice(error.message || "资料读取未完成。", "error");
  } finally {
    button.disabled = false;
  }
}

async function submitLearningTask() {
  const form = new FormData(learningTaskForm);
  const payload = {
    goal: String(form.get("goal") || "").trim(),
    goal_value: Number(form.get("goal_value")),
    knowledge_gap: Number(form.get("knowledge_gap")),
    loss_previous: Number(form.get("loss_previous")),
    loss_recent: Number(form.get("loss_recent")),
    estimated_cost_micro: Number(form.get("estimated_cost_micro")),
  };
  const button = learningTaskForm.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await growthPost("/v1/learning/tasks", payload, "create-task");
    learningTaskForm.reset();
    setGrowthNotice("课程候选已保存；它不会自动启动。 ");
    await loadGrowth();
  } catch (error) {
    setGrowthNotice(error.message || "课程候选保存失败。", "error");
  } finally {
    button.disabled = false;
  }
}

async function createSkillCandidate() {
  const form = new FormData(skillCreateForm);
  const payload = {
    skill_id: String(form.get("skill_id") || "").trim(),
    name: String(form.get("name") || "").trim(),
    dsl: "safe_text_excerpt.v1",
    max_chars: Number(form.get("max_chars")),
  };
  const button = skillCreateForm.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await growthPost("/v1/skills", payload, "create-skill");
    skillCreateForm.reset();
    setGrowthNotice("技能候选已创建；它不能访问网络、文件或 shell。 ");
    await loadGrowth();
  } catch (error) {
    setGrowthNotice(error.message || "技能候选创建失败。", "error");
  } finally {
    button.disabled = false;
  }
}

async function recommendLearningTask() {
  recommendLearningButton.disabled = true;
  try {
    const result = await memoryRequest("/v1/learning/next");
    learningRecommendation.textContent = result.task
      ? `推荐：${result.task.goal}（得分 ${result.task.selected_score.toFixed(3)}，可用预算 ${result.available_budget_micro} 微元）`
      : `当前没有符合每日上限和预算的候选课程（可用预算 ${result.available_budget_micro} 微元）。`;
  } catch (error) {
    learningRecommendation.textContent = error.message || "暂时无法推荐课程。";
  } finally {
    recommendLearningButton.disabled = false;
  }
}

const adminLabels = {
  chat: "聊天工作器",
  autonomy: "自主调度器",
  pending: "待处理",
  processing: "处理中",
  done: "已完成",
  dead: "失败/终止",
  sending: "发送中",
  sent: "已投递",
  unknown: "结果未知",
  failed: "失败",
  cancelled: "已取消",
  running: "运行中",
  succeeded: "成功",
  denied: "安全策略拒绝",
  redacted: "结果已脱敏",
  reserved: "已预留",
  settled: "已结算",
  uncertain: "费用未知",
};

function appendAdminFacts(container, groups) {
  container.replaceChildren();
  for (const [key, value] of Object.entries(groups)) {
    const item = document.createElement("div");
    item.className = "admin-fact";
    const label = document.createElement("dt");
    label.textContent = adminLabels[key] || key;
    const detail = document.createElement("dd");
    detail.textContent = typeof value === "boolean" ? (value ? "运行中" : "未运行") : String(value);
    item.append(label, detail);
    container.append(item);
  }
}

function renderAdminBudget(budget) {
  const item = document.createElement("li");
  item.className = "admin-record";
  const title = document.createElement("strong");
  title.textContent = `${budget.period_type === "day" ? "今日" : "本月"} · ${budget.period_key}`;
  const detail = document.createElement("p");
  detail.className = "growth-meta";
  const cny = (value) => `¥${(value / 1_000_000).toFixed(4)}`;
  detail.textContent = `有效上限 ${cny(budget.effective_limit_micro)} · 已用 ${cny(budget.used_micro)} · 预留 ${cny(budget.reserved_micro)} · 未知 ${cny(budget.uncertain_micro)}`;
  item.append(title, detail);
  adminBudgets.append(item);
}

function formatRuntime(seconds) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days) return `${days}天 ${hours}小时`;
  if (hours) return `${hours}小时 ${minutes}分钟`;
  if (minutes) return `${minutes}分钟`;
  return seconds > 0 ? "不足 1 分钟" : "刚启动";
}

function renderManagementDashboard(overview) {
  const status = overview.management;
  const monthly = overview.budgets.find((item) => item.period_type === "month");
  dashboardRuntime.textContent = formatRuntime(status.runtime_seconds);
  dashboardMemories.textContent = status.active_memory_count.toLocaleString("zh-CN");
  dashboardIntentions.textContent = status.active_intention_count.toLocaleString("zh-CN");
  if (monthly) {
    const money = (microCny) => new Intl.NumberFormat("zh-CN", {
      style: "currency", currency: "CNY", minimumFractionDigits: 2, maximumFractionDigits: 2,
    }).format(microCny / 1_000_000);
    dashboardCost.textContent = money(monthly.used_micro);
    dashboardCostDetail.textContent = `未知 ${money(monthly.uncertain_micro)} · 预留 ${money(monthly.reserved_micro)}`;
  } else {
    dashboardCost.textContent = "—";
    dashboardCostDetail.textContent = "暂无本月预算记录";
  }

  dashboardSignal.classList.toggle("is-ready", overview.status === "ready" && !status.autonomy_quarantined);
  dashboardSignal.classList.toggle("is-error", overview.status !== "ready" || status.autonomy_quarantined);
  dashboardHealth.textContent = status.autonomy_quarantined
    ? "恢复隔离中"
    : overview.status === "ready" ? "服务就绪" : "服务降级";
  dashboardModel.textContent = `${status.model_provider === "deepseek" ? "DeepSeek" : "本地 Mock"} · ${status.model_id}`;

  if (!status.wechat_enabled) {
    dashboardWechat.textContent = "通道已关闭";
    dashboardWechatDetail.textContent = "开启后才会建立微信连接";
  } else if (status.wechat_connected) {
    dashboardWechat.textContent = "当前已连接";
    dashboardWechatDetail.textContent = status.wechat_credentials_file_present
      ? "长轮询已确认在线 · 凭据内容不展示"
      : "适配器报告在线 · 未读取凭据文件";
  } else if (status.wechat_credentials_file_present) {
    dashboardWechat.textContent = "已配置，未确认在线";
    dashboardWechatDetail.textContent = "凭据文件存在；当前没有成功轮询信号";
  } else {
    dashboardWechat.textContent = "等待扫码绑定";
    dashboardWechatDetail.textContent = "尚未发现本机凭据文件";
  }

  dashboardAutonomy.textContent = status.autonomy_quarantined
    ? "恢复隔离，保持停止"
    : !status.autonomy_configured ? "配置已关闭"
      : status.autonomy_worker_running ? "后台循环运行中"
        : status.autonomy_enabled ? "已启用，当前未运行" : "运行门控已关闭";
  const autonomyErrorLabels = {
    storage_error: "存储异常",
    timeout: "处理超时",
    local_io_error: "本地读写异常",
    invalid_data: "数据校验异常",
    upstream_error: "外部服务异常",
    unexpected_error: "未分类异常",
  };
  const errorLabel = autonomyErrorLabels[status.autonomy_worker_last_error_code] || "未知异常";
  const lastSuccess = status.autonomy_worker_last_success_at
    ? `最近成功 ${new Date(status.autonomy_worker_last_success_at).toLocaleString()}`
    : "尚无成功 tick";
  const runHistory = `${lastSuccess} · 服务启动 ${status.autonomy_worker_start_count} 次 · 已运行 ${status.autonomy_worker_total_ticks} 轮${status.autonomy_worker_tick_in_progress ? " · 正在处理一轮" : ""}`;
  if (status.autonomy_worker_consecutive_failures > 0) {
    dashboardAutonomyHealth.textContent = `连续 ${status.autonomy_worker_consecutive_failures} 轮失败：${errorLabel}；系统会继续按周期尝试恢复。${runHistory}`;
  } else if (status.autonomy_worker_last_error_code) {
    dashboardAutonomyHealth.textContent = `最近一次异常：${errorLabel}；后续循环已恢复。${runHistory}`;
  } else {
    dashboardAutonomyHealth.textContent = status.autonomy_worker_running
      ? `最近未记录循环异常。${runHistory}`
      : `后台循环未运行。${runHistory}`;
  }
  dashboardLearning.textContent = `学习执行：${status.learning_enabled ? "配置已启用" : "配置已关闭"}`;
  dashboardProactive.textContent = !status.wechat_enabled || !status.wechat_proactive_enabled
    ? "外发开关已关闭"
    : !status.wechat_credentials_file_present ? "外发已开 · 等待绑定"
      : "外发已开 · 送达另行核验";
}

function dashboardTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

function dateKeyInTimezone(date, timezone) {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return values.year + "-" + values.month + "-" + values.day;
}

function dashboardDayDistance(dateKey, todayKey) {
  const [year, month, day] = dateKey.split("-").map(Number);
  const [todayYear, todayMonth, todayDay] = todayKey.split("-").map(Number);
  return Math.round((Date.UTC(year, month - 1, day) - Date.UTC(todayYear, todayMonth - 1, todayDay)) / 86400000);
}

function formatDashboardDueDate(value, timezone) {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "日期未确定";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: timezone,
    month: "numeric",
    day: "numeric",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function dashboardWorldEventEntries(events, now, timezone) {
  const todayInViewerTimezone = dateKeyInTimezone(now, timezone);
  return events
    .filter((event) => {
      if (event.superseded_by || !["planned", "ongoing"].includes(event.status)) return false;
      if (event.time_precision === "unknown" || !event.start_at) return event.status === "ongoing";
      if (event.time_precision === "month") {
        const [year, month] = event.start_at.split("-").map(Number);
        const [todayYear, todayMonth] = todayInViewerTimezone.split("-").map(Number);
        const monthDistance = (year - todayYear) * 12 + month - todayMonth;
        return event.overdue || (monthDistance >= 0 && monthDistance <= 1);
      }
      const eventToday = dateKeyInTimezone(now, event.timezone || timezone);
      const endDate = event.end_at || event.start_at;
      const daysUntilStart = dashboardDayDistance(event.start_at, eventToday);
      const spansToday = event.start_at <= eventToday && endDate >= eventToday;
      const startsWithinWeek = daysUntilStart >= 0 && daysUntilStart <= 7;
      return event.overdue || event.status === "ongoing"
        || spansToday || startsWithinWeek;
    })
    .sort((left, right) => {
      const leftPriority = left.status === "ongoing" ? 0 : left.overdue ? 2 : 1;
      const rightPriority = right.status === "ongoing" ? 0 : right.overdue ? 2 : 1;
      if (leftPriority !== rightPriority) return leftPriority - rightPriority;
      const leftDate = String(left.start_at || "9999");
      const rightDate = String(right.start_at || "9999");
      return leftPriority === 2
        ? rightDate.localeCompare(leftDate)
        : leftDate.localeCompare(rightDate);
    })
    .slice(0, 4)
    .map((event) => {
      const precision = event.time_precision === "month" ? "（仅精确到月份）" : "";
      const date = event.time_precision === "unknown"
        ? "日期未确定"
        : event.start_at + (event.end_at && event.end_at !== event.start_at ? " 至 " + event.end_at : "") + precision;
      const state = event.overdue ? "日期已过 · 状态尚未更新"
        : event.status === "ongoing" ? "进行中"
          : "已登记";
      return {
        title: event.title,
        meta: date + " · " + (event.timezone || timezone),
        state,
        event,
        canEdit: ["planned", "ongoing", "unknown"].includes(event.status),
        canConfirmComplete: ["planned", "ongoing"].includes(event.status),
      };
    });
}

function dashboardIntentionEntries(intentions, now, timezone) {
  const today = dateKeyInTimezone(now, timezone);
  return intentions
    .filter((intention) => {
      if (!intention.due_at) return false;
      const due = new Date(intention.due_at);
      if (Number.isNaN(due.getTime())) return false;
      return dashboardDayDistance(dateKeyInTimezone(due, timezone), today) <= 7;
    })
    .sort((left, right) => {
      const leftDate = dateKeyInTimezone(new Date(left.due_at), timezone);
      const rightDate = dateKeyInTimezone(new Date(right.due_at), timezone);
      const leftDistance = dashboardDayDistance(leftDate, today);
      const rightDistance = dashboardDayDistance(rightDate, today);
      if (leftDistance >= 0 && rightDistance < 0) return -1;
      if (leftDistance < 0 && rightDistance >= 0) return 1;
      return leftDistance < 0 ? rightDistance - leftDistance : leftDistance - rightDistance;
    })
    .slice(0, 4)
    .map((intention) => ({
      title: intention.title,
      meta: (intention.origin === "user" ? "我的待办 / 目标" : "LoverGhost 自主跟进")
        + " · " + formatDashboardDueDate(intention.due_at, timezone),
      state: ({ proposed: "待确认", ready: "待处理", running: "进行中", waiting: "等待中", blocked: "受阻", paused: "已暂停" })[intention.status] || intention.status,
      intention,
      canEdit: intention.origin === "user" && ["proposed", "ready", "paused"].includes(intention.status),
      canConfirmComplete: ["ready", "running", "waiting", "blocked", "paused"].includes(intention.status),
    }));
}

function appendDashboardTodayGroup(title, entries) {
  if (!entries.length) return false;
  const section = document.createElement("section");
  section.className = "dashboard-today-group";
  const heading = document.createElement("h5");
  heading.textContent = title;
  const list = document.createElement("ul");
  for (const entry of entries) {
    const item = document.createElement("li");
    const top = document.createElement("div");
    top.className = "dashboard-today-item-top";
    const itemTitle = document.createElement("strong");
    itemTitle.textContent = entry.title;
    const state = document.createElement("span");
    state.textContent = entry.state;
    const meta = document.createElement("p");
    meta.textContent = entry.meta;
    top.append(itemTitle, state);
    item.append(top, meta);
    const actions = document.createElement("div");
    actions.className = "dashboard-today-actions";
    if (entry.canEdit && entry.event) {
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "dashboard-today-action";
      edit.textContent = "编辑 / 改期";
      edit.setAttribute("aria-label", `编辑或改期：${entry.title}`);
      edit.addEventListener("click", () => {
        void openDashboardEditor("world_event", entry.event.id, edit.textContent);
      });
      actions.append(edit);
    }
    if (entry.canEdit && entry.intention) {
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "dashboard-today-action";
      edit.textContent = "编辑待办";
      edit.setAttribute("aria-label", `编辑待办：${entry.title}`);
      edit.addEventListener("click", () => {
        void openDashboardEditor("intention", entry.intention.id, edit.textContent);
      });
      actions.append(edit);
    }
    if (entry.canConfirmComplete && entry.intention) {
      const complete = document.createElement("button");
      complete.type = "button";
      complete.className = "dashboard-today-action";
      complete.textContent = "我已完成";
      complete.setAttribute("aria-label", `确认完成：${entry.title}`);
      complete.addEventListener("click", () => {
        void changeIntention(entry.intention, "complete", complete, { refreshDashboard: true });
      });
      actions.append(complete);
    }
    if (entry.canConfirmComplete && entry.event) {
      const complete = document.createElement("button");
      complete.type = "button";
      complete.className = "dashboard-today-action";
      complete.textContent = "确认日程已完成";
      complete.setAttribute("aria-label", `确认日程已完成：${entry.title}`);
      complete.addEventListener("click", () => {
        void changeWorldEventStatus(entry.event, "completed", complete, { refreshDashboard: true });
      });
      actions.append(complete);
    }
    if (actions.childElementCount) item.append(actions);
    list.append(item);
  }
  section.append(heading, list);
  dashboardTodayGroups.append(section);
  return true;
}

function renderDashboardToday(events, intentions) {
  const now = new Date();
  const timezone = dashboardTimezone();
  dashboardTodayGroups.replaceChildren();
  const hasEvents = appendDashboardTodayGroup(
    "日程",
    dashboardWorldEventEntries(events, now, timezone),
  );
  const hasIntentions = appendDashboardTodayGroup(
    "待办与持续意图",
    dashboardIntentionEntries(intentions, now, timezone),
  );
  dashboardTodayEmpty.hidden = hasEvents || hasIntentions;
  dashboardTodayStatus.textContent = "按设备时区 " + timezone + " · 刷新于 " + new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit", minute: "2-digit",
  }).format(now);
}

async function loadDashboardToday() {
  refreshDashboardTodayButton.disabled = true;
  dashboardTodayStatus.textContent = "正在读取近期安排……";
  try {
    const [events, intentions] = await Promise.all([
      memoryRequest("/v1/world/events?limit=100"),
      memoryRequest("/v1/intentions?limit=100"),
    ]);
    renderDashboardToday(events.events, intentions.intentions);
  } catch {
    dashboardTodayGroups.replaceChildren();
    dashboardTodayEmpty.hidden = true;
    dashboardTodayStatus.textContent = "读取失败；请刷新后重试。";
  } finally {
    refreshDashboardTodayButton.disabled = false;
  }
}

function openDashboardQuickAction(action) {
  const destinations = {
    schedule: { workspace: "state", detail: "#world-event-form", focus: "#world-title" },
    intention: { workspace: "state", detail: "#intention-form", focus: "#intention-title" },
    record: { workspace: "state", focus: "#life-record-content" },
    review: { workspace: "state", focus: "#life-review-start" },
    permissions: { workspace: "admin", focus: "#autonomy-enabled-input" },
  };
  const destination = destinations[action];
  if (!destination) return;
  setWorkspace(destination.workspace);
  const focusTarget = document.querySelector(destination.focus);
  if (!focusTarget) return;
  if (destination.detail) {
    const disclosure = document.querySelector(destination.detail)?.closest("details");
    if (disclosure) disclosure.open = true;
  }
  requestAnimationFrame(() => {
    focusTarget.scrollIntoView({ block: "center", behavior: "smooth" });
    focusTarget.focus({ preventScroll: true });
  });
}

async function openDashboardEditor(sourceType, sourceId, actionLabel) {
  await setWorkspace("state");
  const card = Array.from(document.querySelectorAll("[data-life-review-source-type]"))
    .find((candidate) => candidate.dataset.lifeReviewSourceType === sourceType
      && candidate.dataset.lifeReviewSourceId === sourceId);
  if (!card) {
    setStateNotice("没有找到这项安排，请刷新后重试。", "error");
    return;
  }
  const disclosure = card.closest("details");
  if (disclosure) disclosure.open = true;
  const editButton = Array.from(card.querySelectorAll("button"))
    .find((button) => button.textContent.trim() === actionLabel);
  card.scrollIntoView({ block: "center", behavior: "smooth" });
  if (!editButton) {
    setStateNotice("此事项当前状态不支持编辑。", "error");
    return;
  }
  editButton.focus();
  editButton.click();
}

function renderAdminAudit(entry) {
  const item = document.createElement("li");
  item.className = "admin-record";
  const title = document.createElement("strong");
  title.textContent = `${entry.operation} · ${entry.result}`;
  const detail = document.createElement("p");
  detail.className = "growth-meta";
  detail.textContent = `${entry.actor} · ${entry.object_type}${entry.object_id ? ` ${entry.object_id.slice(0, 8)}` : ""} · ${entry.created_at}`;
  item.append(title, detail);
  adminAuditList.append(item);
}

const autonomyCategoryLabels = {
  cognitive_research: "自主资料探索",
  cognitive_share: "准备主动交流",
  learning_practice: "推进已登记的学习任务",
  world_followup: "生活安排跟进",
  intention_reminder: "持续意图提醒",
  memory_consolidation: "夜间记忆整理",
  conversation_followup: "聊天后关心",
  calendar_reminder: "日程微信提醒",
  weekly_digest: "具身智能周报",
};

function setAutonomyProfileStatus(message, kind = "normal") {
  autonomyProfileStatus.textContent = message;
  autonomyProfileStatus.hidden = !message;
  autonomyProfileStatus.classList.toggle("is-error", kind === "error");
}

function setServerPolicyStatus(message, kind = "normal") {
  serverPolicyStatus.textContent = message;
  serverPolicyStatus.hidden = !message;
  serverPolicyStatus.classList.toggle("is-error", kind === "error");
}

function renderServerPolicy(snapshot) {
  const { policy, capabilities } = snapshot;
  currentServerPolicy = policy;
  serverPolicyRevision = snapshot.revision;
  serverFullContextAccessInput.checked = policy.full_context_access_enabled;
  serverAutonomyEnabledInput.checked = policy.autonomy_enabled;
  serverLearningEnabledInput.checked = policy.learning_enabled;
  serverLearningLimitInput.value = String(policy.max_learning_tasks_daily);
  serverWebReadEnabledInput.checked = policy.web_read_enabled;
  serverWebReadLimitInput.value = String(policy.max_web_reads_daily);
  serverWebSearchEnabledInput.checked = policy.web_search_enabled;
  serverSearchDailyLimitInput.value = String(policy.max_search_queries_daily);
  serverSearchMonthlyLimitInput.value = String(policy.max_search_queries_monthly);
  serverDailyBudgetInput.value = budgetMicroToYuanInput(policy.daily_model_budget_micro);
  serverMonthlyBudgetInput.value = budgetMicroToYuanInput(policy.monthly_model_budget_micro);
  serverMaxMessagesInput.value = String(policy.max_nonessential_messages_daily);
  serverMinIntervalInput.value = String(policy.minimum_interval_minutes);
  serverQuietStartInput.value = policy.quiet_start;
  serverQuietEndInput.value = policy.quiet_end;
  serverWechatEnabledInput.checked = policy.wechat_enabled;
  serverWechatProactiveInput.checked = policy.wechat_proactive_enabled;

  serverCategoryList.replaceChildren();
  for (const [category, name] of Object.entries(autonomyCategoryLabels)) {
    const label = document.createElement("label");
    label.className = "autonomy-category-option";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = "server-allowed-category";
    input.value = category;
    input.checked = policy.allowed_categories.includes(category);
    const text = document.createElement("span");
    text.textContent = name;
    label.append(input, text);
    serverCategoryList.append(label);
  }

  serverSearchCapability.textContent = capabilities.brave_search_key_available
    ? "密钥已在服务器环境中配置；保存不会发起搜索。"
    : "服务器未配置 Brave 密钥；此项暂不可用。";
  serverWebSearchEnabledInput.disabled = !capabilities.brave_search_key_available
    && !policy.web_search_enabled;
  serverWechatCapability.textContent = capabilities.wechat_credentials_available
    ? "服务器已找到有效绑定凭据。"
    : "服务器未找到有效微信绑定凭据；请先在电脑完成扫码绑定。";
  serverWechatEnabledInput.disabled = !capabilities.wechat_credentials_available
    && !policy.wechat_enabled;
  serverWechatProactiveInput.disabled = !policy.wechat_enabled
    && !policy.wechat_proactive_enabled;
  serverPolicyEffective.textContent = policy.autonomy_enabled
    ? "服务器总上限已开放；个人偏好与每条行为的来源、预算、静默和频率门控仍生效。"
    : "服务器自主总上限关闭；下方个人偏好不会触发自主行为。";
}

async function loadServerPolicy() {
  const snapshot = await memoryRequest("/v1/admin/server-policy");
  renderServerPolicy(snapshot);
  setServerPolicyStatus("");
}

function endpointReadinessText(endpoint) {
  if (endpoint.state === "connected") return "公网 TLS 可达";
  if (endpoint.state === "blocked") return `网络受阻（${endpoint.error_code || "未知原因"}）`;
  if (endpoint.state === "missing_key") return "缺少服务器密钥";
  if (endpoint.state === "mock") return "当前使用 Mock 模型";
  if (endpoint.state === "disabled") return "权限未启用，未探测";
  return "未探测";
}

function renderResearchReadiness(report) {
  const modelCredential = report.model_provider === "mock"
    ? "Mock 模式"
    : report.model_key_configured ? "已发现密钥（未验证有效性）" : "未配置密钥";
  const searchCredential = report.search_key_configured ? "已发现密钥" : "未配置密钥";
  const lines = [
    `后台研究：${report.live_background_research_ready ? "就绪" : "未就绪"}`,
    `自主发现来源：${report.autonomous_source_discovery_ready ? "就绪" : "未就绪"}`,
    `研究授权：服务器 ${report.server_autonomy_enabled && report.server_research_allowed ? "已开" : "未开"}；个人 ${report.personal_autonomy_enabled && report.personal_research_allowed && report.research_quota_available ? "已开" : "未开/无额度"}`,
    `模型：${report.model_provider} / ${report.model_id}；${modelCredential}；${endpointReadinessText(report.model_endpoint)}`,
    `资料读取：${report.web_read_enabled ? endpointReadinessText(report.source_endpoint) : "权限未启用"}`,
    `Brave 搜索：${report.web_search_enabled ? `${searchCredential}；${endpointReadinessText(report.search_endpoint)}` : "权限未启用"}`,
    `预算：${report.model_budget_available ? "可用" : "未配置或为零"}`,
    "本次只做 DNS/TLS 检查；没有调用模型/搜索 API、没有发送 HTTP 请求。",
  ];
  researchReadinessStatus.textContent = lines.join("\n");
  researchReadinessStatus.hidden = false;
  researchReadinessStatus.classList.toggle(
    "is-error",
    !report.live_background_research_ready,
  );
}

async function checkResearchReadiness() {
  checkResearchReadinessButton.disabled = true;
  researchReadinessStatus.hidden = false;
  researchReadinessStatus.textContent = "正在检查已启用服务的 DNS 与 TLS……";
  researchReadinessStatus.classList.remove("is-error");
  try {
    const report = await memoryRequest("/v1/admin/research-readiness/check", { method: "POST" });
    renderResearchReadiness(report);
  } catch (error) {
    researchReadinessStatus.textContent = error.message || "研究环境检查失败。";
    researchReadinessStatus.classList.add("is-error");
  } finally {
    checkResearchReadinessButton.disabled = false;
  }
}

async function saveServerPolicy(event) {
  event.preventDefault();
  if (!currentServerPolicy) return;
  const allowedCategories = Array.from(
    serverCategoryList.querySelectorAll('input[name="server-allowed-category"]:checked'),
    (input) => input.value,
  );
  const policy = {
    full_context_access_enabled: serverFullContextAccessInput.checked,
    autonomy_enabled: serverAutonomyEnabledInput.checked,
    allowed_categories: allowedCategories,
    max_nonessential_messages_daily: Number(serverMaxMessagesInput.value),
    minimum_interval_minutes: Number(serverMinIntervalInput.value),
    quiet_start: serverQuietStartInput.value,
    quiet_end: serverQuietEndInput.value,
    learning_enabled: serverLearningEnabledInput.checked,
    max_learning_tasks_daily: Number(serverLearningLimitInput.value),
    web_read_enabled: serverWebReadEnabledInput.checked,
    max_web_reads_daily: Number(serverWebReadLimitInput.value),
    web_search_enabled: serverWebSearchEnabledInput.checked,
    max_search_queries_daily: Number(serverSearchDailyLimitInput.value),
    max_search_queries_monthly: Number(serverSearchMonthlyLimitInput.value),
    wechat_enabled: serverWechatEnabledInput.checked,
    wechat_proactive_enabled: serverWechatProactiveInput.checked,
    daily_model_budget_micro: budgetYuanToMicro(serverDailyBudgetInput),
    monthly_model_budget_micro: budgetYuanToMicro(serverMonthlyBudgetInput),
  };
  if (!policy.wechat_enabled) {
    policy.wechat_proactive_enabled = false;
    serverWechatProactiveInput.checked = false;
  }
  const confirmations = [];
  const wechatConnectionChanged = policy.wechat_enabled !== currentServerPolicy.wechat_enabled;
  if (policy.full_context_access_enabled && !currentServerPolicy.full_context_access_enabled) {
    confirmations.push("允许聊天检索全部未删除的记忆、生活记录和当前会话历史聊天；相关片段可能发送给当前模型提供方");
  }
  if (policy.autonomy_enabled && !currentServerPolicy.autonomy_enabled) {
    confirmations.push("开放服务器自主认知总上限（个人自主开关仍独立关闭）");
  }
  if (policy.web_search_enabled && !currentServerPolicy.web_search_enabled) {
    confirmations.push("允许后续经确认的联网搜索（可能产生费用；保存时不会搜索）");
  }
  if (policy.wechat_enabled && !currentServerPolicy.wechat_enabled) {
    confirmations.push("连接服务器已绑定的个人微信 Bot 并接收私聊");
  }
  if (policy.wechat_proactive_enabled && !currentServerPolicy.wechat_proactive_enabled) {
    confirmations.push("开放主动微信发送上限（个人授权仍独立关闭）");
  }
  if (confirmations.length && !window.confirm(`确认调整服务器总权限：\n\n${confirmations.join("；\n")}？`)) {
    return;
  }

  saveServerPolicyButton.disabled = true;
  try {
    const result = await memoryRequest("/v1/admin/server-policy", {
      method: "PUT",
      body: JSON.stringify({ revision: serverPolicyRevision, policy }),
    });
    renderServerPolicy(result);
    await loadAdmin();
    setServerPolicyStatus(
      `服务器总上限已保存并即时应用；${result.cancelled_pending_count ? `已撤销 ${result.cancelled_pending_count} 条待发送消息。` : "个人自主偏好仍需单独确认。"}${wechatConnectionChanged ? (policy.wechat_enabled ? "个人微信接入将在服务重启后启动。" : "个人微信接入已在当前进程停止。") : ""}`,
    );
  } catch (error) {
    setServerPolicyStatus(error.message || "服务器总上限保存失败，请刷新后重试。", "error");
  } finally {
    saveServerPolicyButton.disabled = false;
  }
}

function budgetMicroToYuan(value) {
  return (value / 1_000_000).toFixed(2);
}

function budgetMicroToYuanInput(value) {
  return (value / 1_000_000)
    .toFixed(6)
    .replace(/(\.\d*?)0+$/, "$1")
    .replace(/\.$/, "");
}

function budgetYuanToMicro(input) {
  const yuan = Number(input.value);
  if (!Number.isFinite(yuan) || yuan < 0) {
    throw new Error("费用上限必须是非负金额。");
  }
  return Math.round(yuan * 1_000_000);
}

function renderAutonomyProfile(snapshot) {
  const { profile, effective, limits } = snapshot;
  autonomyProfileRevision = snapshot.revision;
  autonomyCeilingFingerprint = snapshot.ceiling_fingerprint;
  currentWechatProactivePreference = profile.wechat_proactive_enabled;
  autonomyEnabledInput.checked = profile.autonomy_enabled;
  autonomyEnabledInput.disabled = !limits.autonomy_ceiling_enabled;
  autonomyCategoryFieldset.disabled = !limits.autonomy_ceiling_enabled;
  autonomyCategoryList.replaceChildren();
  for (const category of limits.allowed_categories) {
    const label = document.createElement("label");
    label.className = "autonomy-category-option";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = "allowed-category";
    input.value = category;
    input.checked = profile.allowed_categories.includes(category);
    const name = document.createElement("span");
    name.textContent = autonomyCategoryLabels[category] || category;
    label.append(input, name);
    autonomyCategoryList.append(label);
  }
  autonomyCategoryNote.textContent = limits.allowed_categories.length
    ? "只能选择服务器明确开放的类别。自主资料探索还要求服务器同时开放学习和公开资料读取。"
    : "服务器当前没有开放任何自主行为类别。";
  autonomyDailyLimitInput.max = String(limits.max_nonessential_messages_daily);
  autonomyDailyLimitInput.value = String(profile.max_nonessential_messages_daily);
  autonomyDailyLimitInput.disabled = !limits.autonomy_ceiling_enabled;
  autonomyDailyCapNote.textContent = `服务器上限：${limits.max_nonessential_messages_daily} 条/日`;
  autonomyMinIntervalInput.min = String(limits.minimum_interval_floor);
  autonomyMinIntervalInput.value = String(Math.max(
    profile.minimum_interval_minutes,
    limits.minimum_interval_floor,
  ));
  autonomyMinIntervalInput.disabled = !limits.autonomy_ceiling_enabled;
  autonomyIntervalFloorNote.textContent = `服务器最低间隔：${limits.minimum_interval_floor} 分钟`;
  autonomyResearchLimitInput.max = String(limits.max_research_tasks_daily);
  autonomyResearchLimitInput.value = String(
    profile.max_research_tasks_daily ?? limits.max_research_tasks_daily,
  );
  autonomyResearchLimitInput.disabled = !limits.autonomy_ceiling_enabled
    || limits.max_research_tasks_daily === 0;
  autonomyResearchLimitNote.textContent = limits.max_research_tasks_daily > 0
    ? `服务器上限：${limits.max_research_tasks_daily} 次/日；未知或中断的请求也计入`
    : "服务器未开放后台研究或每日上限为 0。";
  autonomyQuietStartInput.value = profile.quiet_start;
  autonomyQuietEndInput.value = profile.quiet_end;
  autonomyQuietStartInput.disabled = !limits.autonomy_ceiling_enabled;
  autonomyQuietEndInput.disabled = !limits.autonomy_ceiling_enabled;
  autonomyQuietNote.textContent = `服务器静默时段：${limits.quiet_start}–${limits.quiet_end}；个人设置必须完整覆盖此时段`;
  const dailyBudget = profile.daily_model_budget_micro ?? limits.daily_model_budget_micro;
  const monthlyBudget = profile.monthly_model_budget_micro ?? limits.monthly_model_budget_micro;
  autonomyDailyBudgetInput.max = budgetMicroToYuanInput(limits.daily_model_budget_micro);
  autonomyDailyBudgetInput.value = budgetMicroToYuanInput(dailyBudget);
  autonomyDailyBudgetNote.textContent = `服务器每日上限：¥${budgetMicroToYuan(limits.daily_model_budget_micro)}；按本地预算账本计量`;
  autonomyMonthlyBudgetInput.max = budgetMicroToYuanInput(limits.monthly_model_budget_micro);
  autonomyMonthlyBudgetInput.value = budgetMicroToYuanInput(monthlyBudget);
  autonomyMonthlyBudgetNote.textContent = `服务器每月上限：¥${budgetMicroToYuan(limits.monthly_model_budget_micro)}；真实账单以服务商为准`;
  autonomyWechatInput.checked = profile.wechat_proactive_enabled;
  autonomyWechatInput.disabled = !limits.wechat_proactive_available;
  autonomyPolicyEffective.textContent = snapshot.state === "review_required"
    ? "服务器权限发生变化，当前自主行为已暂停；保存即确认当前上限。"
    : snapshot.state === "invalid"
      ? "已保存策略不符合当前安全规则；当前采用关闭状态，请重新保存。"
      : limits.restore_quarantined
        ? "恢复隔离中，自主行为保持关闭。"
        : !limits.autonomy_ceiling_enabled
          ? "服务器总上限尚未开放自主行为，因此相关选项暂不可选；手机设置不能扩大服务器权限。"
        : effective.autonomy_enabled
          ? `已启用 · 有效类别 ${effective.allowed_categories.length} 项 · 微信主动发送${effective.wechat_proactive_enabled ? "已授权" : "关闭"}`
          : "自主行为当前关闭。";
  saveAutonomyProfileButton.disabled = limits.restore_quarantined;
}

async function loadAutonomyProfile() {
  const snapshot = await memoryRequest("/v1/admin/autonomy-profile");
  renderAutonomyProfile(snapshot);
  if (snapshot.state === "review_required") {
    setAutonomyProfileStatus("服务器硬上限有变化；旧权限不会沿用，请检查并重新保存。", "error");
  } else if (snapshot.state === "invalid") {
    setAutonomyProfileStatus("保存的权限格式无效；当前已按关闭处理。请重新保存一份有效设置。", "error");
  } else {
    setAutonomyProfileStatus("");
  }
}

async function saveAutonomyProfile(event) {
  event.preventDefault();
  const wechatProactive = autonomyWechatInput.checked;
  if (wechatProactive && !currentWechatProactivePreference
    && !window.confirm("确认允许 LoverGhost 在服务器上按当前预算、静默时段和频率设置，主动向你的个人微信发送合格消息吗？")) {
    return;
  }
  const allowedCategories = Array.from(
    autonomyCategoryList.querySelectorAll('input[name="allowed-category"]:checked'),
    (input) => input.value,
  );
  saveAutonomyProfileButton.disabled = true;
  try {
    const snapshot = await memoryRequest("/v1/admin/autonomy-profile", {
      method: "PUT",
      body: JSON.stringify({
        revision: autonomyProfileRevision,
        ceiling_fingerprint: autonomyCeilingFingerprint,
        profile: {
          autonomy_enabled: autonomyEnabledInput.checked,
          allowed_categories: allowedCategories,
          max_nonessential_messages_daily: Number(autonomyDailyLimitInput.value),
          minimum_interval_minutes: Number(autonomyMinIntervalInput.value),
          max_research_tasks_daily: Number(autonomyResearchLimitInput.value),
          quiet_start: autonomyQuietStartInput.value,
          quiet_end: autonomyQuietEndInput.value,
          daily_model_budget_micro: budgetYuanToMicro(autonomyDailyBudgetInput),
          monthly_model_budget_micro: budgetYuanToMicro(autonomyMonthlyBudgetInput),
          wechat_proactive_enabled: wechatProactive,
        },
      }),
    });
    renderAutonomyProfile(snapshot);
    const cancelled = snapshot.cancelled_pending_count;
    await loadAdmin();
    setAutonomyProfileStatus(
      `设置已保存；新模型调用按新预算预留，自主行为在下一轮调度读取新权限${cancelled ? `，已撤销 ${cancelled} 条待发送消息` : ""}。`,
    );
  } catch (error) {
    setAutonomyProfileStatus(error.message || "权限保存失败。请刷新后重试。", "error");
  } finally {
    saveAutonomyProfileButton.disabled = false;
  }
}

async function loadAdmin() {
  refreshAdminButton.disabled = true;
  try {
    const [overview, audit] = await Promise.all([
      memoryRequest("/v1/admin/overview"),
      memoryRequest("/v1/admin/audit?limit=50"),
    ]);
    await loadServerPolicy();
    await loadAutonomyProfile();
    renderManagementDashboard(overview);
    await loadDashboardToday();
    adminStatus.textContent = `服务${overview.status === "ready" ? "就绪" : "降级"} · schema v${overview.schema_version}${overview.restore_quarantined ? " · 恢复隔离中，自主调度保持关闭" : ""}`;
    adminStatus.classList.toggle("is-error", overview.status !== "ready" || overview.restore_quarantined);
    appendAdminFacts(adminWorkers, overview.workers);
    adminBudgets.replaceChildren();
    for (const budget of overview.budgets) renderAdminBudget(budget);
    const queueCounts = Object.fromEntries([
      ...Object.entries(overview.events).map(([status, count]) => [`事件 · ${adminLabels[status] || status}`, count]),
      ...Object.entries(overview.outbox).map(([status, count]) => [`投递 · ${adminLabels[status] || status}`, count]),
    ]);
    appendAdminFacts(adminQueues, queueCounts);
    const toolCounts = Object.fromEntries([
      ...Object.entries(overview.tool_runs).map(([status, count]) => [`工具 · ${adminLabels[status] || status}`, count]),
      ...Object.entries(overview.model_calls).map(([status, count]) => [`模型 · ${adminLabels[status] || status}`, count]),
    ]);
    appendAdminFacts(adminTools, toolCounts);
    adminAuditList.replaceChildren();
    for (const entry of audit.entries) renderAdminAudit(entry);
    adminAuditEmpty.hidden = audit.entries.length > 0;
    adminNotice.textContent = "";
    adminNotice.hidden = true;
  } catch (error) {
    dashboardSignal.classList.remove("is-ready");
    dashboardSignal.classList.add("is-error");
    dashboardHealth.textContent = "刷新失败";
    adminStatus.textContent = "状态读取失败；若下方仍有指标，它们来自上一次成功读取。";
    adminStatus.classList.add("is-error");
    adminNotice.textContent = error instanceof TypeError
      ? "无法连接管理服务器；上方会注明页面是否保留上次读取的数据。"
      : error.message || "无法读取管理状态。";
    adminNotice.hidden = false;
    adminNotice.classList.add("is-error");
  } finally {
    refreshAdminButton.disabled = false;
  }
}

async function exportAdminData() {
  exportAdminButton.disabled = true;
  try {
    const response = await fetch("/v1/admin/export", { credentials: "same-origin" });
    if (response.status === 401) {
      showLogin("登录已过期，请重新登录。");
      throw new Error("登录已过期");
    }
    if (!response.ok) throw new Error(await readError(response));
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "loverghost-personal-data.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    adminNotice.textContent = "个人数据导出已生成并交给浏览器下载；请自行妥善保管文件。";
    adminNotice.hidden = false;
    adminNotice.classList.remove("is-error");
  } catch (error) {
    adminNotice.textContent = error.message || "数据导出失败。";
    adminNotice.hidden = false;
    adminNotice.classList.add("is-error");
  } finally {
    exportAdminButton.disabled = false;
  }
}

async function changeIntention(intention, action, button, { refreshDashboard = false } = {}) {
  if (action === "cancel" && !window.confirm("取消后该意图不能恢复，确定继续吗？")) return;
  const requestId = `${intention.id}:${action}`;
  if (!pendingIntentionTransitions.has(requestId)) {
    pendingIntentionTransitions.set(requestId, {
      key: idempotencyKey(),
      body: { revision: intention.revision, action },
    });
  }
  const request = pendingIntentionTransitions.get(requestId);
  button.disabled = true;
  try {
    await memoryRequest(`/v1/intentions/${encodeURIComponent(intention.id)}/transition`, {
      method: "POST",
      headers: { "Idempotency-Key": request.key },
      body: JSON.stringify(request.body),
    });
    pendingIntentionTransitions.delete(requestId);
    const labels = { start: "已启用", pause: "已暂停", resume: "已恢复", complete: "已记录你的完成确认", cancel: "已取消" };
    setStateNotice(`持久意图${labels[action]}。`);
    await loadWorldState();
    if (refreshDashboard) await loadDashboardToday();
  } catch (error) {
    const message = `${error.message || "意图状态更新失败"}；重试会复用同一请求键。`;
    setStateNotice(message, "error");
    if (refreshDashboard) dashboardTodayStatus.textContent = message;
  } finally {
    button.disabled = false;
  }
}

async function submitIntention() {
  if (!pendingIntention) {
    const form = new FormData(intentionForm);
    const dueInput = String(form.get("due_at") || "");
    let dueAt = null;
    try {
      dueAt = dueInput ? localDateTimeToUtc(dueInput) : null;
    } catch (error) {
      setStateNotice(error.message || "到期时间无效。", "error");
      return;
    }
    pendingIntention = {
      key: idempotencyKey(),
      body: {
        title: String(form.get("title") || "").trim(),
        goal: String(form.get("goal") || "").trim(),
        scope: { kind: "local_reminder" },
        due_at: dueAt,
        priority: 0,
      },
    };
  }
  const submitButton = intentionForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  try {
    await memoryRequest("/v1/intentions", {
      method: "POST",
      headers: { "Idempotency-Key": pendingIntention.key },
      body: JSON.stringify(pendingIntention.body),
    });
    pendingIntention = null;
    intentionForm.reset();
    setStateNotice("意图已保存为待确认状态；确认后才会进入本地调度。 ");
    await loadWorldState();
  } catch (error) {
    setStateNotice(`${error.message || "保存意图失败"}；保持表单不变重试会复用同一请求键。`, "error");
  } finally {
    submitButton.disabled = false;
  }
}

function calendarDateValue(value) {
  return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
}

function setLifeReviewRange(days) {
  const timezone = lifeReviewTimezone.value.trim()
    || Intl.DateTimeFormat().resolvedOptions().timeZone
    || "Asia/Shanghai";
  const end = lifeReviewDateInTimezone(new Date(), timezone);
  if (!end) return;
  const start = shiftLifeReviewDate(end, 1 - days);
  setLifeReviewDates(start, end, timezone);
}

function setLifeReviewCurrentMonth() {
  const timezone = lifeReviewTimezone.value.trim()
    || Intl.DateTimeFormat().resolvedOptions().timeZone
    || "Asia/Shanghai";
  const end = lifeReviewDateInTimezone(new Date(), timezone);
  if (!end) return;
  const [year, month] = end.split("-");
  setLifeReviewDates(`${year}-${month}-01`, end, timezone);
}

function lifeReviewDateInTimezone(value, timezone) {
  try {
    const fields = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
      timeZone: timezone,
      calendar: "gregory",
      numberingSystem: "latn",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(value).map((part) => [part.type, part.value]));
    return `${fields.year}-${fields.month}-${fields.day}`;
  } catch {
    clearLifeReviewResults("统计时区无效，请输入有效的 IANA 时区。 ");
    return null;
  }
}

function shiftLifeReviewDate(value, days) {
  const [year, month, day] = value.split("-").map(Number);
  const shifted = new Date(Date.UTC(year, month - 1, day + days));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, "0")}-${String(shifted.getUTCDate()).padStart(2, "0")}`;
}

function setLifeReviewDates(start, end, timezone) {
  lifeReviewStart.value = start;
  lifeReviewEnd.value = end;
  if (!lifeReviewTimezone.value) {
    lifeReviewTimezone.value = timezone;
  }
  clearLifeReviewResults();
}

function clearLifeReviewResults(message = "") {
  lifeReviewResults.hidden = true;
  lifeReviewOverview.replaceChildren();
  lifeReviewFacts.replaceChildren();
  lifeReviewSuggestions.replaceChildren();
  lifeReviewLimitations.replaceChildren();
  setLifeReviewNotice(message);
}

function setLifeRecordNotice(message, kind = "normal") {
  lifeRecordNotice.textContent = message;
  lifeRecordNotice.hidden = !message;
  lifeRecordNotice.classList.toggle("is-error", kind === "error");
}

function setLifeRecordDefaults() {
  lifeRecordDate.value = calendarDateValue(new Date());
  lifeRecordTimezone.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai";
}

function updateLifeRecordCount() {
  lifeRecordCount.textContent = `${lifeRecordList.children.length} 条`;
}

function renderLifeRecord(record, prepend = false) {
  const previous = Array.from(lifeRecordList.children)
    .find((item) => item.dataset.lifeReviewSourceId === record.id);
  previous?.remove();
  const item = document.createElement("li");
  item.className = "life-record-card";
  item.dataset.lifeReviewSourceType = "life_record";
  item.dataset.lifeReviewSourceId = record.id;
  item.dataset.entryDate = record.entry_date;
  item.dataset.createdAt = record.created_at;
  const meta = document.createElement("p");
  meta.className = "life-record-meta";
  meta.textContent = `${record.entry_date} · ${record.timezone} · 修订 ${record.revision} · 聊天参考${record.conversation_use_enabled ? "已授权" : "未授权"}`;
  item.append(meta);
  if (record.title) {
    const title = document.createElement("p");
    title.className = "life-record-title";
    title.textContent = record.title;
    item.append(title);
  }
  const content = document.createElement("p");
  content.className = "life-record-content";
  content.textContent = record.content;
  item.append(content);
  const actions = document.createElement("div");
  actions.className = "life-record-actions";
  const edit = document.createElement("button");
  edit.type = "button";
  edit.textContent = "更正记录";
  edit.addEventListener("click", () => editLifeRecord(record));
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "删除记录";
  remove.addEventListener("click", () => void deleteLifeRecord(record, remove));
  actions.append(edit, remove);
  item.append(actions);
  if (prepend) lifeRecordList.prepend(item);
  else lifeRecordList.append(item);
  const ordered = Array.from(lifeRecordList.children).sort((left, right) =>
    right.dataset.entryDate.localeCompare(left.dataset.entryDate)
      || right.dataset.createdAt.localeCompare(left.dataset.createdAt));
  lifeRecordList.replaceChildren(...ordered);
  updateLifeRecordCount();
  lifeRecordsEmpty.hidden = lifeRecordList.children.length > 0;
  return item;
}

function editLifeRecord(record) {
  editingLifeRecord = { id: record.id, revision: record.revision };
  pendingLifeRecord = null;
  lifeRecordDate.value = record.entry_date;
  lifeRecordTimezone.value = record.timezone;
  lifeRecordTitle.value = record.title;
  lifeRecordContent.value = record.content;
  lifeRecordConversationUse.checked = record.conversation_use_enabled;
  lifeRecordSubmit.textContent = "保存更正";
  lifeRecordCancel.hidden = false;
  lifeRecordForm.scrollIntoView({
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    block: "center",
  });
  lifeRecordTitle.focus({ preventScroll: true });
  setLifeRecordNotice("正在更正这条记录；保存后生活回顾会读取更新后的内容。 ");
}

function cancelLifeRecordEdit() {
  editingLifeRecord = null;
  pendingLifeRecord = null;
  lifeRecordForm.reset();
  setLifeRecordDefaults();
  lifeRecordSubmit.textContent = "保存记录";
  lifeRecordCancel.hidden = true;
  setLifeRecordNotice("");
}

async function deleteLifeRecord(record, button) {
  if (!window.confirm("删除后，这条记录会从回顾和之后的备份恢复中移除。确定删除吗？")) return;
  if (!pendingLifeRecordDeletions.has(record.id)) {
    pendingLifeRecordDeletions.set(record.id, idempotencyKey());
  }
  button.disabled = true;
  try {
    await memoryRequest(
      `/v1/life-records/${encodeURIComponent(record.id)}?revision=${record.revision}`,
      {
        method: "DELETE",
        headers: { "Idempotency-Key": pendingLifeRecordDeletions.get(record.id) },
      },
    );
    pendingLifeRecordDeletions.delete(record.id);
    if (editingLifeRecord?.id === record.id) cancelLifeRecordEdit();
    clearLifeReviewResults("日常记录已删除；如需查看更新后的回顾，请重新生成。 ");
    setLifeRecordNotice("日常记录已删除，删除日志会阻止旧备份重新带回正文。 ");
    await loadLifeRecords();
  } catch (error) {
    setLifeRecordNotice(`${error.message || "删除记录失败"}；重试会复用同一请求键。`, "error");
  } finally {
    button.disabled = false;
  }
}

async function loadLifeRecords() {
  try {
    const result = await memoryRequest("/v1/life-records?limit=50");
    lifeRecordList.replaceChildren();
    for (const record of result.records) renderLifeRecord(record);
    updateLifeRecordCount();
    lifeRecordsEmpty.hidden = result.records.length > 0;
  } catch (error) {
    if (csrfToken !== null) setLifeRecordNotice(error.message || "无法读取日常记录。", "error");
  }
}

async function submitLifeRecord(event) {
  event.preventDefault();
  if (!pendingLifeRecord) {
    const body = {
      entry_date: lifeRecordDate.value,
      timezone: lifeRecordTimezone.value.trim(),
      title: lifeRecordTitle.value.trim(),
      content: lifeRecordContent.value.trim(),
      conversation_use_enabled: lifeRecordConversationUse.checked,
    };
    if (editingLifeRecord) body.revision = editingLifeRecord.revision;
    pendingLifeRecord = {
      key: idempotencyKey(),
      method: editingLifeRecord ? "PUT" : "POST",
      url: editingLifeRecord
        ? `/v1/life-records/${encodeURIComponent(editingLifeRecord.id)}`
        : "/v1/life-records",
      body,
    };
  }
  lifeRecordSubmit.disabled = true;
  try {
    const record = await memoryRequest(pendingLifeRecord.url, {
      method: pendingLifeRecord.method,
      headers: { "Idempotency-Key": pendingLifeRecord.key },
      body: JSON.stringify(pendingLifeRecord.body),
    });
    pendingLifeRecord = null;
    editingLifeRecord = null;
    lifeRecordForm.reset();
    setLifeRecordDefaults();
    lifeRecordSubmit.textContent = "保存记录";
    lifeRecordCancel.hidden = true;
    clearLifeReviewResults("日常记录已保存或更正；如需查看更新后的回顾，请重新生成。 ");
    setLifeRecordNotice(record.conversation_use_enabled
      ? "记录已保存；聊天参考授权已开启，相关内容将在关联功能接入后使用。"
      : "日常记录已保存；它仍只用于你明确勾选的生活回顾。 ");
    renderLifeRecord(record, true);
  } catch (error) {
    setLifeRecordNotice(`${error.message || "保存日常记录失败"}；保持内容不变重试会复用同一请求键。`, "error");
  } finally {
    lifeRecordSubmit.disabled = false;
  }
}

function lifeReviewSourceLabel(sourceType) {
  return ({
    world_event: "生活安排",
    intention: "待办 / 目标",
    tool_run: "已核实后台活动",
    life_record: "日常记录",
  })[sourceType] || sourceType;
}

async function focusLifeReviewSource(sourceType, sourceId) {
  let target = Array.from(document.querySelectorAll("[data-life-review-source-id]"))
    .find((item) => item.dataset.lifeReviewSourceType === sourceType
      && item.dataset.lifeReviewSourceId === sourceId);
  if (!target && sourceType === "life_record") {
    try {
      const record = await memoryRequest(`/v1/life-records/${encodeURIComponent(sourceId)}`);
      target = renderLifeRecord(record, true);
    } catch (error) {
      setLifeReviewNotice(error.message || `无法读取日常记录来源 ${sourceId}。`, "error");
      return;
    }
  }
  if (!target && sourceType === "intention") {
    try {
      const intention = await memoryRequest(`/v1/intentions/${encodeURIComponent(sourceId)}`);
      target = renderIntention(intention);
    } catch (error) {
      setLifeReviewNotice(error.message || `无法读取待办/目标来源 ${sourceId}。`, "error");
      return;
    }
  }
  if (!target) {
    setLifeReviewNotice(`来源记录 ${sourceId} 当前不在可见列表中；请刷新页面后核对记录编号。`, "error");
    return;
  }
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "center" });
  target.classList.add("life-review-source-focus");
  window.setTimeout(() => target.classList.remove("life-review-source-focus"), 2400);
}

function appendLifeReviewSource(container, sourceType, sourceId) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "life-review-source";
  button.textContent = `查看来源：${lifeReviewSourceLabel(sourceType)} · ${sourceId}`;
  button.addEventListener("click", () => void focusLifeReviewSource(sourceType, sourceId));
  container.append(button);
}

function renderLifeReview(review) {
  lifeReviewResults.hidden = false;
  lifeReviewMethod.textContent = `本地规则归纳 · ${review.start_date} 至 ${review.end_date} · ${review.timezone} · 生成于 ${review.generated_at} · 未调用模型`;
  lifeReviewOverview.replaceChildren();
  const overviewGroups = [
    { source: "world_events", category: "schedule", title: "日程当前状态", sourceType: "world_event" },
    { source: "intentions", category: "intention", title: "待办与目标当前状态", sourceType: "intention" },
    { source: "verified_activities", category: "verified_activity", title: "已核实后台活动", sourceType: "tool_run" },
    { source: "status_history", category: "status_change", title: "状态变化历史" },
    { source: "user_records", category: "user_record", title: "我的日常记录", sourceType: "life_record" },
  ];
  for (const group of overviewGroups) {
    if (!review.overview.sources.includes(group.source)) continue;
    const section = document.createElement("section");
    section.className = "life-review-overview-group";
    const heading = document.createElement("h5");
    heading.textContent = group.title;
    section.append(heading);
    if (group.category === "status_change") {
      const historyFacts = review.facts.filter((item) => item.category === "status_change");
      if (!historyFacts.length) {
        const empty = document.createElement("p");
        empty.className = "life-review-overview-empty";
        empty.textContent = "本次范围没有符合条件的状态记录。";
        section.append(empty);
      } else {
        const summary = document.createElement("p");
        const uniqueSources = new Map();
        for (const fact of historyFacts) {
          uniqueSources.set(`${fact.source_type}:${fact.source_id}`, fact);
        }
        summary.textContent = `本次范围记录 ${historyFacts.length} 次状态变化或观察，涉及 ${uniqueSources.size} 项日程/事项。`;
        section.append(summary);
        const timeline = review.overview.status_timeline || [];
        if (timeline.length) {
          const timelineHeading = document.createElement("p");
          timelineHeading.className = "life-review-method";
          timelineHeading.textContent = `按 ${review.timezone} 归档的每日状态记录`;
          section.append(timelineHeading);
          const days = document.createElement("ol");
          days.className = "life-review-timeline";
          for (const day of timeline) {
            const item = document.createElement("li");
            const counts = [];
            if (day.baseline_observations) counts.push(`初次观察 ${day.baseline_observations} 项（更早状态未知）`);
            if (day.created) counts.push(`新建 ${day.created} 项`);
            if (day.changed) counts.push(`状态变更 ${day.changed} 项`);
            const detail = document.createElement("p");
            detail.textContent = `${day.date}：${counts.join(" · ")}`;
            item.append(detail);
            for (const source of day.sources.slice(0, 8)) {
              appendLifeReviewSource(item, source.source_type, source.source_id);
            }
            if (day.sources.length > 8) {
              const more = document.createElement("p");
              more.className = "life-review-method";
              more.textContent = `另有 ${day.sources.length - 8} 项来源，见下方事实列表。`;
              item.append(more);
            }
            days.append(item);
          }
          section.append(days);
        }
        for (const fact of Array.from(uniqueSources.values()).slice(0, 8)) {
          appendLifeReviewSource(section, fact.source_type, fact.source_id);
        }
        if (uniqueSources.size > 8) {
          const more = document.createElement("p");
          more.className = "life-review-method";
          more.textContent = `另有 ${uniqueSources.size - 8} 项来源，见下方事实列表。`;
          section.append(more);
        }
      }
      lifeReviewOverview.append(section);
      continue;
    }
    const metrics = review.overview.metrics.filter((item) => item.category === group.category);
    if (!metrics.length) {
      const empty = document.createElement("p");
      empty.className = "life-review-overview-empty";
      empty.textContent = "本次范围没有符合条件的记录。";
      section.append(empty);
    }
    for (const metric of metrics) {
      const item = document.createElement("div");
      item.className = "life-review-overview-metric";
      const count = document.createElement("p");
      count.textContent = `${metric.label}：${metric.count} 项`;
      item.append(count);
      for (const sourceId of metric.source_ids.slice(0, 8)) {
        appendLifeReviewSource(item, group.sourceType, sourceId);
      }
      if (metric.source_ids.length > 8) {
        const more = document.createElement("p");
        more.className = "life-review-method";
        more.textContent = `另有 ${metric.source_ids.length - 8} 条来源，见下方事实列表。`;
        item.append(more);
      }
      section.append(item);
    }
    if (group.category === "user_record" && review.overview.daily_record_comparison) {
      const comparison = review.overview.daily_record_comparison;
      const comparisonHeading = document.createElement("h5");
      comparisonHeading.textContent = "日常记录覆盖对比";
      section.append(comparisonHeading);
      const current = comparison.current_period;
      const previous = comparison.previous_period;
      const periodNote = document.createElement("p");
      periodNote.className = "life-review-method";
      periodNote.textContent = `按记录日期比较 ${comparison.period_days} 天：${current.start_date} 至 ${current.end_date} / ${previous.start_date} 至 ${previous.end_date}。`;
      section.append(periodNote);
      for (const [key, label] of [
        ["record_count", "记录条数"],
        ["record_day_count", "有记录的日期数"],
      ]) {
        const item = document.createElement("div");
        item.className = "life-review-overview-metric";
        const count = document.createElement("p");
        const currentCount = current[key];
        const previousCount = previous[key];
        if (current.history_available && previous.history_available) {
          const delta = currentCount - previousCount;
          const deltaText = delta > 0 ? `+${delta}` : String(delta);
          count.textContent = `${label}：本期 ${currentCount} / 上期 ${previousCount} / 变化 ${deltaText}`;
        } else {
          const unknown = "未知（记录历史尚未覆盖此范围）";
          count.textContent = `${label}：本期 ${current.history_available ? currentCount : unknown} / 上期 ${previous.history_available ? previousCount : unknown} / 变化未知`;
        }
        item.append(count);
        section.append(item);
      }
      for (const [periodLabel, period] of [["本期来源", current], ["上期来源", previous]]) {
        if (!period.history_available || !period.source_ids.length) continue;
        const sources = document.createElement("div");
        sources.className = "life-review-period-sources";
        const label = document.createElement("span");
        label.textContent = `${periodLabel}：`;
        sources.append(label);
        for (const sourceId of period.source_ids.slice(0, 8)) {
          appendLifeReviewSource(sources, "life_record", sourceId);
        }
        if (period.source_ids.length > 8) {
          const more = document.createElement("span");
          more.className = "life-review-method";
          more.textContent = `另有 ${period.source_ids.length - 8} 条来源。`;
          sources.append(more);
        }
        section.append(sources);
      }
      const comparisonLimit = document.createElement("p");
      comparisonLimit.className = "life-review-method";
      comparisonLimit.textContent = "仅统计你录入的记录条数和日期覆盖，不评价生活质量或情绪。";
      section.append(comparisonLimit);
    }
    lifeReviewOverview.append(section);
  }
  const intentionProgress = review.overview.intention_progress;
  if (intentionProgress) {
    const section = document.createElement("section");
    section.className = "life-review-overview-group";
    const heading = document.createElement("h5");
    heading.textContent = "待办与目标进展";
    section.append(heading);
    const summaries = [
      {
        label: "本期新建",
        count: intentionProgress.created_count,
        sourceIds: intentionProgress.created_source_ids,
      },
      {
        label: "本期状态有变化",
        count: intentionProgress.status_changed_count,
        sourceIds: intentionProgress.status_changed_source_ids,
      },
      {
        label: "本期标记完成",
        count: intentionProgress.marked_complete_count,
        sourceIds: intentionProgress.marked_complete_source_ids,
      },
      {
        label: "范围涉及且当前未结束",
        count: intentionProgress.currently_open_count,
        sourceIds: intentionProgress.currently_open_source_ids,
      },
    ];
    for (const summary of summaries) {
      const item = document.createElement("div");
      item.className = "life-review-overview-metric";
      const count = document.createElement("p");
      count.textContent = summary.count === null
        ? `${summary.label}：未知（未选择状态历史）`
        : `${summary.label}：${summary.count} 项`;
      item.append(count);
      for (const sourceId of summary.sourceIds.slice(0, 8)) {
        appendLifeReviewSource(item, "intention", sourceId);
      }
      if (summary.sourceIds.length > 8) {
        const more = document.createElement("p");
        more.className = "life-review-method";
        more.textContent = `另有 ${summary.sourceIds.length - 8} 项来源，见下方事实列表。`;
        item.append(more);
      }
      section.append(item);
    }
    if (intentionProgress.period_comparison) {
      const comparison = intentionProgress.period_comparison;
      const comparisonHeading = document.createElement("h5");
      comparisonHeading.textContent = "与上一等长周期比较";
      section.append(comparisonHeading);
      const current = comparison.current_period;
      const previous = comparison.previous_period;
      const periodNote = document.createElement("p");
      periodNote.className = "life-review-method";
      periodNote.textContent = `按 ${comparison.period_days} 天对比：${current.start_date} 至 ${current.end_date} / ${previous.start_date} 至 ${previous.end_date}。`;
      section.append(periodNote);
      const comparisonMetrics = [
        { key: "created", label: "新建" },
        { key: "status_changed", label: "状态变化" },
        { key: "marked_complete", label: "确认完成" },
      ];
      for (const metric of comparisonMetrics) {
        const currentCount = current[`${metric.key}_count`];
        const previousCount = previous[`${metric.key}_count`];
        const item = document.createElement("div");
        item.className = "life-review-overview-metric";
        const count = document.createElement("p");
        if (current.history_available && previous.history_available) {
          const delta = currentCount - previousCount;
          const deltaText = delta > 0 ? `+${delta}` : String(delta);
          count.textContent = `${metric.label}：本期 ${currentCount} / 上期 ${previousCount} / 变化 ${deltaText}`;
        } else {
          count.textContent = `${metric.label}：本期 ${current.history_available ? currentCount : "未知（状态历史尚未覆盖此范围）"} / 上期 ${previous.history_available ? previousCount : "未知（状态历史尚未覆盖此范围）"} / 变化未知`;
        }
        item.append(count);
        for (const [periodLabel, period] of [["本期来源", current], ["上期来源", previous]]) {
          const sourceIds = period[`${metric.key}_source_ids`];
          if (!period.history_available || !sourceIds.length) continue;
          const sources = document.createElement("div");
          sources.className = "life-review-period-sources";
          const label = document.createElement("span");
          label.textContent = `${periodLabel}：`;
          sources.append(label);
          for (const sourceId of sourceIds.slice(0, 8)) {
            appendLifeReviewSource(sources, "intention", sourceId);
          }
          if (sourceIds.length > 8) {
            const more = document.createElement("span");
            more.className = "life-review-method";
            more.textContent = `另有 ${sourceIds.length - 8} 项来源。`;
            sources.append(more);
          }
          item.append(sources);
        }
        section.append(item);
      }
    }
    const note = document.createElement("p");
    note.className = "life-review-method";
    note.textContent = "完成数只表示你在系统里确认了事项完成，不代表系统独立核实了现实结果。";
    section.append(note);
    lifeReviewOverview.append(section);
  }
  lifeReviewFacts.replaceChildren();
  const sourceTypesById = new Map();
  for (const fact of review.facts) {
    sourceTypesById.set(fact.source_id, fact.source_type);
    const item = document.createElement("li");
    item.className = "life-review-fact";
    const summary = document.createElement("p");
    summary.textContent = fact.summary;
    item.append(summary);
    appendLifeReviewSource(item, fact.source_type, fact.source_id);
    if (fact.evidence_ids.length) {
      const evidence = document.createElement("p");
      evidence.className = "life-review-method";
      evidence.textContent = `证据编号：${fact.evidence_ids.join("、")}`;
      item.append(evidence);
    }
    lifeReviewFacts.append(item);
  }
  lifeReviewFactsEmpty.hidden = review.facts.length > 0;

  lifeReviewSuggestions.replaceChildren();
  for (const suggestion of review.suggestions) {
    const item = document.createElement("li");
    item.className = "life-review-suggestion";
    const text = document.createElement("p");
    text.textContent = suggestion.text;
    item.append(text);
    for (const sourceId of suggestion.source_ids.slice(0, 8)) {
      const sourceType = sourceTypesById.get(sourceId);
      if (sourceType) appendLifeReviewSource(item, sourceType, sourceId);
    }
    if (suggestion.source_ids.length > 8) {
      const more = document.createElement("p");
      more.className = "life-review-method";
      more.textContent = `另关联 ${suggestion.source_ids.length - 8} 条事实来源，请在上方事实列表中查看。`;
      item.append(more);
    }
    lifeReviewSuggestions.append(item);
  }
  lifeReviewSuggestionsEmpty.hidden = review.suggestions.length > 0;

  lifeReviewLimitations.replaceChildren();
  for (const limitation of review.limitations) {
    const item = document.createElement("li");
    item.textContent = limitation;
    lifeReviewLimitations.append(item);
  }
}

function setLifeReviewNotice(message, kind = "normal") {
  lifeReviewNotice.textContent = message;
  lifeReviewNotice.hidden = !message;
  lifeReviewNotice.classList.toggle("is-error", kind === "error");
}

async function submitLifeReview(event) {
  event.preventDefault();
  clearLifeReviewResults();
  const sources = Array.from(
    lifeReviewForm.querySelectorAll('input[name="source"]:checked'),
    (input) => input.value,
  );
  if (!sources.length) {
    setLifeReviewNotice("至少选择一种资料来源。", "error");
    return;
  }
  lifeReviewSubmit.disabled = true;
  try {
    const review = await memoryRequest("/v1/life-review", {
      method: "POST",
      body: JSON.stringify({
        start_date: lifeReviewStart.value,
        end_date: lifeReviewEnd.value,
        timezone: lifeReviewTimezone.value.trim(),
        sources,
      }),
    });
    renderLifeReview(review);
    setLifeReviewNotice("回顾已生成。报告不会保存副本；你可以更正来源后重新生成。");
  } catch (error) {
    setLifeReviewNotice(error.message || "无法生成生活回顾。", "error");
  } finally {
    lifeReviewSubmit.disabled = false;
  }
}

async function submitIntentionEdit(intention, form, button, controls) {
  if (!pendingIntentionUpdates.has(intention.id)) {
    const dueValue = controls.due_at.value;
    pendingIntentionUpdates.set(intention.id, {
      key: idempotencyKey(),
      body: {
        revision: intention.revision,
        title: controls.title.value.trim(),
        goal: controls.goal.value.trim(),
        due_at: dueValue
          ? dueValue === localDateTimeValue(intention.due_at)
            ? intention.due_at
            : new Date(dueValue).toISOString()
          : null,
        expires_at: intention.expires_at,
        priority: Number(controls.priority.value),
      },
    });
  }
  const request = pendingIntentionUpdates.get(intention.id);
  button.disabled = true;
  try {
    await memoryRequest(`/v1/intentions/${encodeURIComponent(intention.id)}`, {
      method: "PUT",
      headers: { "Idempotency-Key": request.key },
      body: JSON.stringify(request.body),
    });
    pendingIntentionUpdates.delete(intention.id);
    setStateNotice("待办或目标已更新；旧的待处理提醒已撤销。 ");
    await loadWorldState();
  } catch (error) {
    setStateNotice(`${error.message || "更新待办或目标失败"}；保持表单内容不变重试会复用同一请求键。`, "error");
  } finally {
    button.disabled = false;
  }
}

async function submitWorldEvent() {
  if (!pendingWorldEvent) {
    const form = new FormData(worldEventForm);
    const precision = String(form.get("time_precision"));
    const startValue = String(form.get(precision === "month" ? "start_month" : "start_date") || "").trim();
    const endValue = String(form.get(precision === "month" ? "end_month" : "end_date") || "").trim();
    pendingWorldEvent = {
      key: idempotencyKey(),
      body: {
        title: String(form.get("title") || "").trim(),
        start_at: precision === "unknown" ? null : startValue,
        end_at: precision === "unknown" ? null : endValue || null,
        time_precision: precision,
        timezone: String(form.get("timezone") || "").trim(),
        source_event_id: null,
      },
    };
  }
  const submitButton = worldEventForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  try {
    await memoryRequest("/v1/world/events", {
      method: "POST",
      headers: { "Idempotency-Key": pendingWorldEvent.key },
      body: JSON.stringify(pendingWorldEvent.body),
    });
    pendingWorldEvent = null;
    worldEventForm.reset();
    setStateNotice("安排已保存。日期精度和时区会按表单内容保留。 ");
    await loadWorldState();
  } catch (error) {
    setStateNotice(`${error.message || "保存安排失败"}；如结果未知，保持表单内容重试会复用同一请求键。`, "error");
  } finally {
    submitButton.disabled = false;
  }
}

async function changeMemory(memory, action, object = undefined) {
  try {
    const payload = { revision: memory.revision, action };
    if (object !== undefined) payload.object = object;
    await memoryRequest(`/v1/memories/${encodeURIComponent(memory.id)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    setMemoryNotice(action === "confirm" ? "这条记忆已确认，会用于之后的对话。" : "记忆已更新。");
    await loadMemories();
  } catch (error) {
    setMemoryNotice(error.message || "记忆更新失败。", "error");
  }
}

function showCorrectionForm(card, memory) {
  card.querySelector(".memory-inline-form")?.remove();
  const form = document.createElement("form");
  form.className = "memory-inline-form";
  const input = document.createElement("input");
  input.type = "text";
  input.maxLength = 1000;
  input.required = true;
  input.setAttribute("aria-label", "更正记忆内容");
  input.value = typeof memory.object?.value === "string" ? memory.object.value : "";
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.textContent = "保存更正";
  form.append(input, submit);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await changeMemory(memory, "correct", { value: input.value.trim() });
  });
  card.append(form);
  input.focus();
}

function showDeletionReview(card, memory) {
  card.querySelector(".memory-delete-review")?.remove();
  const review = document.createElement("div");
  review.className = "memory-delete-review";
  const label = document.createElement("label");
  const includeSources = document.createElement("input");
  includeSources.type = "checkbox";
  const labelText = document.createElement("span");
  labelText.textContent = "同时删除原对话、回复及关联生活安排（会从历史中移除）";
  label.append(includeSources, labelText);
  const summary = document.createElement("p");
  summary.className = "delete-summary";
  summary.textContent = "先预览删除范围，预览有效期为 10 分钟。";
  const actions = document.createElement("div");
  actions.className = "memory-delete-actions";
  const previewButton = document.createElement("button");
  previewButton.type = "button";
  previewButton.textContent = "预览范围";
  const confirmButton = document.createElement("button");
  confirmButton.type = "button";
  confirmButton.className = "confirm-delete";
  confirmButton.textContent = "确认删除";
  confirmButton.hidden = true;
  const cancelButton = document.createElement("button");
  cancelButton.type = "button";
  cancelButton.textContent = "取消";
  actions.append(previewButton, confirmButton, cancelButton);
  review.append(label, summary, actions);
  card.append(review);

  let previewToken = null;
  let confirmationKey = null;
  includeSources.addEventListener("change", () => {
    previewToken = null;
    confirmationKey = null;
    confirmButton.hidden = true;
    summary.textContent = "删除选项已变化，请重新预览范围。";
  });
  previewButton.addEventListener("click", async () => {
    previewButton.disabled = true;
    try {
      const result = await memoryRequest("/v1/deletions/preview", {
        method: "POST",
        body: JSON.stringify({
          object_type: "memory",
          object_id: memory.id,
          include_sources: includeSources.checked,
        }),
      });
      previewToken = result.preview_token;
      confirmationKey = idempotencyKey();
      const count = result.counts;
      summary.textContent = `范围：${count.memories} 条记忆${includeSources.checked ? `、${count.source_events} 个来源事件、${count.messages} 条对话消息、${count.world_events} 项生活安排及相关更正版本` : "；原始对话和相关生活安排保留，并阻止从来源事件重新提取记忆"}。校验摘要 ${result.scope_hash.slice(0, 12)}…`;
      confirmButton.hidden = false;
    } catch (error) {
      summary.textContent = error.message || "无法生成删除预览。";
      confirmButton.hidden = true;
    } finally {
      previewButton.disabled = false;
    }
  });
  confirmButton.addEventListener("click", async () => {
    if (!previewToken || !confirmationKey) return;
    confirmButton.disabled = true;
    try {
      await memoryRequest("/v1/deletions/confirm", {
        method: "POST",
        headers: { "Idempotency-Key": confirmationKey },
        body: JSON.stringify({ preview_token: previewToken }),
      });
      setMemoryNotice("记忆已删除，相关索引和派生引用已清理。");
      await loadMemories();
    } catch (error) {
      summary.textContent = error.message || "删除失败，请重新预览。";
      confirmButton.disabled = false;
    }
  });
  cancelButton.addEventListener("click", () => review.remove());
}

async function readError(response) {
  try {
    const body = await response.json();
    return body?.error?.message || `请求失败（${response.status}）`;
  } catch {
    return `请求失败（${response.status}）`;
  }
}

function scrollToLatest() {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({
    top: document.body.scrollHeight,
    behavior: reducedMotion ? "auto" : "smooth",
  });
}

function setActivity(message, kind = "normal") {
  activityText.textContent = message;
  activityLine.hidden = !message;
  activityLine.classList.toggle("is-busy", kind === "busy");
  activityLine.classList.toggle("is-error", kind === "error");
}

function idempotencyKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

function formatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "";
  return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(date);
}

function addMessage(item, prepend = false) {
  const message = document.createElement("li");
  message.className = `message ${item.role === "assistant" ? "assistant" : "user"}`;

  if (item.role === "assistant") {
    const marker = document.createElement("span");
    marker.className = "message-marker";
    marker.setAttribute("aria-hidden", "true");
    message.append(marker);
  }

  const body = document.createElement("div");
  body.className = "message-body";
  const content = document.createElement("p");
  content.className = "message-content";
  content.textContent = item.content;
  body.append(content);

  const meta = document.createElement("div");
  meta.className = "message-meta";
  const time = document.createElement("time");
  time.dateTime = item.created_at;
  time.textContent = formatTime(item.created_at);
  meta.append(time);

  if (item.role === "user") {
    const state = document.createElement("span");
    state.className = "event-state";
    if (item.event_status === "pending" || item.event_status === "processing") {
      state.textContent = "正在处理";
    } else if (item.event_status === "dead") {
      state.classList.add("failed");
      state.textContent = "回复未完成";
    } else if (item.event_status === "done") {
      state.textContent = "已回复";
    } else {
      state.textContent = "已保存";
    }
    meta.append(state);
  }
  body.append(meta);
  if (item.action_id) {
    const feedback = document.createElement("div");
    feedback.className = "message-feedback";
    if (item.feedback_kind) {
      const recorded = document.createElement("span");
      recorded.textContent = `已记录反馈：${({ helpful: "有帮助", irrelevant: "不相关", disturbing: "打扰", stop: "停止此类提醒" })[item.feedback_kind] || item.feedback_kind}`;
      feedback.append(recorded);
    } else {
      for (const [label, kind] of [["有帮助", "helpful"], ["不相关", "irrelevant"], ["有打扰", "disturbing"], ["停止此类提醒", "stop"]]) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.addEventListener("click", () => void submitFeedback(item.action_id, kind, button));
        feedback.append(button);
      }
    }
    body.append(feedback);
  }
  message.append(body);
  if (prepend) messageList.prepend(message);
  else messageList.append(message);
}

async function submitFeedback(actionId, kind, button) {
  if (pendingFeedback.has(actionId) && pendingFeedback.get(actionId).kind !== kind) {
    setActivity("这条提醒的反馈请求尚未确认，请重试你刚才选择的反馈。", "error");
    return;
  }
  if (!pendingFeedback.has(actionId)) {
    pendingFeedback.set(actionId, { key: idempotencyKey(), kind });
  }
  const request = pendingFeedback.get(actionId);
  button.disabled = true;
  try {
    await memoryRequest("/v1/feedback", {
      method: "POST",
      headers: { "Idempotency-Key": request.key },
      body: JSON.stringify({ action_id: actionId, kind: request.kind }),
    });
    pendingFeedback.delete(actionId);
    setActivity(request.kind === "stop" ? "已停止此类提醒。" : "反馈已记录。", "normal");
    await loadHistory();
  } catch (error) {
    setActivity(`${error.message || "反馈未能保存"}；重试会复用同一请求键。`, "error");
    button.disabled = false;
  }
}

async function loadHistory({ older = false } = {}) {
  const params = new URLSearchParams({ conversation_id: conversationId, limit: "30" });
  if (older && nextCursor) params.set("cursor", nextCursor);
  const response = await fetch(`/v1/chat/messages?${params}`, { credentials: "same-origin" });
  if (response.status === 401) {
    showLogin("登录已过期，请重新登录。");
    return;
  }
  if (!response.ok) throw new Error(await readError(response));

  const history = await response.json();
  nextCursor = history.next_cursor;
  loadOlderButton.hidden = !nextCursor;
  if (!older) messageList.replaceChildren();
  for (const item of history.messages) addMessage(item, older);
  emptyState.hidden = messageList.childElementCount > 0;

  if (!older) {
    scrollToLatest();
    const latestUserMessage = history.messages.slice().reverse().find(
      (item) => item.role === "user",
    );
    if (latestUserMessage?.event_status === "dead") {
      if (failedRetryEventId !== latestUserMessage.event_id) {
        failedRetryEventId = latestUserMessage.event_id;
        failedRetrySubmission = {
          key: idempotencyKey(),
          body: {
            conversation_id: conversationId,
            text: latestUserMessage.content,
          },
        };
      }
      retryButton.textContent = "重新发送这条消息";
      retryButton.hidden = false;
      setActivity(chatFailureMessage(latestUserMessage.error_code), "error");
    } else {
      failedRetryEventId = null;
      failedRetrySubmission = null;
      if (!pendingSubmission) retryButton.hidden = true;
    }
    const pending = history.messages.slice().reverse().find(
      (item) => item.role === "user" && ["pending", "processing"].includes(item.event_status),
    );
    if (pending?.event_id && activeWatchId !== pending.event_id) {
      void watchEvent(pending.event_id);
    }
  }
}

function chatFailureMessage(errorCode) {
  const messages = {
    provider_empty_response: "DeepSeek 返回了空回复，本次已停止且不会自动重试；你可以手动重新发送这条消息。",
    provider_incomplete_response: "DeepSeek 没有完整生成回复。可以重新发送这条消息；失败调用的费用仍受预算上限约束。",
    budget_exhausted: "模型预算已达到当前上限。检查服务器和个人日/月预算后再重试。",
    budget_policy_changed: "权限刚刚更新，消息没有完成。请重新发送这条消息。",
  };
  return messages[errorCode] || "上一条消息没有完成回复。你可以重新发送这条消息。";
}

async function watchEvent(eventId) {
  activeWatchId = eventId;
  setActivity("正在整理回复……", "busy");
  for (let attempt = 0; attempt < 120; attempt += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, 500));
    if (csrfToken === null) return;
    try {
      const response = await fetch(`/v1/chat/events/${encodeURIComponent(eventId)}`, {
        credentials: "same-origin",
      });
      if (response.status === 401) {
        showLogin("登录已过期，请重新登录。");
        return;
      }
      if (!response.ok) throw new Error(await readError(response));
      const event = await response.json();
      if (event.status === "done") {
        activeWatchId = null;
        setActivity("回复已准备好。", "normal");
        await loadHistory();
        window.setTimeout(() => setActivity(""), 2400);
        return;
      }
      if (event.status === "dead") {
        activeWatchId = null;
        setActivity(chatFailureMessage(event.error_code), "error");
        await loadHistory();
        return;
      }
    } catch (error) {
      setActivity(error.message || "暂时无法读取回复状态。", "error");
      return;
    }
  }
  activeWatchId = null;
  setActivity("仍在处理中。你可以稍后刷新页面查看结果。", "normal");
}

async function submitMessage(submission) {
  pendingSubmission = submission;
  failedRetrySubmission = null;
  failedRetryEventId = null;
  retryButton.hidden = true;
  retryButton.textContent = "用同一请求重试";
  sendButton.disabled = true;
  setActivity("正在保存消息……", "busy");
  try {
    const response = await fetch("/v1/chat/messages", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": submission.key,
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(submission.body),
    });
    if (response.status === 401) {
      showLogin("登录已过期，请重新登录。");
      return;
    }
    if (!response.ok) {
      const error = new Error(await readError(response));
      error.knownFailure = response.status >= 400 && response.status < 500;
      throw error;
    }

    const accepted = await response.json();
    pendingSubmission = null;
    retryButton.hidden = true;
    if (messageInput.value === submission.body.text) messageInput.value = "";
    messageInput.style.height = "auto";
    await loadHistory();
    if (accepted.status === "done") {
      setActivity("回复已准备好。", "normal");
      await loadHistory();
    } else {
      void watchEvent(accepted.event_id);
    }
  } catch (error) {
    if (error.knownFailure) {
      pendingSubmission = null;
      setActivity(error.message || "请求未被接受。", "error");
      retryButton.hidden = true;
    } else {
      setActivity(`${error.message || "连接暂时中断"}。请求结果可能未知，可用同一请求键重试。`, "error");
      retryButton.hidden = false;
    }
  } finally {
    sendButton.disabled = false;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginError.hidden = true;
  const submitButton = loginForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  try {
    const response = await fetch("/v1/auth/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: passwordInput.value }),
    });
    if (!response.ok) throw new Error(await readError(response));
    const session = await response.json();
    csrfToken = session.csrf_token;
    passwordInput.value = "";
    showChat();
    await loadHistory();
  } catch (error) {
    loginError.textContent = error.message || "无法登录，请检查本机服务。";
    loginError.hidden = false;
  } finally {
    submitButton.disabled = false;
  }
});

logoutButton.addEventListener("click", async () => {
  try {
    const response = await fetch("/v1/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrfToken || "" },
    });
    if (!response.ok && response.status !== 401) throw new Error(await readError(response));
    showLogin("你已退出登录。");
  } catch (error) {
    setActivity(error.message || "退出登录失败。", "error");
  }
});

messageForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = messageInput.value.trim();
  if (!text || !csrfToken) return;
  await submitMessage({
    key: idempotencyKey(),
    body: { conversation_id: conversationId, text },
  });
});

messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    messageForm.requestSubmit();
  }
});

messageInput.addEventListener("input", () => {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 180)}px`;
});

retryButton.addEventListener("click", () => {
  if (pendingSubmission) void submitMessage(pendingSubmission);
  else if (failedRetrySubmission) void submitMessage(failedRetrySubmission);
});

loadOlderButton.addEventListener("click", async () => {
  loadOlderButton.disabled = true;
  try {
    await loadHistory({ older: true });
  } catch (error) {
    setActivity(error.message || "无法加载更早的消息。", "error");
  } finally {
    loadOlderButton.disabled = false;
  }
});

chatTab.addEventListener("click", () => {
  setWorkspace("chat");
  void loadHistory();
});
memoryTab.addEventListener("click", () => setWorkspace("memory"));
stateTab.addEventListener("click", () => setWorkspace("state"));
cognitionTab.addEventListener("click", () => setWorkspace("cognition"));
growthTab.addEventListener("click", () => setWorkspace("growth"));
adminTab.addEventListener("click", () => setWorkspace("admin"));
document.querySelectorAll("[data-workspace]").forEach((button) => {
  button.addEventListener("click", () => setWorkspace(button.dataset.workspace));
});
refreshMemoriesButton.addEventListener("click", () => void loadMemories());
refreshStateButton.addEventListener("click", () => void loadWorldState());
refreshCognitionButton.addEventListener("click", () => void loadCognition());
refreshGrowthButton.addEventListener("click", () => void loadGrowth());
refreshAdminButton.addEventListener("click", () => void loadAdmin());
refreshDashboardTodayButton.addEventListener("click", () => void loadDashboardToday());
dashboardTodayManageButton.addEventListener("click", () => setWorkspace("state"));
dashboardQuickActionButtons.forEach((button) => {
  button.addEventListener("click", () => openDashboardQuickAction(button.dataset.dashboardAction));
});
refreshAutonomyProfileButton.addEventListener("click", () => {
  void loadAutonomyProfile().catch((error) => {
    setAutonomyProfileStatus(error.message || "权限读取失败。", "error");
  });
});
refreshServerPolicyButton.addEventListener("click", () => {
  void loadServerPolicy().catch((error) => {
    setServerPolicyStatus(error.message || "服务器总上限读取失败。", "error");
  });
});
checkResearchReadinessButton.addEventListener("click", () => void checkResearchReadiness());
serverPolicyForm.addEventListener("submit", (event) => void saveServerPolicy(event));
autonomyProfileForm.addEventListener("submit", (event) => void saveAutonomyProfile(event));
exportAdminButton.addEventListener("click", () => void exportAdminData());
sourceReadForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submitPublicRead();
});
researchForm.addEventListener("submit", (event) => void submitResearch(event));
researchSourceMode.addEventListener("change", () => updateResearchMode());
researchQuestionInput.addEventListener("input", () => { researchConfirm.checked = false; });
researchUrls.addEventListener("input", () => { researchConfirm.checked = false; });
learningTaskForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submitLearningTask();
});
skillCreateForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void createSkillCandidate();
});
recommendLearningButton.addEventListener("click", () => void recommendLearningTask());
sourceSearch.addEventListener("input", () => {
  window.clearTimeout(growthSearchTimer);
  growthSearchTimer = window.setTimeout(() => void loadGrowth(), 220);
});
memorySearch.addEventListener("input", () => {
  window.clearTimeout(memorySearchTimer);
  memorySearchTimer = window.setTimeout(() => void loadMemories(), 220);
});
memoryCreateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(memoryCreateForm);
  const value = String(form.get("value") || "").trim();
  if (!value) return;
  try {
    await memoryRequest("/v1/memories", {
      method: "POST",
      body: JSON.stringify({
        type: String(form.get("type")),
        subject: "user",
        predicate: String(form.get("predicate")).trim(),
        object: { value },
      }),
    });
    memoryCreateForm.reset();
    document.querySelector("#memory-predicate").value = "preference";
    setMemoryNotice("已保存为待确认候选；确认前不会用于对话。 ");
    await loadMemories();
  } catch (error) {
    setMemoryNotice(error.message || "记忆候选保存失败。", "error");
  }
});
worldEventForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submitWorldEvent();
});
worldEventForm.addEventListener("input", () => {
  pendingWorldEvent = null;
});
worldEventForm.addEventListener("change", () => {
  pendingWorldEvent = null;
});
intentionForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submitIntention();
});
intentionForm.addEventListener("input", () => {
  pendingIntention = null;
});
intentionForm.addEventListener("change", () => {
  pendingIntention = null;
});
lifeReviewForm.addEventListener("submit", (event) => void submitLifeReview(event));
lifeReviewForm.addEventListener("input", () => {
  clearLifeReviewResults();
});
lifeReviewForm.addEventListener("change", () => {
  clearLifeReviewResults();
});
lifeRecordForm.addEventListener("submit", (event) => void submitLifeRecord(event));
lifeRecordForm.addEventListener("input", () => {
  pendingLifeRecord = null;
});
lifeRecordForm.addEventListener("change", () => {
  pendingLifeRecord = null;
});
lifeRecordCancel.addEventListener("click", cancelLifeRecordEdit);
lifeReviewTodayButton.addEventListener("click", () => setLifeReviewRange(1));
lifeReviewWeekButton.addEventListener("click", () => setLifeReviewRange(7));
lifeReviewMonthButton.addEventListener("click", setLifeReviewCurrentMonth);
worldPrecisionInput.addEventListener("change", syncWorldDatePrecision);

async function boot() {
  setLifeReviewRange(1);
  setLifeRecordDefaults();
  worldTimezoneInput.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai";
  syncWorldDatePrecision();
  try {
    const response = await fetch("/v1/auth/session", { credentials: "same-origin" });
    if (response.status === 401) {
      showLogin();
      return;
    }
    if (!response.ok) throw new Error(await readError(response));
    const session = await response.json();
    csrfToken = session.csrf_token;
    showChat();
    await loadHistory();
  } catch (error) {
    showLogin(error instanceof TypeError
      ? "无法连接管理服务器。请检查网络或 VPN 后重试。"
      : error.message || "管理服务尚未就绪，请检查数据库迁移和管理员初始化状态。");
  }
}

void boot();

window.setInterval(() => {
  if (csrfToken !== null && !chatPanel.hidden) {
    void loadHistory().catch((error) => setActivity(error.message || "无法刷新消息。", "error"));
  }
}, 30_000);
