"use strict";
const $ = (s) => document.querySelector(s);
const store = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
};

let view = store.get("view", "preview");
let cur = store.get("app", "weather");
let onPanel = "";
let sceneKey = null, sceneSeq = 0;   // what is shown, ignoring the timestamps the server stamps on every response
let t0 = performance.now();
let frameBusy = false;

// ---- helpers ---------------------------------------------------------------------------------------------------------
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function dur(s) {
  if (s == null) return "-";
  s = Math.round(s);
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${s % 60}s`;
  return `${s}s`;
}
const kb = (b) => (b == null ? "-" : b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.round(b / 1024) + " KB");
function rssiText(r) {
  if (r == null) return "-";
  const q = r >= -55 ? ["excellent", "good"] : r >= -65 ? ["good", "good"] : r >= -75 ? ["fair", "warn"] : ["weak", "bad"];
  return `<span class="${q[1]}">${r} dBm (${q[0]})</span>`;
}
const row = (k, v) => `<dt>${k}</dt><dd>${v}</dd>`;
async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw Object.assign(new Error(path + " " + r.status), { status: r.status });
  return r.json();
}
// The same with the API token (asked for once and kept on this device; asked again if the server rejects it). Resolves to
// null if the token prompt is cancelled. A failed request throws with .status and the server's {"error"} as the message.
async function authApi(path, opts = {}) {
  for (let attempt = 0; attempt < 2; attempt++) {
    let token = store.get("token", "");
    if (!token) { token = await askToken(); if (!token) return null; store.set("token", token); }
    const r = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), Authorization: "Bearer " + token } });
    if (r.status === 401) { store.set("token", ""); continue; }
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(body.error || path + " " + r.status), { status: r.status });
    return body;
  }
  return null;
}

// ---- plugins ---------------------------------------------------------------------------------------------------------
// What a plugin's scripts can use (docs/PLUGINS.md): its tab's show hook, a callback when the previewed app
// changes, and the shared helpers above (also available as plain globals: $, store, api, authApi, esc, dur, kb, row, askToken).
const PixelbricksUI = {
  tabs: {},                                   // tab id -> {show()}
  tab(id, hooks) { this.tabs[id] = hooks; },
  appListeners: [],
  onApp(fn) { this.appListeners.push(fn); },   // fn(app name), whenever the preview's app list refreshes
  get app() { return cur; },
  $, store, api, authApi, esc, dur, kb, row,
  askToken: (...a) => askToken(...a), setView: (v) => setView(v), loadApps: () => loadApps(),
};
window.PixelbricksUI = PixelbricksUI;

function loadScript(src) {
  return new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = src; s.onload = resolve; s.onerror = () => { console.error("plugin script failed:", src); resolve(); };
    document.body.appendChild(s);
  });
}
// Each plugin's tab (a nav button before Device, and its view), its panel under the preview, its styles, then its scripts.
async function loadPlugins() {
  let tabs = [];
  try { tabs = (await api("/api/tabs")).tabs; } catch (e) { return; }   // offline: just the built-in tabs
  const text = (u) => fetch(u).then((r) => (r.ok ? r.text() : "")).catch(() => "");
  for (const t of tabs) {
    t.styles.forEach((href) => document.head.insertAdjacentHTML("beforeend", `<link rel="stylesheet" href="${esc(href)}">`));
    if (t.html) {
      $("#device").insertAdjacentHTML("beforebegin", `<main id="${esc(t.id)}" class="view hidden">${await text(t.html)}</main>`);
      $('.tab[data-view="device"]').insertAdjacentHTML("beforebegin", `<button class="tab" data-view="${esc(t.id)}" type="button">${esc(t.title)}</button>`);
    }
    if (t.preview_html) $("#preview-ext").insertAdjacentHTML("beforeend", await text(t.preview_html));
  }
  for (const t of tabs) for (const src of t.scripts) await loadScript(src);
}

// ---- tabs ------------------------------------------------------------------------------------------------------------
const views = () => [...document.querySelectorAll(".view")].map((el) => el.id);
function setView(v) {
  if (!views().includes(v)) v = "preview";
  view = v;
  store.set("view", v);
  document.querySelectorAll(".view").forEach((el) => el.classList.toggle("hidden", el.id !== v));
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  if (v === "device") pollStatus();
  else if (v === "preview") { loadApps(); pollScene(); }
  else if (PixelbricksUI.tabs[v] && PixelbricksUI.tabs[v].show) PixelbricksUI.tabs[v].show();
}

// ---- each app's own settings -----------------------------------------------------------------------------------------
// An app with SETTINGS (server side) gets a "Settings" link under its chip; the form is made from what it declares.
const appSettings = (() => {
  let app = null, open = false;
  const panel = () => $("#appsettings"), btn = () => $("#appset-btn");
  function offer(name, has) {
    if (name !== app) { app = name; open = false; panel().classList.add("hidden"); panel().innerHTML = ""; }
    btn().classList.toggle("hidden", !has);
    btn().textContent = open ? "Close settings" : "Settings";
    btn().onclick = () => { open = !open; panel().classList.toggle("hidden", !open); btn().textContent = open ? "Close settings" : "Settings"; if (open) render(); };
  }
  async function save(path, body, note) {
    try { if (await authApi(path, { method: "POST", body: JSON.stringify(body) })) note.textContent = "Saved."; }
    catch (e) { note.textContent = e.message; }
  }
  async function render() {
    let d;
    try { d = await authApi("/api/app-settings?app=" + encodeURIComponent(app)); } catch (e) { panel().textContent = e.message; return; }
    if (!d) return;                                      // the token prompt was cancelled
    const field = (f) => `<label class="set"><span>${esc(f.label)}</span>` + (f.type === "choice"
      ? `<select name="${esc(f.name)}"><option value="">not set</option>${f.choices.map((c) => `<option${c === f.value ? " selected" : ""}>${esc(c)}</option>`).join("")}</select>`
      : f.type === "text"
      ? `<input type="text" name="${esc(f.name)}" maxlength="${f.max}" autocapitalize="characters" placeholder="${esc(f.default ?? "")}" value="${esc(f.value ?? "")}">`
      : `<input type="number" name="${esc(f.name)}" min="${f.min}" max="${f.max}" placeholder="${esc(f.default ?? "")}" value="${esc(f.value ?? "")}">`) + "</label>";
    panel().innerHTML = d.sections.map((s, i) => `<section class="card" data-i="${i}"><h2>${esc(s.title)}</h2><p class="dim small">${esc(s.note)}</p>
      ${s.fields.length ? `<form class="fields">${s.fields.map(field).join("")}<button class="btn" type="submit">Save</button></form>` : ""}
      ${s.keys.map((k) => `<form class="key" data-name="${esc(k.name)}"><span>${esc(k.label)} <span class="${k.set ? "good" : "dim"} small">${k.set ? "set" : "not set"}</span></span>
        <span class="row"><input type="password" autocomplete="off" placeholder="${k.set ? "Replace key" : "Paste key"}"><button class="btn ghost" type="submit">Save</button>${k.set ? '<button class="btn ghost" type="button" data-clear>Remove</button>' : ""}</span>${k.name === "aeroapi_key" ? '<a class="small" href="https://www.flightaware.com/commercial/aeroapi/#pricing-cards" target="_blank" rel="noopener">Get a FlightAware key</a>' : ""}</form>`).join("")}
      <p class="dim small note"></p></section>`).join("");
    panel().querySelectorAll("section").forEach((sec) => {
      const note = sec.querySelector(".note"), i = +sec.dataset.i;
      const fields = sec.querySelector("form.fields");
      if (fields) fields.onsubmit = (e) => { e.preventDefault(); save("/api/app-settings", { app, index: i, values: Object.fromEntries(new FormData(fields)) }, note); };
      sec.querySelectorAll("form.key").forEach((f) => {
        const send = async (value) => { await save("/api/setup/key", { name: f.dataset.name, value }, note); render(); };
        f.onsubmit = (e) => { e.preventDefault(); send(f.querySelector("input").value); };
        const clr = f.querySelector("[data-clear]");
        if (clr) clr.onclick = () => send("");
      });
    });
  }
  return { offer };
})();

// ---- preview ---------------------------------------------------------------------------------------------------------
async function loadApps() {
  try {
    const r = await api("/api/apps");
    onPanel = r.panel;
    // Off is not one of the apps: it has its own button.
    const apps = r.apps.filter((a) => a !== "off");
    if (!apps.includes(cur)) cur = apps.includes("weather") ? "weather" : apps[0];
    // Top row: one chip per main app (the first part of the name). Apps like "weather/chart" are variants of "weather" and
    // only appear in a second row once their main app is the one selected.
    const group = (a) => a.split("/")[0];
    const groups = [...new Set(apps.map(group))];
    const members = (g) => apps.filter((a) => group(a) === g);
    const title = (a) => (r.titles || {})[a] || a;
    const pick = (a) => { cur = a; store.set("app", cur); sceneKey = null; syncLive(); loadApps(); pollScene(); };
    // The list refreshes every few seconds: rewrite a row only when it changed, and keep where it was scrolled to, so a
    // swipe along it is not cut off and it does not jump back to the start.
    const fill = (el, html) => { if (el.innerHTML !== html) { const x = el.scrollLeft; el.innerHTML = html; el.scrollLeft = x; } };
    fill($("#chips"), groups.map((g) =>
      `<button class="chip ${group(cur) === g ? "sel" : ""}" data-g="${esc(g)}" type="button">${esc(title(g))}${group(onPanel) === g ? '<span class="on">on panel</span>' : ""}</button>`).join(""));
    $("#chips").querySelectorAll(".chip").forEach((b) => (b.onclick = () => {
      const g = b.dataset.g;
      if (group(cur) !== g) pick(members(g).includes(g) ? g : members(g)[0]);
    }));
    const subs = members(group(cur));
    $("#subchips").classList.toggle("hidden", subs.length < 2);
    fill($("#subchips"), subs.length < 2 ? "" : subs.map((a) =>
      `<button class="chip sub ${a === cur ? "sel" : ""}" data-a="${esc(a)}" type="button">${esc(a === group(a) ? "main" : a.slice(group(a).length + 1))}${a === onPanel ? '<span class="on">on panel</span>' : ""}</button>`).join(""));
    $("#subchips").querySelectorAll(".chip").forEach((b) => (b.onclick = () => pick(b.dataset.a)));
    appSettings.offer(group(cur), (r.settings || []).includes(group(cur)));
    $("#send").disabled = cur === onPanel;
    $("#off").disabled = onPanel === "off";
    $("#off").textContent = onPanel === "off" ? "Panel is off" : "Turn panel off";
    PixelbricksUI.appListeners.forEach((fn) => { try { fn(cur); } catch (e) { console.error(e); } });
    const errs = Object.entries(r.errors).map(([f, e]) => f + ":\n" + e).join("\n");
    $("#errs").textContent = errs;
    $("#errs").classList.toggle("hidden", !errs);
  } catch (e) { /* offline: keep what we have */ }
}
const keyOf = (s) => JSON.stringify({ ...s, now_ms: 0, built_ms: 0 });
let live = null;     // the panel's own stream, used to preview whatever is on the panel
function showScene(s, text) {
  sceneKey = keyOf(s); sceneSeq++; t0 = performance.now(); $("#json").textContent = JSON.stringify(s, null, 1);
  if (window.wasmView.ready) window.wasmView.load(text);
  $("#status").textContent = `${cur} · ${s.nodes.length} nodes` + (live ? " · live feed" : "");
}
// The app that is on the panel is previewed from the same stream the panel receives (same scenes, newest one wins); other apps are previewed from the per-app feed, polled.
function syncLive() {
  const want = window.wasmView.ready && view === "preview" && !document.hidden && onPanel && cur === onPanel;
  if (want && !live) {
    sceneKey = null;
    live = new EventSource("/stream?viewer=1");
    live.addEventListener("scene", (e) => {
      try {
        const s = JSON.parse(e.data);
        showScene(s, e.data);
      } catch (err) { /* ignore a bad scene, as the panel does */ }
    });
  } else if (!want && live) {
    live.close(); live = null; sceneKey = null; if (view === "preview") pollScene();
  }
}
async function pollScene() {
  if (live) return;
  try {
    const s = await api("/scene.json?app=" + encodeURIComponent(cur));
    if (keyOf(s) !== sceneKey) showScene(s, JSON.stringify(s));
    else $("#status").textContent = `${cur} · ${s.nodes.length} nodes`;
  } catch (e) { $("#status").textContent = cur + " · " + (e.status ? "error " + e.status : "server unreachable"); }
}
function nextFrame() {
  if (window.wasmView.ready) return;      // the live canvas replaces the server-rendered PNG, which stays as the fallback
  if (frameBusy || view !== "preview" || document.hidden) return;
  frameBusy = true;
  const img = new Image(), t = Math.round(performance.now() - t0);
  img.onload = () => { $("#frame").src = img.src; frameBusy = false; };
  img.onerror = () => { frameBusy = false; };
  img.src = `/frame.png?app=${encodeURIComponent(cur)}&t=${t}&v=${sceneSeq}`;
}
function askToken() {
  return new Promise((resolve) => {
    $("#token").classList.remove("hidden");
    $("#token-input").focus();
    const done = (v) => { $("#token").classList.add("hidden"); $("#token-form").onsubmit = null; $("#token-cancel").onclick = null; resolve(v); };
    $("#token-form").onsubmit = (e) => { e.preventDefault(); done($("#token-input").value.trim()); };
    $("#token-cancel").onclick = () => done(null);
  });
}
async function sendToPanel(app = cur) {
  for (let attempt = 0; attempt < 2; attempt++) {
    let token = store.get("token", "");
    if (!token) { token = await askToken(); if (!token) return; store.set("token", token); }
    const r = await fetch("/api/panel", { method: "POST", headers: { Authorization: "Bearer " + token }, body: JSON.stringify({ app }) });
    if (r.ok) { $("#sendmsg").textContent = app === "off" ? "Panel off." : `Sent: panel shows ${app} within a few seconds.`; loadApps(); return; }
    if (r.status === 401) { store.set("token", ""); $("#sendmsg").textContent = "Token rejected."; continue; }
    $("#sendmsg").textContent = "Failed (" + r.status + ")";
    return;
  }
}
$("#send").onclick = () => sendToPanel();
$("#off").onclick = () => sendToPanel("off");

// Full screen preview: the browser's own full screen (and landscape) where it allows it, else the stage just covers the
// window (iPhone Safari has no full screen for pages). Tap the preview, or Escape, to leave.
const liveStage = () => ($("#wasm").classList.contains("hidden") ? $("#frame") : $("#wasm")).parentElement;
function setFull(on) {
  document.querySelectorAll(".stage").forEach((s) => s.classList.remove("full"));
  document.body.classList.toggle("full-open", on);
  if (on) {
    liveStage().classList.add("full");
    const el = document.documentElement;
    if (el.requestFullscreen) el.requestFullscreen().then(() => screen.orientation?.lock?.("landscape")).catch(() => {});
  } else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}
$("#fullscreen").onclick = () => setFull(true);
document.querySelectorAll("#preview .stage").forEach((s) => { s.onclick = () => setFull(!s.classList.contains("full")); });
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && document.body.classList.contains("full-open")) setFull(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.body.classList.contains("full-open")) setFull(false); });

// ---- device ----------------------------------------------------------------------------------------------------------
function renderStatus(s) {
  const d = s.device, rep = d.reported || {};
  const pill = $("#pill");
  pill.classList.toggle("on", d.connected);
  $("#pill-text").textContent = d.connected ? "Panel online" : d.last_seen_s == null ? "Panel never seen" : `Panel offline · ${dur(d.last_seen_s)}`;
  if (view !== "device") return;

  $("#d-panel").innerHTML =
    row("Status", d.connected ? '<span class="good">connected</span>' : '<span class="bad">not responding</span>') +
    row("Last seen", d.last_seen_s == null ? "never" : dur(d.last_seen_s) + " ago") +
    row("Uptime", dur(rep.up)) + row("Showing", `${esc(s.panel.app)}`) +
    row("Scenes shown", rep.sv != null ? rep.sv : "-") + row("Firmware", esc(rep.fw || "-")) +
    row("Last reset", esc(rep.rst_name || "-")) + row("Refresh", rep.hz ? rep.hz + " Hz minimum" : "-") +
    row("Brightness", rep.br != null ? rep.br + " / " + rep.br_max : "-");
  $("#d-net").innerHTML =
    row("Address", esc(d.ip || "-")) + row("Wi-Fi signal", rssiText(rep.rssi)) +
    row("Fetches", rep.ok != null ? `${rep.ok} ok · <span class="${rep.fail ? "warn" : ""}">${rep.fail} failed</span>` : "-") +
    row("Updates", rep.st == null ? "-" : rep.st ? '<span class="good">pushed (live stream)</span>' : '<span class="warn">polling (stream down)</span>') +
    row("Scene to screen", rep.lat != null ? `${rep.lat} ms <span class="dim">(load ${rep.ld ?? "-"} ms, draw ${rep.sh ?? "-"} ms)</span>` : "-") +
    row("Countdown tick", rep.tmax ? `${rep.tmin}–${rep.tmax} ms <span class="dim">(target unchanged)</span>` : "-") +
    row("Pushed / health reports", `${s.requests.pushes} / ${s.requests.panel_polls}`) + row("Reboots seen", d.reboots_seen);
  const bar = (label, free, total) => {
    if (free == null) return `<div class="memrow"><span>${label}</span><span>-</span></div><div class="bar"></div>`;
    const pct = total ? Math.max(0, Math.min(100, (free / total) * 100)) : 0;
    return `<div class="memrow"><span>${label}</span><span>${kb(free)} free</span></div><div class="bar"><div style="width:${pct}%"></div></div>`;
  };
  $("#d-mem").innerHTML = bar("Internal RAM", rep.heap, 327680) + bar("PSRAM", rep.psram, 16 * 1048576) +
    `<div class="memrow"><span>Largest free block</span><span>${kb(rep.hmax)}</span></div>`;
  // Feeds: rows from the apps' and plugins' STATUS functions ({label, state: good|warn|bad|null, text})
  $("#d-feeds-card").classList.toggle("hidden", !s.feeds.length);
  $("#d-feeds").innerHTML = s.feeds.map((f) =>
    row(esc(f.label), f.state ? `<span class="${esc(f.state)}">${esc(f.text)}</span>` : esc(f.text))).join("");
  $("#d-server").innerHTML =
    row("Uptime", dur(s.server.uptime_s)) + row("Panel app", esc(s.panel.app)) + row("Apps loaded", s.server.apps) +
    row("Preview frames", s.requests.frames) + row("Python", esc(s.server.python));
  $("#d-events").innerHTML = (d.events.length ? d.events : [{ ago_s: null, text: "No events yet" }])
    .map((e) => `<li><time>${e.ago_s == null ? "" : dur(e.ago_s) + " ago"}</time><span>${esc(e.text)}</span></li>`).join("");
}
async function pollStatus() {
  try { renderStatus(await api("/api/status")); }
  catch (e) { $("#pill").classList.remove("on"); $("#pill-text").textContent = "Server unreachable"; }
}

// ---- boot ------------------------------------------------------------------------------------------------------------
// Plugins load first (their tabs and scripts), so the remembered tab, or one named in the link, can be opened.
async function boot() {
  // One-time setup link: /#token=XYZ (or /#setup&token=XYZ, which then opens that tab) stores the token on this device
  // and removes it from the address bar.
  const t = location.hash.match(/^#(?:([a-z0-9-]+)&)?token=([A-Za-z0-9_-]{20,})$/);
  if (t) { store.set("token", t[2]); history.replaceState(null, "", location.pathname + location.search + (t[1] ? "#" + t[1] : "")); }
  await loadPlugins();
  document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
  const linked = location.hash.slice(1).split("/")[0];      // #draw/<name> opens the Draw tab
  setView(views().includes(linked) ? linked : view);
  pollStatus();
  const lv = $("#levels");
  lv.checked = store.get("levels", "1") === "1"; window.wasmView.levels = lv.checked;
  lv.onchange = () => { window.wasmView.levels = lv.checked; store.set("levels", lv.checked ? "1" : "0"); window.wasmView.repaint(); };
  window.wasmView.init($("#wasm"), () => view === "preview").then((ok) => {
    if (!ok) return;
    $("#wasm").classList.remove("hidden"); $("#png-wrap").classList.add("hidden");
    sceneKey = null; pollScene();           // hand the current scene to the renderer
  });
  setInterval(nextFrame, 100);
  // With the live canvas the scene is re-fetched twice a second (the old PNG route re-rendered from fresh data every 100 ms).
  let lastPoll = 0;
  setInterval(() => {
    if (view !== "preview" || document.hidden) return;
    const every = window.wasmView.ready ? 500 : 2000;
    syncLive();
    if (performance.now() - lastPoll >= every - 20) { lastPoll = performance.now(); pollScene(); }
  }, 250);
  setInterval(() => { if (!document.hidden) pollStatus(); }, view === "device" ? 2000 : 5000);
  setInterval(() => { if (view === "preview" && !document.hidden) loadApps(); }, 10000);
  // A mouse wheel scrolls up and down: over a chip row that does not fit, turn it into scrolling along the row.
  document.querySelectorAll(".chips").forEach((el) => el.addEventListener("wheel", (e) => {
    if (el.scrollWidth <= el.clientWidth || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    el.scrollLeft += e.deltaY; e.preventDefault();
  }, { passive: false }));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) pollStatus(); });
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
}
window.addEventListener("DOMContentLoaded", boot);
