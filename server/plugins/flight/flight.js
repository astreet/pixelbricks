"use strict";
// The flight app's controls, under the preview while that app is chosen (preview.html): follow a flight, or stop.
(() => {
  const { $, api, authApi } = PixelbricksUI;
  const msg = (t) => ($("#fl-msg").textContent = t);

  function show(d) {
    if (!d) return;
    if (!d.key) return msg("Tracking needs a FlightAware key: add one on the Setup tab.");
    const spent = d.usage ? ` · FlightAware $${d.usage.usd.toFixed(2)} of $${d.usage.cap.toFixed(2)} this month` : "";
    msg(d.tracking ? `Tracking ${d.tracking} (${d.route}), ${d.status || "status unknown"}${spent}` : "No flight tracked.");
  }
  async function call(method, body) {
    try { return await authApi("/api/flight", { method, body: body ? JSON.stringify(body) : undefined }); }
    catch (e) { msg(e.message); return null; }
  }
  PixelbricksUI.onApp(async (app) => {
    const on = app === "flight";
    $("#fl").classList.toggle("hidden", !on);
    $("#fl-msg").classList.toggle("hidden", !on);
    $("#fl-credit").classList.toggle("hidden", !on);   // the data sources ask for credit
    if (on) show(await api("/api/flight").catch(() => null));
  });
  $("#fl").onsubmit = async (e) => {
    e.preventDefault();
    const ident = $("#fl-ident").value.trim();
    if (!ident) return;
    msg(`Looking up ${ident.toUpperCase()}…`);
    const d = await call("POST", { ident });
    if (d) { show(d); $("#fl-ident").value = ""; }
  };
  $("#fl-stop").onclick = async () => show(await call("DELETE"));
})();
