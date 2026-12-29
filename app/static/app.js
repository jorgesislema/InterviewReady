/* InterviewReady page logic (P15): i18n, selectable cards, animated chat. */
"use strict";

const $ = (id) => document.getElementById(id);
const errorBox = $("errorBox");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let meta = null;
let voiceDevice = null;
let browserTimer = null;
let selectedCategory = "system_design";
let selectedLevel = "intermediate";
let selectedMode = "candidate";

const CATEGORY_ICONS = {
  programming: '<path d="M8 6l-6 6 6 6M16 6l6 6-6 6"/>',
  statistics: '<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
  data_analysis: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M10 10v10"/>',
  ai_ml: '<circle cx="12" cy="12" r="3"/><circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="5" cy="18" r="2"/><circle cx="19" cy="18" r="2"/><path d="M7 7l3 3M17 7l-3 3M7 17l3-3M17 17l-3-3"/>',
  ai_security: '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
  devops_sre: '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 3v5h-5"/>',
  cloud: '<path d="M7 18h10a4 4 0 0 0 .8-7.9A6 6 0 0 0 6.2 12 4.5 4.5 0 0 0 7 18z"/>',
  product_management: '<path d="M5 21V4m0 1h13l-2.5 3.5L18 12H5"/>',
  system_design: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  cybersecurity: '<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
  frontend: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M9 20h6M12 16v4"/>',
  behavioral: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 5-5 8-5s6.5 1 8 5"/>',
};
const FALLBACK_ICON = '<circle cx="12" cy="12" r="8"/>';

function iconSvg(inner) {
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + inner + "</svg>";
}
function showError(message) {
  errorBox.textContent = message || "Something went wrong. Please try again.";
  errorBox.hidden = false;
}
function clearError() { errorBox.hidden = true; }
function wait(ms) { return reducedMotion ? Promise.resolve() : new Promise((r) => setTimeout(r, ms)); }

async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok) {
    const err = new Error(data.detail || "Request failed");
    err.detail = data.detail || "";
    throw err;
  }
  return data;
}

async function applyI18n() {
  try {
    const res = await fetch("/static/i18n/en.json");
    if (!res.ok) return;
    const dict = await res.json();
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const parts = el.dataset.i18n.split(".");
      let value = dict;
      for (const p of parts) value = value && value[p];
      if (typeof value === "string" && value) el.textContent = value;
    });
  } catch (e) { /* hardcoded English fallback stays */ }
}

function selectInGroup(selector, attr, value) {
  document.querySelectorAll(selector).forEach((btn) => {
    const on = btn.dataset[attr] === value;
    btn.classList.toggle("is-selected", on);
    btn.setAttribute("aria-checked", on ? "true" : "false");
  });
}

function wireChoiceCards() {
  document.querySelectorAll("[data-mode]").forEach((btn) => {
    if (!btn.classList.contains("choice-card")) return;
    btn.addEventListener("click", () => {
      selectedMode = btn.dataset.mode;
      selectInGroup("[data-mode].choice-card", "mode", selectedMode);
    });
  });
  document.querySelectorAll(".level-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedLevel = btn.dataset.level;
      selectInGroup(".level-btn", "level", selectedLevel);
    });
  });
  document.querySelectorAll("[data-goto-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedMode = btn.dataset.gotoMode;
      selectInGroup("[data-mode].choice-card", "mode", selectedMode);
      document.getElementById("practice").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth" });
    });
  });
  $("profileSelect").addEventListener("change", () => {
    if ($("profileSelect").value === "bad_interviewer" && selectedMode === "candidate") {
      selectedMode = "interviewer";
      selectInGroup("[data-mode].choice-card", "mode", selectedMode);
    }
  });
}

function buildCategoryCards(categories) {
  const wrap = $("categoryCards");
  wrap.innerHTML = "";
  (categories || []).forEach((c) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cat-card" + (c.id === selectedCategory ? " is-selected" : "");
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", c.id === selectedCategory ? "true" : "false");
    btn.dataset.category = c.id;
    btn.innerHTML = iconSvg(CATEGORY_ICONS[c.id] || FALLBACK_ICON) + "<span></span>";
    btn.querySelector("span").textContent = c.name || c.id;
    btn.addEventListener("click", () => {
      selectedCategory = c.id;
      wrap.querySelectorAll(".cat-card").forEach((b) => {
        const on = b.dataset.category === selectedCategory;
        b.classList.toggle("is-selected", on);
        b.setAttribute("aria-checked", on ? "true" : "false");
      });
    });
    wrap.appendChild(btn);
  });
}

async function loadMeta() {
  try {
    const res = await fetch("/api/meta");
    meta = await res.json();
  } catch (e) {
    showError("We could not load the practice options. Please try again.");
    return;
  }
  buildCategoryCards(meta.categories);
  if (meta.phone_number) {
    const tel = "tel:" + meta.phone_number.replace(/\s+/g, "");
    const link = $("phoneLink");
    link.textContent = meta.phone_number;
    link.href = tel;
    $("heroCallBtn").href = tel;
  }
  if (!meta.outbound_enabled) {
    $("callForm").querySelectorAll("input, button").forEach((el) => { el.disabled = true; });
  } else {
    $("callMeNote").textContent = "We will call you once, shortly. The call lasts up to 6 minutes.";
  }
  if (meta.browser_call_enabled) {
    $("browserCallBtn").disabled = false;
    $("browserStatus").textContent = "Ready. Press Call and allow microphone access when asked.";
  }
}

function appendTurn(turn) {
  const div = document.createElement("div");
  div.className = turn.speaker === "agent" ? "turn turn-agent" : "turn turn-user";
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = turn.speaker === "agent" ? "Interviewer" : "You";
  div.appendChild(who);
  div.appendChild(document.createTextNode(turn.text || ""));
  $("chatLog").appendChild(div);
  $("chatLog").scrollTop = $("chatLog").scrollHeight;
}

function renderFeedback(data) {
  $("feedbackText").textContent = data.feedback || "";
  const scores = $("feedbackScores");
  scores.innerHTML = "";
  const reportScores = (data.report && data.report.scores) || {};
  Object.keys(reportScores).forEach((key) => {
    const value = Number(reportScores[key]) || 0;
    const li = document.createElement("li");
    li.className = "score-row";
    const label = document.createElement("span");
    label.textContent = key.replace(/_/g, " ");
    const val = document.createElement("strong");
    val.textContent = Math.round(value) + " / 100";
    const track = document.createElement("div");
    track.className = "score-track";
    const fill = document.createElement("div");
    fill.className = "score-fill";
    fill.style.width = "0%";
    track.appendChild(fill);
    li.appendChild(label); li.appendChild(val); li.appendChild(track);
    scores.appendChild(li);
    requestAnimationFrame(() => { fill.style.width = Math.max(0, Math.min(100, value)) + "%"; });
  });
  $("feedbackBox").hidden = false;
}

$("chatForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  clearError();
  const btn = $("chatStart");
  btn.disabled = true;
  const original = btn.textContent;
  btn.textContent = "Starting preview…";
  $("chatLog").innerHTML = "";
  $("feedbackBox").hidden = true;
  try {
    const data = await apiPost("/api/chat", {
      mode: selectedMode,
      profile: $("profileSelect").value,
      category: selectedCategory,
      level: selectedLevel,
    });
    for (const turn of data.turns || []) {
      if (turn.speaker === "agent") {
        $("typingRow").hidden = false;
        await wait(450);
        $("typingRow").hidden = true;
      }
      appendTurn(turn);
      await wait(180);
    }
    renderFeedback(data);
    $("feedbackBox").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "nearest" });
  } catch (e) {
    $("typingRow").hidden = true;
    showError(e.detail || "Something went wrong. Please try again.");
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
});

$("callForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  clearError();
  $("callMeStatus").textContent = "";
  try {
    const data = await apiPost("/api/call-me", { phone: $("phoneInput").value });
    $("callMeStatus").textContent = data.detail || "We will call you once shortly.";
  } catch (e) {
    showError(e.detail || "Something went wrong. Please try again.");
  }
});

function loadVoiceSdk() {
  return new Promise((resolve, reject) => {
    if (window.Twilio && window.Twilio.Device) { resolve(); return; }
    const script = document.createElement("script");
    script.src = "https://sdk.twilio.com/js/client/releases/2.x/twilio.min.js";
    script.onload = resolve;
    script.onerror = () => reject(new Error("SDK failed to load"));
    document.head.appendChild(script);
  });
}
function setBrowserStatus(text) { $("browserStatus").textContent = text; }

$("browserCallBtn").addEventListener("click", async () => {
  clearError();
  try {
    setBrowserStatus("Connecting…");
    try {
      await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      setBrowserStatus("Microphone permission was denied. Please allow microphone access in your browser settings, then try again.");
      return;
    }
    await loadVoiceSdk();
    const tokenData = await apiPost("/api/browser-token", { identity: "browser_user" });
    voiceDevice = new window.Twilio.Device(tokenData.token, { debug: false });
    voiceDevice.on("error", () => {
      setBrowserStatus("The browser call ended because of a problem. Please try the phone number above.");
    });
    await voiceDevice.register();
    const call = await voiceDevice.connect();
    $("browserCallBtn").disabled = true;
    $("browserHangupBtn").disabled = false;
    setBrowserStatus("In call. Speak naturally — the practice agent is listening.");
    call.on("disconnect", () => {
      $("browserHangupBtn").disabled = true;
      $("browserCallBtn").disabled = false;
      setBrowserStatus("Call ended. Thanks for practicing!");
      if (browserTimer) { clearTimeout(browserTimer); browserTimer = null; }
    });
    browserTimer = setTimeout(() => { if (voiceDevice) voiceDevice.disconnect(); }, 6 * 60 * 1000);
  } catch (e) {
    setBrowserStatus(e.detail || "Browser call could not start. Please try the phone number above.");
  }
});

$("browserHangupBtn").addEventListener("click", () => {
  if (voiceDevice) voiceDevice.disconnect();
});

wireChoiceCards();
applyI18n();
loadMeta();
