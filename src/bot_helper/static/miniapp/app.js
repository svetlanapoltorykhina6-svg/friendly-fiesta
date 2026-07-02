const tg = window.Telegram?.WebApp;
const initData = tg?.initData || "";
const query = new URLSearchParams(window.location.search);
const previewMode = query.has("preview");
const previewRole = query.get("preview") === "admin" ? "admin" : "client";

const state = {
  config: null,
  user: null,
  selectedDuration: null,
  selectedDate: null,
  selectedSlot: null,
  pendingCancelId: null,
};

const previewStorageKey = "miniapp-preview-requests";

const els = {
  authState: document.querySelector("#authState"),
  errorView: document.querySelector("#errorView"),
  errorText: document.querySelector("#errorText"),
  bookingView: document.querySelector("#bookingView"),
  confirmView: document.querySelector("#confirmView"),
  successView: document.querySelector("#successView"),
  requestsView: document.querySelector("#requestsView"),
  adminView: document.querySelector("#adminView"),
  durationList: document.querySelector("#durationList"),
  dateList: document.querySelector("#dateList"),
  slotList: document.querySelector("#slotList"),
  form: document.querySelector("#requestForm"),
  titleInput: document.querySelector("#titleInput"),
  emailInput: document.querySelector("#emailInput"),
  descriptionInput: document.querySelector("#descriptionInput"),
  continueButton: document.querySelector("#continueButton"),
  submitRequestButton: document.querySelector("#submitRequestButton"),
  editRequestButton: document.querySelector("#editRequestButton"),
  goRequestsButton: document.querySelector("#goRequestsButton"),
  closeButton: document.querySelector("#closeButton"),
  requestsList: document.querySelector("#requestsList"),
  adminRequestsList: document.querySelector("#adminRequestsList"),
  bookingTab: document.querySelector("#bookingTab"),
  requestsTab: document.querySelector("#requestsTab"),
  adminTab: document.querySelector("#adminTab"),
  modal: document.querySelector("#modal"),
  confirmCancelButton: document.querySelector("#confirmCancelButton"),
  dismissModalButton: document.querySelector("#dismissModalButton"),
};

const weekdays = ["Вс", "Пн", "Вт", "Ср", "Чт", "Пт", "Сб"];
const months = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
];

function authHeaders() {
  return { "X-Telegram-Init-Data": initData };
}

async function api(path, options = {}) {
  if (previewMode) {
    return previewApi(path, options);
  }
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    const text = await response.text();
    let message = text || `HTTP ${response.status}`;
    try {
      const payload = JSON.parse(text);
      message = payload.detail || message;
    } catch (_error) {
      // Keep the raw response text.
    }
    throw new Error(message);
  }
  return response.json();
}

async function previewApi(path, options = {}) {
  await new Promise((resolve) => setTimeout(resolve, 120));
  if (path === "/miniapp/api/auth/verify") {
    return {
      user: { telegram_id: 1, first_name: "Preview", username: "preview", role: previewRole },
      is_allowed: true,
    };
  }
  if (path === "/miniapp/api/config") {
    return {
      timezone: "Europe/Moscow",
      allowed_meeting_durations: [15, 30, 45, 60, 90],
      booking_horizon_days: 14,
      default_duration_minutes: 30,
    };
  }
  if (path.startsWith("/miniapp/api/slots")) {
    const params = new URL(path, window.location.origin).searchParams;
    const selectedDate = params.get("date");
    const duration = Number(params.get("duration_minutes") || 30);
    const slots = ["10:00", "11:30", "14:00", "16:30"].map((label) => {
      const [hours, minutes] = label.split(":").map(Number);
      const start = new Date(`${selectedDate}T${label}:00+03:00`);
      const end = new Date(start.getTime() + duration * 60 * 1000);
      return {
        start_at: start.toISOString(),
        end_at: end.toISOString(),
        local_date: selectedDate,
        local_start_time: label,
        local_end_time: `${String(end.getHours()).padStart(2, "0")}:${String(end.getMinutes()).padStart(2, "0")}`,
        label,
      };
    });
    return { date: selectedDate, duration_minutes: duration, slots };
  }
  if (path === "/miniapp/api/requests" && (options.method || "GET") === "GET") {
    const today = new Date();
    return {
      requests: [
        ...getPreviewRequests(),
        {
          id: "preview-pending",
          status: "pending",
          title: "Обсудить проект",
          email: "user@example.com",
          description: "Короткое описание",
          start_at: today.toISOString(),
          end_at: today.toISOString(),
          local_date_label: formatDate(today),
          local_time_label: "10:00-10:30",
          duration_minutes: 30,
          google_event_link: null,
          google_meet_link: null,
          created_at: today.toISOString(),
        },
        {
          id: "preview-approved",
          status: "approved",
          title: "Подтвержденная встреча",
          email: "user@example.com",
          description: null,
          start_at: today.toISOString(),
          end_at: today.toISOString(),
          local_date_label: formatDate(today),
          local_time_label: "14:00-15:00",
          duration_minutes: 60,
          google_event_link: null,
          google_meet_link: "https://meet.google.com/example",
          created_at: today.toISOString(),
        },
      ],
    };
  }
  if (path === "/miniapp/api/requests" && options.method === "POST") {
    const payload = JSON.parse(options.body || "{}");
    const request = buildPreviewRequest(payload);
    savePreviewRequests([request, ...getPreviewRequests()]);
    return { request };
  }
  if (path === "/miniapp/api/admin/requests") {
    const today = new Date();
    const pendingRequests = getPreviewRequests().filter(
      (request) => request.status === "pending",
    );
    return {
      requests: [
        ...pendingRequests,
        {
          id: "preview-admin-1",
          status: "pending",
          title: "Заявка клиента",
          email: "client@example.com",
          description: "Хочу обсудить встречу",
          start_at: today.toISOString(),
          end_at: today.toISOString(),
          local_date_label: formatDate(today),
          local_time_label: "11:30-12:00",
          duration_minutes: 30,
          google_event_link: null,
          google_meet_link: null,
          created_at: today.toISOString(),
        },
      ],
    };
  }
  if (path.includes("/approve") || path.includes("/reject")) {
    const requestId = path.split("/").at(-2);
    const status = path.includes("/approve") ? "approved" : "rejected";
    const requests = getPreviewRequests().map((request) => {
      if (request.id !== requestId) return request;
      return {
        ...request,
        status,
        google_meet_link:
          status === "approved" ? "https://meet.google.com/preview" : null,
      };
    });
    savePreviewRequests(requests);
    return {
      request: requests.find((request) => request.id === requestId) || {
        id: requestId,
        status,
      },
    };
  }
  if (path.includes("/cancel")) {
    const requestId = path.split("/").at(-2);
    const requests = getPreviewRequests().map((request) =>
      request.id === requestId
        ? { ...request, status: "cancelled_by_user" }
        : request,
    );
    savePreviewRequests(requests);
    return {
      request: requests.find((request) => request.id === requestId) || {
        id: requestId,
        status: "cancelled_by_user",
      },
    };
  }
  return {};
}

function getPreviewRequests() {
  try {
    return JSON.parse(localStorage.getItem(previewStorageKey) || "[]");
  } catch (_error) {
    return [];
  }
}

function savePreviewRequests(requests) {
  localStorage.setItem(previewStorageKey, JSON.stringify(requests));
}

function buildPreviewRequest(payload) {
  const selectedDate = new Date(state.selectedDate);
  return {
    id: `preview-created-${Date.now()}`,
    status: "pending",
    title: payload.title || "Новая заявка",
    email: payload.email || "user@example.com",
    description: payload.description,
    start_at: payload.start_at,
    end_at: state.selectedSlot?.end_at || payload.start_at,
    local_date_label: formatDate(selectedDate),
    local_time_label: state.selectedSlot
      ? `${state.selectedSlot.local_start_time}-${state.selectedSlot.local_end_time}`
      : "10:00-10:30",
    duration_minutes: payload.duration_minutes || state.selectedDuration,
    google_event_link: null,
    google_meet_link: null,
    created_at: new Date().toISOString(),
  };
}

function showOnly(view) {
  for (const item of [
    els.bookingView,
    els.confirmView,
    els.successView,
    els.requestsView,
    els.adminView,
  ]) {
    item.classList.add("hidden");
  }
  view.classList.remove("hidden");
}

function setTab(name) {
  els.bookingTab.classList.toggle("active", name === "booking");
  els.requestsTab.classList.toggle("active", name === "requests");
  els.adminTab.classList.toggle("active", name === "admin");
}

function setError(message) {
  document.body.classList.add("access-denied");
  els.authState.textContent = "Ошибка";
  els.errorText.textContent = message;
  els.errorView.classList.remove("hidden");
  for (const item of [
    els.bookingView,
    els.confirmView,
    els.successView,
    els.requestsView,
    els.adminView,
  ]) {
    item.classList.add("hidden");
  }
}

function formatDate(value) {
  return `${weekdays[value.getDay()]}, ${value.getDate()} ${months[value.getMonth()]}`;
}

function isoDate(value) {
  return value.toISOString().slice(0, 10);
}

function renderDurations() {
  els.durationList.innerHTML = "";
  for (const duration of state.config.allowed_meeting_durations) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "choice-button";
    button.textContent = `${duration} мин`;
    button.classList.toggle("active", duration === state.selectedDuration);
    button.addEventListener("click", async () => {
      state.selectedDuration = duration;
      state.selectedSlot = null;
      renderDurations();
      await loadFirstAvailableSlots();
      updateContinueState();
    });
    els.durationList.append(button);
  }
}

function renderDates() {
  els.dateList.innerHTML = "";
  const now = new Date();
  const horizon = state.config.booking_horizon_days;
  for (let offset = 0; offset <= horizon; offset += 1) {
    const date = new Date(now);
    date.setDate(now.getDate() + offset);
    const value = isoDate(date);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "choice-button";
    button.textContent = formatDate(date);
    button.classList.toggle("active", value === state.selectedDate);
    button.addEventListener("click", async () => {
      state.selectedDate = value;
      state.selectedSlot = null;
      renderDates();
      await loadSlots();
      updateContinueState();
    });
    els.dateList.append(button);
  }
}

async function loadSlots() {
  if (!state.selectedDate || !state.selectedDuration) return;
  els.slotList.innerHTML = "";
  const payload = await fetchSlots(state.selectedDate);
  renderSlots(payload.slots);
  return payload.slots;
}

async function loadFirstAvailableSlots() {
  if (!state.selectedDuration) return;
  els.slotList.innerHTML = "";
  const now = new Date();
  const horizon = state.config.booking_horizon_days;
  for (let offset = 0; offset <= horizon; offset += 1) {
    const date = new Date(now);
    date.setDate(now.getDate() + offset);
    const value = isoDate(date);
    const payload = await fetchSlots(value);
    if (payload.slots.length) {
      state.selectedDate = value;
      state.selectedSlot = null;
      renderDates();
      renderSlots(payload.slots);
      return;
    }
  }
  state.selectedSlot = null;
  renderSlots([]);
  updateContinueState();
}

async function fetchSlots(date) {
  return api(
    `/miniapp/api/slots?date=${date}&duration_minutes=${state.selectedDuration}`,
  );
}

function renderSlots(slots) {
  if (!slots.length) {
    const empty = document.createElement("p");
    empty.textContent = "Свободных слотов нет. Выберите другую дату.";
    els.slotList.append(empty);
    return;
  }
  for (const slot of slots) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "choice-button";
    button.textContent = slot.label;
    button.classList.toggle("active", state.selectedSlot?.start_at === slot.start_at);
    button.addEventListener("click", () => {
      state.selectedSlot = slot;
      loadSlots();
      updateContinueState();
    });
    els.slotList.append(button);
  }
}

function updateContinueState() {
  els.continueButton.disabled = !state.selectedSlot;
}

function showConfirmation() {
  const title = els.titleInput.value.trim();
  const email = els.emailInput.value.trim();
  const description = els.descriptionInput.value.trim();
  document.querySelector("#confirmDate").textContent =
    document.querySelector(".date-row .choice-button.active")?.textContent || "";
  document.querySelector("#confirmTime").textContent =
    `${state.selectedSlot.local_start_time}-${state.selectedSlot.local_end_time}`;
  document.querySelector("#confirmDuration").textContent = `${state.selectedDuration} минут`;
  document.querySelector("#confirmTitle").textContent = title;
  document.querySelector("#confirmEmail").textContent = email;
  document.querySelector("#confirmDescription").textContent = description || "не указано";
  showOnly(els.confirmView);
}

async function submitRequest() {
  els.submitRequestButton.disabled = true;
  try {
    await api("/miniapp/api/requests", {
      method: "POST",
      body: JSON.stringify({
        start_at: state.selectedSlot.start_at,
        duration_minutes: state.selectedDuration,
        title: els.titleInput.value.trim(),
        email: els.emailInput.value.trim(),
        description: els.descriptionInput.value.trim() || null,
      }),
    });
    resetForm();
    showOnly(els.successView);
    await loadRequests();
  } catch (_error) {
    alert("Этот слот уже занят. Выберите другое время.");
    showOnly(els.bookingView);
    await loadSlots();
  } finally {
    els.submitRequestButton.disabled = false;
  }
}

function resetForm() {
  state.selectedSlot = null;
  els.form.reset();
  updateContinueState();
}

async function loadRequests() {
  const payload = await api("/miniapp/api/requests");
  els.requestsList.innerHTML = "";
  if (!payload.requests.length) {
    const empty = document.createElement("p");
    empty.textContent = "Заявок пока нет.";
    els.requestsList.append(empty);
    return;
  }
  for (const request of payload.requests) {
    els.requestsList.append(renderRequestCard(request));
  }
}

function statusLabel(status) {
  return {
    pending: "На согласовании",
    approved: "Подтверждена",
    rejected: "Заявка отклонена",
    cancelled_by_user: "Отменена",
    conflict: "Конфликт",
    failed: "Ошибка",
  }[status] || status;
}

function renderRequestCard(request, options = {}) {
  const allowCancel = options.allowCancel ?? true;
  const card = document.createElement("article");
  card.className = "request-card";
  card.innerHTML = `
    <header>
      <div class="request-title"></div>
      <span class="status-badge status-${request.status}"></span>
    </header>
    <div class="request-meta">
      <span>${request.local_date_label}, ${request.local_time_label}</span>
      <span>${request.duration_minutes} минут</span>
      <span>${request.email}</span>
    </div>
  `;
  card.querySelector(".request-title").textContent = request.title;
  card.querySelector(".status-badge").textContent = statusLabel(request.status);
  if (request.google_meet_link) {
    const link = document.createElement("a");
    link.className = "meet-link";
    link.href = request.google_meet_link;
    link.target = "_blank";
    link.rel = "noreferrer";
    link.textContent = "Google Meet";
    card.append(link);
  }
  if (allowCancel && request.status === "pending") {
    const cancel = document.createElement("button");
    cancel.className = "ghost-button";
    cancel.type = "button";
    cancel.textContent = "Отменить";
    cancel.addEventListener("click", () => openCancelModal(request.id));
    card.append(cancel);
  }
  return card;
}

function renderAdminRequestCard(request) {
  const card = renderRequestCard(request, { allowCancel: false });
  const actions = document.createElement("div");
  actions.className = "admin-actions";

  const approve = document.createElement("button");
  approve.className = "primary-button";
  approve.type = "button";
  approve.textContent = "Согласовать";
  approve.addEventListener("click", () => processAdminRequest(request.id, "approve"));

  const reject = document.createElement("button");
  reject.className = "danger-button";
  reject.type = "button";
  reject.textContent = "Отклонить";
  reject.addEventListener("click", () => processAdminRequest(request.id, "reject"));

  actions.append(approve, reject);
  card.append(actions);
  return card;
}

async function loadAdminRequests() {
  if (state.user?.role !== "admin" && !previewMode) return;
  const payload = await api("/miniapp/api/admin/requests");
  els.adminRequestsList.innerHTML = "";
  if (!payload.requests.length) {
    const empty = document.createElement("p");
    empty.textContent = "Заявок на согласование нет.";
    els.adminRequestsList.append(empty);
    return;
  }
  for (const request of payload.requests) {
    els.adminRequestsList.append(renderAdminRequestCard(request));
  }
}

async function processAdminRequest(requestId, action) {
  const label = action === "approve" ? "согласовать" : "отклонить";
  if (!confirm(`Вы уверены, что хотите ${label} заявку?`)) return;
  try {
    await api(`/miniapp/api/admin/requests/${requestId}/${action}`, { method: "POST" });
    await loadAdminRequests();
    await loadRequests();
  } catch (error) {
    alert(error.message || "Не удалось обработать заявку.");
  }
}

function enableAdminTab() {
  if (state.user?.role !== "admin" && !previewMode) return;
  els.adminTab.classList.remove("hidden");
  document.documentElement.style.setProperty("--tab-count", "3");
}

function openCancelModal(requestId) {
  state.pendingCancelId = requestId;
  els.modal.classList.remove("hidden");
}

async function confirmCancel() {
  if (!state.pendingCancelId) return;
  await api(`/miniapp/api/requests/${state.pendingCancelId}/cancel`, { method: "POST" });
  state.pendingCancelId = null;
  els.modal.classList.add("hidden");
  await loadRequests();
}

async function init() {
  tg?.ready();
  tg?.expand();
  if (!initData && !previewMode) {
    setError("Откройте Mini App из Telegram-бота.");
    return;
  }
  const auth = await api("/miniapp/api/auth/verify", {
    method: "POST",
    body: JSON.stringify({ init_data: initData }),
  });
  document.body.classList.remove("access-denied");
  els.errorView.classList.add("hidden");
  state.user = auth.user;
  state.config = await api("/miniapp/api/config");
  state.selectedDuration = state.config.default_duration_minutes;
  state.selectedDate = isoDate(new Date());
  els.authState.textContent = previewMode ? "Предпросмотр" : "Готово";
  renderDurations();
  renderDates();
  enableAdminTab();
  await loadFirstAvailableSlots();
  await loadRequests();
  await loadAdminRequests();
}

els.form.addEventListener("submit", (event) => {
  event.preventDefault();
  showConfirmation();
});
els.submitRequestButton.addEventListener("click", submitRequest);
els.editRequestButton.addEventListener("click", () => showOnly(els.bookingView));
els.goRequestsButton.addEventListener("click", () => {
  setTab("requests");
  showOnly(els.requestsView);
});
els.closeButton.addEventListener("click", () => tg?.close());
els.bookingTab.addEventListener("click", () => {
  setTab("booking");
  showOnly(els.bookingView);
});
els.requestsTab.addEventListener("click", async () => {
  setTab("requests");
  showOnly(els.requestsView);
  await loadRequests();
});
els.adminTab.addEventListener("click", async () => {
  setTab("admin");
  showOnly(els.adminView);
  await loadAdminRequests();
});
els.dismissModalButton.addEventListener("click", () => {
  state.pendingCancelId = null;
  els.modal.classList.add("hidden");
});
els.confirmCancelButton.addEventListener("click", confirmCancel);

init().catch(() => setError("Не удалось открыть Mini App."));
