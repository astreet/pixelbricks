"use strict";
// The hello tab: shows the counter and bumps it. PixelbricksUI (app.js) gives each plugin its show hook and the shell's helpers.
(() => {
  const { $, api, store, askToken } = PixelbricksUI;

  async function show() {
    try { $("#hello-count").textContent = (await api("/api/hello")).count; }
    catch (e) { $("#hello-msg").textContent = "Server unreachable."; }
  }

  // Changing things needs the API token: ask once, keep it on this device, ask again if the server rejects it.
  async function tap() {
    for (let attempt = 0; attempt < 2; attempt++) {
      let token = store.get("token", "");
      if (!token) { token = await askToken(); if (!token) return; store.set("token", token); }
      const r = await fetch("/api/hello", { method: "POST", headers: { Authorization: "Bearer " + token } });
      if (r.status === 401) { store.set("token", ""); continue; }
      if (!r.ok) { $("#hello-msg").textContent = "Failed (" + r.status + ")"; return; }
      $("#hello-count").textContent = (await r.json()).count;
      $("#hello-msg").textContent = "Preview the hello app to see it on the panel.";
      return;
    }
  }

  $("#hello-tap").onclick = tap;
  PixelbricksUI.tab("hello", { show });
})();
