// Parity check: node sim/test_wasm.js scene.json tick out.raw  -> RGB565 pixels from the wasm build (tick = frames at 30 fps, like sim.cpp)
const fs = require("fs"), path = require("path");
require(path.join(__dirname, "../server/web/sim/pixelbricks.js"))().then((M) => {
  const load = M.cwrap("ws_load", "number", ["string", "number"]), render = M.cwrap("ws_render", "number", ["number"]),
        pixels = M.cwrap("ws_pixels", "number", []), missing = M.cwrap("ws_missing", "string", []),
        insert = M.cwrap("ws_insert", "number", ["number", "number", "number", "number"]);
  const [scenePath, tick, out] = process.argv.slice(2);
  if (!load(fs.readFileSync(scenePath, "utf8"), 0)) { console.error("load failed"); process.exit(1); }
  for (const l of missing().split("\n").filter(Boolean)) {
    const [id, hash] = l.split("\t"), f = path.join(__dirname, "../assets/lwi", id + ".lwi");
    if (!fs.existsSync(f)) continue;
    const b = fs.readFileSync(f), p = M._malloc(b.length), s = M._malloc(64);
    M.HEAPU8.set(b, p); M.stringToUTF8(id, s, 64); insert(s, Number(hash), p, b.length);
  }
  render(Math.floor(Number(tick) * 1000 / 30));
  fs.writeFileSync(out, Buffer.from(new Uint8Array(M.HEAPU16.buffer, pixels(), 128 * 64 * 2)));
});
