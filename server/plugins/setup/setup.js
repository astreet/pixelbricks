"use strict";
// The setup tab: pair a panel, set its location, units, night hours and FlightAware key, and connect a phone.
// Everything here needs the API token (install.sh opens this page with it).
(() => {
  const { $, api, authApi, esc } = PixelbricksUI;
  let st = null;            // the last /api/setup answer
  let qrFor = null;
  // [command, button, confirmation (none: sent straight away)]: what holding BOOT does, without opening the case
  const COMMANDS = [
    ["restart", "Restart", ""],
    ["forget_server", "Forget this server", "The panel forgets this server and shows a new pairing code (for pairing it with another one). Go ahead?"],
    ["forget_wifi", "Forget server and Wi-Fi", "The panel forgets this server and the Wi-Fi, and opens its own setup network: it will be offline here until it is set up again. Go ahead?"],
  ];
  const msg = (t) => ($("#su-msg").textContent = t || "");
  const post = (path, body) => authApi(path, { method: "POST", body: JSON.stringify(body) });
  const visible = () => !$("#setup").classList.contains("hidden");

  async function refresh() {
    try {
      const [s, status] = await Promise.all([authApi("/api/setup"), api("/api/status")]);
      if (!s) return;
      st = s;
      render(status);
    } catch (e) { msg(e.message); }
  }

  function render(status) {
    const dev = status.device, rep = dev.reported || {};
    $("#su-panel").innerHTML = dev.connected
      ? `<span class="good">Connected</span>${rep.id ? ` · panel ${esc(rep.id)}` : ""}${dev.ip ? ` · ${esc(dev.ip)}` : ""}`
      : `<span class="dim">No panel connected.</span>`;
    const waiting = st.panels.filter((p) => p.waiting || p.result || p.connected);
    const items = waiting.map((p) => {
      const res = p.connected ? '<span class="good">Connected.</span>'
        : { pending: "Code sent, waiting for the panel…", "wrong code": '<span class="bad">Wrong code: check the panel and try again.</span>',
            paired: '<span class="good">Paired.</span>', sent: "Checking…" }[p.result] || "";
      const form = p.waiting && p.result !== "paired"
        ? `<form class="su-code" data-panel="${esc(p.id)}"><input inputmode="numeric" pattern="[0-9 ]*" maxlength="7" placeholder="Code" required><button class="btn" type="submit">Pair</button></form>`
        : "";
      const cmds = p.connected
        ? `<span class="su-cmds">${COMMANDS.map(([c, label]) => `<button class="btn" data-panel="${esc(p.id)}" data-cmd="${c}">${label}</button>`).join("")}</span>`
        : "";
      return `<li><span>${esc(p.name || p.id)} <span class="dim small">${esc(p.ip || "")}</span><br><span class="small">${res}</span></span>${form}${cmds}</li>`;
    });
    const list = $("#su-waiting");
    if (!list.contains(document.activeElement)) list.innerHTML = items.join("");   // never wipe a code being typed
    list.querySelectorAll("form").forEach((f) => (f.onsubmit = async (e) => {
      e.preventDefault();
      try { await post("/api/setup/pair", { panel: f.dataset.panel, code: f.querySelector("input").value }); f.querySelector("input").blur(); refresh(); }
      catch (err) { msg(err.message); }
    }));
    list.querySelectorAll("button[data-cmd]").forEach((b) => (b.onclick = async () => {
      const ask = COMMANDS.find(([c]) => c === b.dataset.cmd)[2];
      if (ask && !confirm(ask)) return;
      try { await post("/api/setup/command", { panel: b.dataset.panel, cmd: b.dataset.cmd }); msg("Sent: the panel acts on it within a few seconds."); b.blur(); }
      catch (err) { msg(err.message); }
    }));
    $("#su-help").open = !dev.connected && !waiting.length;

    const h = st.home;
    $("#su-home").innerHTML = h ? `${esc(h.name || "")} <span class="dim small">${h.lat}, ${h.lon} · ${esc(st.timezone || "UTC")}</span>` : '<span class="warn">Not set yet</span>';

    if (st.units) ["temp", "clock", "distance"].forEach((k) => { if (document.activeElement !== $("#su-u-" + k)) $("#su-u-" + k).value = st.units[k]; });
    if (!$("#su-night-times").contains(document.activeElement)) {
      $("#su-night").checked = !!st.schedule;
      $("#su-off").value = (st.schedule && st.schedule.off) || "00:00";
      $("#su-on").value = (st.schedule && st.schedule.on) || "07:00";
    }
    $("#su-night-times").classList.toggle("hidden", !$("#su-night").checked);

    // Key lists: FlightAware's, and a card for each weather source that has something to set here.
    const cards = $("#su-cards");
    if (!cards.contains(document.activeElement)) {
      cards.innerHTML = st.cards.map((c, i) => `<section class="card"><h2>${esc(c.title)}</h2><p class="dim small">${esc(c.note)}</p><ul class="su-keys" data-card="${i}"></ul></section>`).join("");
      st.cards.forEach((c, i) => fillKeys(cards.querySelector(`[data-card="${i}"]`), c.keys));
    }
    fillKeys($("#su-fa-keys"), st.keys.filter((k) => k.group === "flightaware"));
    if (st.phone_url && st.phone_url !== qrFor) drawQr(st.phone_url);
  }

  function fillKeys(list, keys) {
    if (list.contains(document.activeElement)) return;
    list.innerHTML = keys.map((k) => `<li><span>${esc(k.label)}</span> ${k.set ? '<span class="good small">set</span>' : '<span class="dim small">not set</span>'}
      <form data-name="${esc(k.name)}"><input type="password" autocomplete="off" placeholder="${k.set ? "Replace key" : "Paste key"}"><button class="btn ghost" type="submit">Save</button>${k.set ? '<button class="btn ghost" type="button" data-clear>Remove</button>' : ""}</form></li>`).join("");
    list.querySelectorAll("form").forEach((f) => {
      const send = async (value) => { try { await post("/api/setup/key", { name: f.dataset.name, value }); msg("Saved."); document.activeElement.blur(); refresh(); } catch (err) { msg(err.message); } };
      f.onsubmit = (e) => { e.preventDefault(); send(f.querySelector("input").value); };
      const clr = f.querySelector("[data-clear]");
      if (clr) clr.onclick = () => send("");
    });
  }

  async function drawQr(text) {
    const r = await authApi("/api/setup/qr?text=" + encodeURIComponent(text));
    if (!r) return;
    qrFor = text;
    const n = r.rows.length, quiet = 4, scale = 6, side = (n + 2 * quiet) * scale, c = $("#su-qr");
    c.width = c.height = side;
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, side, side);
    g.fillStyle = "#000";
    r.rows.forEach((row, y) => [...row].forEach((b, x) => { if (b === "1") g.fillRect((x + quiet) * scale, (y + quiet) * scale, scale, scale); }));
    $("#su-phone-url").textContent = text.replace(/#token=.*/, "");
  }

  // ---- location ----------------------------------------------------------------------------------------------------
  $("#su-place-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await authApi("/api/setup/places?q=" + encodeURIComponent($("#su-place").value));
      if (!r) return;
      $("#su-places").innerHTML = r.places.length ? r.places.map((p, i) => `<li data-i="${i}"><span>${esc(p.name)}</span><span class="dim small">${esc(p.timezone || "")}</span></li>`).join("")
        : '<li class="dim">Nothing found.</li>';
      $("#su-places").querySelectorAll("li[data-i]").forEach((li) => (li.onclick = async () => {
        const p = r.places[li.dataset.i];
        try {
          await post("/api/setup", { home: { lat: p.lat, lon: p.lon, name: p.name, country: p.country }, ...(p.timezone ? { timezone: p.timezone } : {}) });
          $("#su-places").innerHTML = ""; $("#su-place").value = ""; msg("Location saved."); refresh();
        } catch (err) { msg(err.message); }
      }));
    } catch (err) { msg(err.message); }
  };

  // ---- units -------------------------------------------------------------------------------------------------------
  ["temp", "clock", "distance"].forEach((k) => ($("#su-u-" + k).onchange = async () => {
    const units = { temp: $("#su-u-temp").value, clock: $("#su-u-clock").value, distance: $("#su-u-distance").value };
    try { await post("/api/setup", { units }); msg("Saved."); refresh(); } catch (err) { msg(err.message); }
  }));

  // ---- night -------------------------------------------------------------------------------------------------------
  $("#su-night").onchange = () => $("#su-night-times").classList.toggle("hidden", !$("#su-night").checked);
  $("#su-night-save").onclick = async () => {
    const schedule = $("#su-night").checked ? { off: $("#su-off").value, on: $("#su-on").value } : null;
    try { await post("/api/setup", { schedule }); msg("Saved."); refresh(); } catch (err) { msg(err.message); }
  };

  // Panels waiting to pair come and go. (Only once a token is stored: the timer must not keep asking for one.)
  setInterval(() => { if (visible() && PixelbricksUI.store.get("token", "")) refresh(); }, 3000);
  PixelbricksUI.tab("setup", { show: refresh });
})();
