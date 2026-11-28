const loginView = document.querySelector("#login-view");
const chatView = document.querySelector("#chat-view");
const logoutButton = document.querySelector("#logout-button");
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

const conversationId = "primary";
let csrfToken = null;
let nextCursor = null;
let pendingSubmission = null;
let activeWatchId = null;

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
  messageInput.focus({ preventScroll: true });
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
  message.append(body);
  if (prepend) messageList.prepend(message);
  else messageList.append(message);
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
      setActivity("上一条消息没有完成回复。你可以稍后重新提问。", "error");
    }
    const pending = history.messages.slice().reverse().find(
      (item) => item.role === "user" && ["pending", "processing"].includes(item.event_status),
    );
    if (pending?.event_id && activeWatchId !== pending.event_id) {
      void watchEvent(pending.event_id);
    }
  }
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
        setActivity(`这条消息暂时没有得到回复（${event.error_code || "处理失败"}）。`, "error");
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
  retryButton.hidden = true;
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

async function boot() {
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
    showLogin(error.message || "本机服务尚未就绪，请先完成数据库迁移和管理员初始化。");
  }
}

void boot();
