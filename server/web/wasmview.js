// The preview canvas: the panel's own renderer (C++ compiled to WebAssembly, see sim/build-wasm.sh) drawing scenes live.
// window.wasmView.load(sceneJson) swaps the scene; the canvas repaints every animation frame while the preview is showing.
// If the wasm file cannot load, `ready` stays false and the page keeps using the server-rendered PNG.
"use strict";
window.wasmView = (() => {
  const v = { ready: false, canvas: null, active: () => true };
  let M, api, ctx, img;
  const now = () => (performance.now() | 0) >>> 0;

  let fetching = false;
  async function fetchMissing() {
    if (fetching) return;
    fetching = true;
    try {
      const want = api.missing().split("\n").filter(Boolean);
      await Promise.all(want.map(async (l) => {
        const [id, hash] = l.split("\t");
        try {
          const r = await fetch(`/asset/${id}?h=${Number(hash).toString(16)}`);
          if (!r.ok) return;
          const b = new Uint8Array(await r.arrayBuffer()), p = M._malloc(b.length), s = M._malloc(id.length * 4 + 1);
          M.HEAPU8.set(b, p); M.stringToUTF8(id, s, id.length * 4 + 1);
          api.insert(s, Number(hash), p, b.length);
          M._free(p); M._free(s);
        } catch (e) { /* tried again below */ }
      }));
      if (want.length) api.invalidate();
    } finally { fetching = false; }
  }

  // Each LED is a round dot with a dark gap, like the panel: the 128x64 picture is scaled up with no smoothing and a mask with
  // a round hole per pixel is laid over it. Unlit LEDs show a faint grey, as in the server's PNG.
  const SCALE = 6;
  let small, sctx, mask;
  function makeMask() {
    mask = document.createElement("canvas"); mask.width = 128 * SCALE; mask.height = 64 * SCALE;
    const m = mask.getContext("2d");
    m.fillStyle = "#050505"; m.fillRect(0, 0, mask.width, mask.height);
    m.globalCompositeOperation = "destination-out";
    m.beginPath();
    for (let y = 0; y < 64; y++) for (let x = 0; x < 128; x++) { m.moveTo((x + 0.5) * SCALE + 2.6, (y + 0.5) * SCALE); m.arc((x + 0.5) * SCALE, (y + 0.5) * SCALE, 2.6, 0, 6.2832); }
    m.fill();
  }
  // Panel levels: what the LEDs actually show for each RGB565 field value. The driver (esp-hub75) puts the 8-bit value through a
  // CIE 1931 curve and plays it as 8 bit-planes, but at ~144 Hz the three shortest planes last the same time, so the light comes in
  // 35 steps (1/34 of full each). Anything that converts images for the panel should use the same model. The result is shown as
  // perceived lightness, so an ideal panel would look unchanged and the steps in the darks stand out.
  const DEPTH = 8, LSB_STEPS = 3;
  const cie = (u) => { const L = u / 255 * 100; return L <= 8 ? L / 902.3 : ((L + 16) / 116) ** 3; };
  const weight = (code) => { let w = 0; for (let b = 0; b < DEPTH; b++) if (code & (1 << b)) w += b < LSB_STEPS ? 1 : 1 << (b - LSB_STEPS); return w; };
  const levelTable = (bits) => {
    const top = (1 << DEPTH) - 1, full = weight(top), byInput = [];
    let prev = 0;
    for (let u = 0; u < 256; u++) {          // the driver's table, raised where needed so the played weight never decreases
      let code = Math.round(cie(u) * top);
      while (code <= top && weight(code) < prev) code++;
      code = Math.min(code, top); prev = weight(code); byInput.push(prev / full);
    }
    const t = new Float32Array(1 << bits);
    for (let f = 0; f < t.length; f++) {
      const light = byInput[(f << (8 - bits)) | (f >> (2 * bits - 8))];
      t[f] = (light <= 0.008856 ? 903.3 * light : 116 * Math.cbrt(light) - 16) / 100 * 255;
    }
    return t;
  };
  const T5 = levelTable(5), T6 = levelTable(6);
  v.levels = true;

  function paint() {
    const px = new Uint16Array(M.HEAPU16.buffer, api.pixels(), 128 * 64), d = img.data;
    for (let i = 0; i < px.length; i++) {
      const c = px[i], o = i * 4;
      const r = v.levels ? T5[(c >> 11) & 31] : ((c >> 11) & 31) * 255 / 31, g = v.levels ? T6[(c >> 5) & 63] : ((c >> 5) & 63) * 255 / 63, b = v.levels ? T5[c & 31] : (c & 31) * 255 / 31;
      d[o] = r || 20; d[o + 1] = g || 20; d[o + 2] = b || 20; d[o + 3] = 255;
    }
    sctx.putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(small, 0, 0, 128 * SCALE, 64 * SCALE);
    ctx.drawImage(mask, 0, 0);
  }

  function loop() {
    if (v.active() && !document.hidden && api.render(now())) paint();
    requestAnimationFrame(loop);
  }

  // Returns true if the scene was accepted.
  v.load = (text) => {
    if (!v.ready) return false;
    const ok = !!api.load(text, now());
    if (ok) { fetchMissing(); paint(); }
    return ok;
  };
  v.repaint = () => { if (v.ready) paint(); };
  v.error = () => (v.ready ? api.error() : "wasm not loaded");

  v.init = async (canvas, active) => {
    try {
      await new Promise((res, rej) => { const s = document.createElement("script"); s.src = "/sim/pixelbricks.js"; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
      M = await window.Pixelbricks();
      api = {
        load: M.cwrap("ws_load", "number", ["string", "number"]), error: M.cwrap("ws_error", "string", []),
        render: M.cwrap("ws_render", "number", ["number"]), pixels: M.cwrap("ws_pixels", "number", []),
        invalidate: M.cwrap("ws_invalidate", null, []), missing: M.cwrap("ws_missing", "string", []), insert: M.cwrap("ws_insert", "number", ["number", "number", "number", "number"]),
      };
      v.canvas = canvas; canvas.width = 128 * SCALE; canvas.height = 64 * SCALE; ctx = canvas.getContext("2d");
      small = document.createElement("canvas"); small.width = 128; small.height = 64; sctx = small.getContext("2d");
      img = sctx.createImageData(128, 64); makeMask();
      if (active) v.active = active;
      v.ready = true;
      setInterval(() => { if (v.active() && !document.hidden) fetchMissing(); }, 500);
      requestAnimationFrame(loop);
    } catch (e) { v.ready = false; }
    return v.ready;
  };
  return v;
})();
