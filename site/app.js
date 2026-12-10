const API = window.API_BASE;
const $ = (id) => document.getElementById(id);
let current = null; // {code, short_url}
let pollTimer = null;

async function api(path, options) {
  const res = await fetch(API + path, options);
  let body = null;
  try { body = await res.json(); } catch (_) { /* non-JSON error */ }
  if (!res.ok) throw new Error((body && body.detail) || `Request failed (${res.status})`);
  return body;
}

// --- API status. Free hosting sleeps when idle, so the first request can take ~60 s. ---
function setStatus(state, text) {
  $("status").dataset.state = state;
  $("status-text").textContent = text;
}

async function wakeUp() {
  const started = Date.now();
  setStatus("waking", "Waking API (up to 60 s)");
  for (;;) {
    try {
      const ctl = new AbortController();
      const t = setTimeout(() => ctl.abort(), 15000);
      const res = await fetch(API + "/health", { signal: ctl.signal });
      clearTimeout(t);
      if (res.ok) {
        setStatus("up", Date.now() - started > 3000 ? "API ready (was asleep)" : "API ready");
        return;
      }
    } catch (_) { /* retry */ }
    if (Date.now() - started > 120000) {
      setStatus("down", "API not responding, try again soon");
      return;
    }
    await new Promise((r) => setTimeout(r, 3000));
  }
}

// --- Create ---
$("create-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const err = $("create-error");
  err.hidden = true;
  const btn = ev.target.querySelector("button[type=submit]");
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Creating\u2026";
  try {
    const link = await api("/api/links", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: $("url").value.trim() }),
    });
    current = link;
    const a = $("short-url");
    a.href = link.short_url;
    a.textContent = link.short_url;
    $("expires").textContent = new Date(link.expires_at).toLocaleString();
    $("result").hidden = false;
    startPolling();
  } catch (e) {
    err.textContent = e.message;
    err.hidden = false;
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
});

$("open-btn").addEventListener("click", () => {
  if (current) window.open(current.short_url, "_blank", "noopener");
});

$("copy-btn").addEventListener("click", async (ev) => {
  if (!current) return;
  try {
    await navigator.clipboard.writeText(current.short_url);
    ev.target.textContent = "Copied";
  } catch (_) {
    ev.target.textContent = "Copy failed";
  }
  setTimeout(() => { ev.target.textContent = "Copy"; }, 1500);
});

// A cross-origin fetch with redirect "manual" sends the request (and counts a click) without following it.
$("burst-btn").addEventListener("click", async (ev) => {
  if (!current) return;
  const btn = ev.target;
  btn.disabled = true;
  for (let i = 0; i < 5; i++) {
    try { await fetch(current.short_url, { redirect: "manual" }); } catch (_) { /* ignore */ }
  }
  btn.disabled = false;
  refreshStats();
});

// --- Stats ---
function startPolling() {
  clearInterval(pollTimer);
  refreshStats();
  pollTimer = setInterval(refreshStats, 2000);
}

async function refreshStats() {
  if (!current) return;
  try {
    const s = await api(`/api/links/${current.code}/stats`);
    $("total").textContent = s.total_clicks.toLocaleString();
    $("updated").textContent = "Updated " + new Date().toLocaleTimeString();
    drawChart(s.by_hour);
    renderReferrers(s.by_referrer, s.total_clicks);
  } catch (_) { /* transient; next poll retries */ }
}

function renderReferrers(refs, total) {
  const ul = $("referrers");
  ul.innerHTML = "";
  if (!refs.length) {
    const li = document.createElement("li");
    li.className = "none";
    li.textContent = "No clicks yet";
    ul.append(li);
    return;
  }
  for (const r of refs) {
    const li = document.createElement("li");
    li.style.setProperty("--w", total ? `${(r.clicks / total) * 100}%` : "0%");
    const name = document.createElement("span");
    name.textContent = r.referrer;
    const n = document.createElement("b");
    n.textContent = r.clicks;
    li.append(name, n);
    ul.append(li);
  }
}

let lastHours = [];
function drawChart(hours) {
  lastHours = hours;
  const box = $("chart");
  $("chart-empty").hidden = hours.length > 0;
  box.hidden = hours.length === 0;
  if (!hours.length) { box.innerHTML = ""; return; }
  const w = Math.max(box.clientWidth, 280), h = 170, padB = 24, padT = 22;
  const max = Math.max(...hours.map((x) => x.clicks), 1);
  const slot = (w - 8) / Math.max(hours.length, 4);
  const bw = Math.min(56, slot - 8);
  const ns = "http://www.w3.org/2000/svg";
  const el = (name, attrs, text) => {
    const n = document.createElementNS(ns, name);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const svg = el("svg", { viewBox: `0 0 ${w} ${h}` });
  svg.append(el("line", { class: "grid", x1: 0, x2: w, y1: h - padB, y2: h - padB }));
  hours.forEach((x, i) => {
    const bh = Math.max(2, ((h - padB - padT) * x.clicks) / max);
    const bx = 4 + i * slot + (slot - bw) / 2;
    svg.append(
      el("rect", { class: "bar", x: bx, y: h - padB - bh, width: bw, height: bh, rx: 4 }),
      el("text", { class: "val", x: bx + bw / 2, y: h - padB - bh - 6, "text-anchor": "middle" }, x.clicks),
      el("text", { class: "axis", x: bx + bw / 2, y: h - 7, "text-anchor": "middle" },
        new Date(x.hour).toLocaleTimeString([], { hour: "numeric" })),
    );
  });
  box.innerHTML = "";
  box.append(svg);
}
window.addEventListener("resize", () => drawChart(lastHours));

renderReferrers([], 0);
wakeUp();
