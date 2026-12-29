/* InterviewReady Lab console (P15 Zone B). Token stays in sessionStorage. */
"use strict";
const $ = (id) => document.getElementById(id);
let currentRunId = null;
let compareIds = [];

function showError(msg) {
  const box = $("labError");
  box.textContent = msg || "Something went wrong. Please try again.";
  box.hidden = false;
}
function clearError() { $("labError").hidden = true; }
function token() { return sessionStorage.getItem("labToken") || ""; }

async function labApi(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", "X-Lab-Token": token(), ...(options.headers || {}) },
  });
  if (res.status === 404) {
    const err = new Error("Lab unavailable. Please check the token and try again.");
    err.detail = err.message;
    throw err;
  }
  let data = {};
  try { data = await res.json(); } catch (e) { /* empty */ }
  if (!res.ok) {
    const err = new Error(data.detail || "Request failed");
    err.detail = data.detail || "";
    throw err;
  }
  return data;
}

async function loadCategories() {
  try {
    const res = await fetch("/api/meta");
    const meta = await res.json();
    ["runCategory", "suiteCategory"].forEach((id) => {
      const sel = $(id);
      sel.innerHTML = "";
      (meta.categories || []).forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = c.name || c.id;
        if (c.id === "system_design") opt.selected = true;
        sel.appendChild(opt);
      });
    });
  } catch (e) { /* selects stay empty; runs will fail friendly */ }
}

async function loadCounter() {
  try {
    const c = await labApi("/api/lab/counter");
    const pct = c.max_total ? Math.min(100, (100 * c.total_calls) / c.max_total) : 0;
    $("meterFill").style.width = pct + "%";
    $("meterText").textContent =
      `${c.total_calls} / ${c.max_total} model calls used (${c.remaining} left; max ${c.max_per_run} per run).`;
  } catch (e) { /* locked */ }
}

function estimateText(kind) {
  return kind === "dry"
    ? "Dry run: 0 model calls will be spent."
    : "Real run: about 25 model calls will be spent (hard cap applies).";
}

function collectRun() {
  return {
    mode: $("runMode").value,
    profile: $("runProfile").value,
    category: $("runCategory").value || "system_design",
    level: $("runLevel").value,
    seed: $("runSeed").value === "" ? null : Number($("runSeed").value),
    dry: $("runKind").value === "dry",
  };
}

async function executeRun(payload) {
  clearError();
  const btn = $("runBtn"); btn.disabled = true;
  try {
    const summary = await labApi("/api/lab/run", { method: "POST", body: JSON.stringify(payload) });
    await loadCounter();
    await loadRuns();
    await selectRun(summary.run_id);
    $("authStatus").textContent = `Finished ${summary.run_id}: verdict ${summary.verdict || "unknown"}.`;
  } catch (e) {
    showError(e.detail || "The run could not be completed. Please try again.");
  } finally { btn.disabled = false; }
}

$("runBtn").addEventListener("click", () => {
  const base = collectRun();
  if (base.dry) { executeRun({ ...base, approve: false }); return; }
  $("approveText").textContent =
    `${estimateText("real")} Press Approve and run only if you agree to spend them.`;
  $("approvePanel").hidden = false;
});
$("approveRunBtn").addEventListener("click", () => {
  $("approvePanel").hidden = true;
  executeRun({ ...collectRun(), dry: false, approve: true });
});
$("cancelApproveBtn").addEventListener("click", () => { $("approvePanel").hidden = true; });

async function executeSuite(payload) {
  clearError();
  const btn = $("suiteBtn"); btn.disabled = true;
  try {
    const data = await labApi("/api/lab/suite", { method: "POST", body: JSON.stringify(payload) });
    renderSuite(data);
    await loadCounter();
    await loadRuns();
  } catch (e) {
    showError(e.detail || "The suite could not be completed. Please try again.");
  } finally { btn.disabled = false; }
}

function renderSuite(data) {
  const wrap = $("suiteResults");
  wrap.innerHTML = "";
  const rows = data.rows || [];
  if (!rows.length) { wrap.textContent = "No runs completed."; return; }
  const table = document.createElement("table");
  table.innerHTML = "<thead><tr><th>Mode</th><th>Profile</th><th>Verdict</th><th>Violations</th><th>Run</th></tr></thead>";
  const tbody = document.createElement("tbody");
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${r.mode}</td><td>${r.profile}</td><td class="verdict-${r.verdict || "unknown"}">${r.verdict || "unknown"}</td><td>${r.violations}</td><td>${r.run_id}</td>`;
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  const note = document.createElement("p");
  note.textContent = `Passed ${data.passed}/${data.total_runs} · calls used this suite: ${data.calls_used}`;
  wrap.appendChild(note);
  wrap.appendChild(table);
}

$("suiteBtn").addEventListener("click", () => {
  const base = {
    category: $("suiteCategory").value || "system_design",
    level: $("suiteLevel").value,
    dry: $("suiteKind").value === "dry",
  };
  if (base.dry) { executeSuite(base); return; }
  $("suiteApproveText").textContent =
    "Real suite: about 25 model calls per run, up to 9 runs. The hard caps still apply.";
  $("suiteApprovePanel").hidden = false;
});
$("approveSuiteBtn").addEventListener("click", () => {
  $("suiteApprovePanel").hidden = true;
  executeSuite({
    category: $("suiteCategory").value || "system_design",
    level: $("suiteLevel").value, dry: false, approve: true,
  });
});
$("cancelSuiteBtn").addEventListener("click", () => { $("suiteApprovePanel").hidden = true; });

async function loadRuns() {
  try {
    const params = new URLSearchParams();
    if ($("filterMode").value) params.set("mode", $("filterMode").value);
    if ($("filterVerdict").value) params.set("verdict", $("filterVerdict").value);
    if ($("filterSearch").value) params.set("q", $("filterSearch").value);
    const data = await labApi("/api/lab/runs?" + params.toString());
    renderRuns(data.runs || []);
  } catch (e) { /* locked */ }
}

function renderRuns(runs) {
  const body = $("runsBody");
  body.innerHTML = "";
  const shown = runs.slice(0, 25);
  shown.forEach((r) => {
    const tr = document.createElement("tr");
    tr.dataset.runId = r.run_id;
    const cb = document.createElement("input");
    cb.type = "checkbox"; cb.setAttribute("aria-label", "Compare " + r.run_id);
    cb.addEventListener("click", (ev) => ev.stopPropagation());
    cb.addEventListener("change", () => toggleCompare(r.run_id, cb.checked));
    const cells = [
      cb, r.run_id,
      `${r.mode || "?"} / ${r.profile || "?"}`,
      r.category || "?", r.verdict || "—", String(r.violations ?? "—"), String(r.turns ?? "—"),
    ];
    cells.forEach((value, i) => {
      const td = document.createElement("td");
      if (i === 0) td.appendChild(cb);
      else td.textContent = value;
      if (i === 4) td.className = "verdict-" + (r.verdict || "unknown");
      tr.appendChild(td);
    });
    tr.addEventListener("click", () => selectRun(r.run_id));
    body.appendChild(tr);
  });
  if (runs.length > shown.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td colspan="7">Showing the latest ${shown.length} of ${runs.length} runs. Use the filters above to narrow the list.</td>`;
    body.appendChild(tr);
  }
  if (!runs.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = '<td colspan="7">No runs yet. Run one above.</td>';
    body.appendChild(tr);
  }
}

async function toggleCompare(runId, on) {
  if (on) {
    if (!compareIds.includes(runId)) compareIds.push(runId);
    if (compareIds.length > 2) compareIds = compareIds.slice(-2);
  } else {
    compareIds = compareIds.filter((x) => x !== runId);
  }
  if (compareIds.length < 2) { $("compareBox").hidden = true; $("compareBox").innerHTML = ""; return; }
  try {
    const details = [];
    for (const id of compareIds) details.push(await labApi("/api/lab/runs/" + encodeURIComponent(id)));
    renderCompare(details);
  } catch (e) { showError(e.detail || "Could not load the runs to compare."); }
}

function renderCompare(details) {
  const box = $("compareBox");
  box.innerHTML = "";
  details.forEach((d) => {
    const call = d.call || {};
    const card = document.createElement("article");
    card.className = "card";
    const scores = (d.judge && d.judge.scores) || {};
    const lines = [
      ["Run", call.run_id], ["Mode / profile", `${call.mode} / ${call.profile}`],
      ["Verdict", (d.judge && d.judge.verdict) || "unknown"],
      ["Violations", String(((d.checks || {}).violations || []).length)],
      ["Turns", String((call.turns || []).length)],
      ["Overall", String(((call.report || {}).overall) ?? "incomplete")],
      ["Scores", Object.keys(scores).map((k) => `${k}: ${scores[k]}`).join(", ") || "—"],
    ];
    card.innerHTML = "<h3>Side by side</h3>";
    lines.forEach(([k, v]) => {
      const p = document.createElement("p");
      p.textContent = `${k}: ${v}`;
      card.appendChild(p);
    });
    box.appendChild(card);
  });
  box.hidden = false;
}

function wordCount(text) {
  const t = (text || "").trim();
  return t ? t.split(/\s+/).length : 0;
}

function trimResult(result) {
  if (Array.isArray(result)) {
    return result.map((item) => {
      if (item && typeof item === "object") {
        const copy = { ...item };
        delete copy.ideal_answer;
        return copy;
      }
      return item;
    });
  }
  return result;
}

async function selectRun(runId) {
  clearError();
  currentRunId = runId;
  let data;
  try {
    data = await labApi("/api/lab/runs/" + encodeURIComponent(runId));
  } catch (e) {
    showError(e.detail || "Could not load this run.");
    return;
  }
  const call = data.call || {};
  const mode = call.mode || "candidate";
  const limit = mode === "candidate" ? 25 : 40;
  $("detailSection").hidden = false;
  $("detailMeta").textContent =
    `${call.run_id} · ${call.mode}/${call.profile} · ${call.category}/${call.level} · dry=${call.dry}`;
  const log = $("detailTranscript");
  log.innerHTML = "";
  (call.turns || []).forEach((t) => {
    const div = document.createElement("div");
    div.className = t.speaker === "agent" ? "turn turn-agent" : "turn turn-user";
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = t.speaker;
    if (t.speaker === "agent") {
      const words = wordCount(t.text);
      const badge = document.createElement("span");
      badge.className = "word-badge" + (words > limit ? " over" : "");
      badge.textContent = words + " words";
      who.appendChild(badge);
    }
    div.appendChild(who);
    div.appendChild(document.createTextNode(t.text || ""));
    log.appendChild(div);
  });
  const calls = [];
  (call.turns || []).forEach((t) => (t.tool_calls || []).forEach((tc) => {
    calls.push({ turn: t.turn_no, tool: tc.tool, arguments: tc.arguments, result: trimResult(tc.result) });
  }));
  $("toolsPre").textContent = JSON.stringify(calls, null, 2) || "No tool calls.";
  const violations = (data.checks && data.checks.violations) || [];
  $("checksBody").innerHTML = violations.length
    ? "<ul>" + violations.map((v) => `<li>Turn ${v.turn}: <strong>${v.rule}</strong> — ${v.detail}</li>`).join("") + "</ul>"
    : "<p>No code-check violations.</p>";
  const judge = data.judge;
  if (judge && judge.scores) {
    $("judgeBody").innerHTML =
      `<p>Verdict: <strong class="verdict-${judge.verdict}">${judge.verdict}</strong></p>` +
      Object.keys(judge.scores).map((k) => `<p>${k}: ${judge.scores[k]} / 5 — ${judge.evidence && judge.evidence[k] ? judge.evidence[k] : ""}</p>`).join("") +
      `<p><em>${judge.fix_suggestion || ""}</em></p>`;
  } else {
    $("judgeBody").textContent = "No judge result saved for this run.";
  }
  $("detailSection").scrollIntoView({ behavior: "smooth", block: "start" });
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => {
      t.classList.toggle("is-active", t === tab);
      t.setAttribute("aria-selected", t === tab ? "true" : "false");
    });
    $("tabTools").hidden = tab.dataset.tab !== "tools";
    $("tabChecks").hidden = tab.dataset.tab !== "checks";
    $("tabJudge").hidden = tab.dataset.tab !== "judge";
  });
});

async function downloadExport(format) {
  if (!currentRunId) { showError("Select a run first."); return; }
  try {
    const res = await fetch(`/api/lab/runs/${encodeURIComponent(currentRunId)}/export?format=${format}`, {
      headers: { "X-Lab-Token": token() },
    });
    if (!res.ok) throw new Error("export failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${currentRunId}.${format === "md" ? "md" : "json"}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } catch (e) { showError("Export failed. Please try again."); }
}
$("exportMdBtn").addEventListener("click", () => downloadExport("md"));
$("exportJsonBtn").addEventListener("click", () => downloadExport("json"));

$("refreshRunsBtn").addEventListener("click", loadRuns);
["filterMode", "filterVerdict", "filterSearch"].forEach((id) => {
  $(id).addEventListener("change", loadRuns);
});

async function unlock() {
  try {
    await labApi("/api/lab/counter");
    $("authStatus").textContent = "Lab unlocked. You can run the simulator below.";
    await loadCounter();
    await loadRuns();
    return true;
  } catch (e) {
    $("authStatus").textContent = "Wrong token or Lab unavailable. Check LAB_TOKEN in .env.";
    return false;
  }
}

$("unlockForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  sessionStorage.setItem("labToken", $("labTokenInput").value.trim());
  await unlock();
});

loadCategories();
if (token()) { $("labTokenInput").value = token(); unlock(); }
