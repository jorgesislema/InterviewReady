/* InterviewReady page logic: vanilla JS, no framework, no build step. */
"use strict";

const $ = (id) => document.getElementById(id);
const errorBox = $("errorBox");
let meta = null;
let voiceDevice = null;
let voiceCall = null;
let browserTimer = null;

function showError(message) {
  errorBox.textContent = message || "Something went wrong. Please try again.";
  errorBox.hidden = false;
}
function clearError() { errorBox.hidden = true; }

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

async function loadMeta() {
  try {
    const res = await fetch("/api/meta");
    meta = await res.json();
  } catch (e) {
    showError("We could not load the practice options. Please try again.");
    return;
  }
  const cat = $("categorySelect");
  cat.innerHTML = "";
  (meta.categories || []).forEach((c) => {
    const opt = document.createElement("option");
    opt.value = c.id;
    opt.textContent = c.name || c.id;
    if (c.id === "system_design") opt.selected = true;
    cat.appendChild(opt);
  });
  if (meta.phone_number) {
    const link = $("phoneLink");
    link.textContent = meta.phone_number;
    link.href = "tel:" + meta.phone_number.replace(/\s+/g, "");
  }
  // Call-me form: only usable when the server says outbound is on.
  const callForm = $("callForm");
  if (!meta.outbound_enabled) {
    callForm.querySelectorAll("input, button").forEach((el) => { el.disabled = true; });
  } else {
    $("callMeNote").textContent = "We will call you once, shortly. The call lasts up to 6 minutes.";
  }
  // Browser calling (P14B).
  if (meta.browser_call_enabled) {
    $("browserCallBtn").disabled = false;
    $("browserStatus").textContent = "Ready. Press Call and allow microphone access when asked.";
  }
  const profileSelect = $("profileSelect");
  profileSelect.addEventListener("change", () => {
    const bad = profileSelect.value === "bad_interviewer";
    const mode = $("modeSelect");
    if (bad && mode.value === "candidate" && mode.options.length > 1) {
      // bad_interviewer is only valid in interviewer mode
      mode.value = "interviewer";
    }
  });
}

function renderTurns(turns) {
  const log = $("chatLog");
  log.innerHTML = "";
  turns.forEach((t) => {
    const div = document.createElement("div");
    div.className = t.speaker === "agent" ? "turn turn-agent" : "turn turn-user";
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = t.speaker === "agent" ? "Interviewer" : "You";
    div.appendChild(who);
    div.appendChild(document.createTextNode(t.text || ""));
    log.appendChild(div);
  });
}

$("chatForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  clearError();
  const btn = $("chatStart");
  btn.disabled = true;
  const original = btn.textContent;
  btn.textContent = "Starting preview…";
  try {
    const data = await apiPost("/api/chat", {
      mode: $("modeSelect").value,
      profile: $("profileSelect").value,
      category: $("categorySelect").value,
      level: $("levelSelect").value,
    });
    renderTurns(data.turns || []);
    $("feedbackText").textContent = data.feedback || "";
    const scores = $("feedbackScores");
    scores.innerHTML = "";
    const reportScores = (data.report && data.report.scores) || {};
    Object.keys(reportScores).forEach((key) => {
      const li = document.createElement("li");
      li.textContent = key.replace(/_/g, " ") + ": " + reportScores[key];
      scores.appendChild(li);
    });
    $("feedbackBox").hidden = false;
    $("feedbackBox").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (e) {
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
    voiceCall = await voiceDevice.connect();
    $("browserCallBtn").disabled = true;
    $("browserHangupBtn").disabled = false;
    setBrowserStatus("In call. Speak naturally — the practice agent is listening.");
    voiceCall.on("disconnect", () => {
      $("browserHangupBtn").disabled = true;
      $("browserCallBtn").disabled = false;
      setBrowserStatus("Call ended. Thanks for practicing!");
      if (browserTimer) { clearTimeout(browserTimer); browserTimer = null; }
    });
    // Server-side cap is 6 minutes; disconnect client-side too.
    browserTimer = setTimeout(() => { if (voiceDevice) voiceDevice.disconnect(); }, 6 * 60 * 1000);
  } catch (e) {
    setBrowserStatus(e.detail || "Browser call could not start. Please try the phone number above.");
  }
});

$("browserHangupBtn").addEventListener("click", () => {
  if (voiceDevice) voiceDevice.disconnect();
});

loadMeta();
