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
async function wakeUp() {
  const el = $("status");
  const started = Date.now();
  el.dataset.state = "waking";
  el.textContent = "Waking up the API (free hosting sleeps when idle, this can take up to a minute)\u2026";
  for (;;) {
    try {
      const ctl = new AbortController();
      const t = setTimeout(() => ctl.abort(), 15000);
      const res = await fetch(API + "/health", { signal: ctl.signal });
      clearTimeout(t);
      if (res.ok) {
        el.dataset.state = "up";
        el.textContent = `API ready${Date.now() - started > 3000 ? " (it had been asleep)" : ""}`;
        return;
      }
    } catch (_) { /* retry */ }
    if (Date.now() - started > 120000) {
      el.dataset.state = "down";
      el.textContent = "The API is not responding. Try again in a minute.";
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
  const btn = ev.target.querySelector("button");
  btn.disabled = true;
  try {
    const link = await api("/api/links", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: $("url").value }),
    });
    current = link;
    const a = $("short-url");
    a.href = link.short_url;
    a.textContent = link.short_url;
    $("expires").textContent = new Date(link.expires_at).toLocaleString();
    $("result").hidden = false;
    $("stats").hidden = false;
    startPolling();
  } catch (e) {
    err.textContent = e.message;
    err.hidden = false;
  } finally {
    btn.disabled = false;
  }
});

$("open-btn").addEventListener("click", () => {
  if (current) window.open(current.short_url, "_blank", "noopener");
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
    $("total").textContent = s.total_clicks;
    drawChart(s.by_hour);
    const ul = $("referrers");
    ul.innerHTML = "";
    if (!s.by_referrer.length) ul.innerHTML = "<li><span>No clicks yet</span></li>";
    for (const r of s.by_referrer) {
      const li = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = r.referrer;
      const n = document.createElement("b");
      n.textContent = r.clicks;
      li.append(name, n);
      ul.append(li);
    }
  } catch (_) { /* transient; next poll retries */ }
}

let lastHours = [];
function drawChart(hours) {
  lastHours = hours;
  const box = $("chart");
  const w = Math.max(box.clientWidth, 280), h = 160, pad = 24;
  if (!hours.length) { box.innerHTML = ""; return; }
  const max = Math.max(...hours.map((x) => x.clicks), 1);
  const bw = Math.min(48, (w - pad * 2) / hours.length - 6);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  hours.forEach((x, i) => {
    const bh = ((h - pad * 2) * x.clicks) / max;
    const bx = pad + i * (bw + 6);
    const rect = document.createElementNS(ns, "rect");
    rect.setAttribute("x", bx); rect.setAttribute("y", h - pad - bh);
    rect.setAttribute("width", bw); rect.setAttribute("height", bh);
    rect.setAttribute("rx", 3); rect.setAttribute("fill", "var(--accent)");
    const label = document.createElementNS(ns, "text");
    label.setAttribute("x", bx + bw / 2); label.setAttribute("y", h - 6);
    label.setAttribute("text-anchor", "middle"); label.setAttribute("fill", "var(--muted)");
    label.setAttribute("font-size", "10");
    label.textContent = new Date(x.hour).toLocaleTimeString([], { hour: "numeric" });
    const val = document.createElementNS(ns, "text");
    val.setAttribute("x", bx + bw / 2); val.setAttribute("y", h - pad - bh - 4);
    val.setAttribute("text-anchor", "middle"); val.setAttribute("fill", "var(--fg)");
    val.setAttribute("font-size", "11");
    val.textContent = x.clicks;
    svg.append(rect, label, val);
  });
  box.innerHTML = "";
  box.append(svg);
}
window.addEventListener("resize", () => drawChart(lastHours));

wakeUp();
