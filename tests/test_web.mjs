// Headless test for docs/index.html: loads the inline script with a DOM stub,
// clicks demo -> process -> verify -> download, and probes DSP hostile inputs.
// Run: node tests/test_web.mjs   (exit 1 on any failure)
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../docs/index.html", import.meta.url), "utf8");
const m = html.match(/<script>([\s\S]*)<\/script>/);
if (!m) { console.error("FAIL no inline script"); process.exit(1); }

let failures = 0;
const check = (name, ok, detail = "") => {
  console.log((ok ? "PASS " : "FAIL ") + name + (detail ? " (" + detail + ")" : ""));
  if (!ok) failures++;
};

// --- DOM stub ---
function makeEl(id) {
  return {
    id, children: [], style: {}, className: "", textContent: "", value: id === "gain" ? "-0.25" : id === "drive" ? "1.25" : "",
    disabled: false, hidden: false, files: [], scrollTop: 0, scrollHeight: 0, href: "", download: "",
    _handlers: {},
    addEventListener(ev, fn) { this._handlers[ev] = fn; },
    appendChild(c) { this.children.push(c); return c; },
    remove() {}, click() { if (this._handlers.click) return this._handlers.click(); },
  };
}
const els = {};
const documentStub = {
  getElementById: id => (els[id] ??= makeEl(id)),
  createElement: () => makeEl("created"),
  body: makeEl("body"),
};
class FakeBuffer {
  constructor(ch, n, sr) { this.numberOfChannels = ch; this.length = n; this.sampleRate = sr; this.duration = n / sr; this.data = Array.from({ length: ch }, () => new Float32Array(n)); }
  getChannelData(c) { return this.data[c]; }
  copyToChannel(src, c) { this.data[c].set(src); }
}
class FakeCtx {
  constructor() { this.destination = {}; }
  createBuffer(ch, n, sr) { return new FakeBuffer(ch, n, sr); }
  createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
  async decodeAudioData() { throw new Error("stub"); }
  resume() {}
}
const sandbox = {
  document: documentStub, console, setTimeout, BigInt, Math, Number, Float32Array, ArrayBuffer, DataView, Blob,
  URL: { createObjectURL: () => "blob:stub", revokeObjectURL() {} },
  window: { AudioContext: FakeCtx, addEventListener() {} },
};
sandbox.window.window = sandbox.window;
vm.createContext(sandbox);
const src = m[1] + "\n;globalThis.__api={Channel,DCBlocker,RBJ,ADAA,Loudness,encodeWav16,sanitize,dbAmp,makeRng};";
vm.runInContext(src, sandbox);
const api = sandbox.__api;
check("script loads headless", !!api);

// --- UI flow: demo -> process -> verify -> download ---
await els.demo._handlers.click();
check("demo loads source", els.process.disabled === false, els.srcInfo.textContent);
await els.process._handlers.click();
check("process enables download+play", els.download.disabled === false && els.playOut.disabled === false);
check("output peak meter set", /dBFS/.test(els.mOut.textContent), els.mOut.textContent);
check("clipped count numeric", /^\d+$/.test(els.mClip.textContent), els.mClip.textContent);
els.verify._handlers.click();
check("verify meter all PASS", /^\d+\/\d+ PASS$/.test(els.verifyResult.textContent) &&
  els.verifyResult.textContent.split("/")[0] === els.verifyResult.textContent.split("/")[1].split(" ")[0],
  els.verifyResult.textContent);
els.download._handlers.click();
const logText = els.log.children.map(c => c.textContent).join("\n");
check("error log records flow, no ERROR", logText.includes("Processed") && !logText.includes("ERROR"));

// --- DSP hostile / third-pass probes ---
{
  const e = new api.Channel(48000, 0.971627, 1.25);
  let ok = true;
  for (const x of [NaN, Infinity, -Infinity, 1e308, -1e308, 0, 1, -1, 5e-324, 8, -8])
    for (let i = 0; i < 100; i++) { const y = e.process(x); if (!Number.isFinite(y) || Math.abs(y) > 1) ok = false; }
  // recovery after hostile burst
  let peak = 0;
  for (let i = 0; i < 48000; i++) peak = Math.max(peak, Math.abs(e.process(0.5 * Math.sin(2 * Math.PI * 997 * i / 48000))));
  check("hostile inputs finite/bounded + recovery", ok && peak > 0.05, "recovery peak " + peak.toFixed(3));
}
{
  // WAV encode: header + size + deterministic
  const ch = [new Float32Array(4800).map((_, i) => 0.5 * Math.sin(i / 10))];
  const a = Buffer.from(await api.encodeWav16(ch, 48000).arrayBuffer());
  const b = Buffer.from(await api.encodeWav16(ch, 48000).arrayBuffer());
  check("WAV header RIFF/WAVE", a.toString("ascii", 0, 4) === "RIFF" && a.toString("ascii", 8, 12) === "WAVE");
  check("WAV size exact", a.length === 44 + 4800 * 2, String(a.length));
  check("WAV deterministic (seeded TPDF)", a.equals(b));
}
{
  // Long-run stability: 10 s full-scale noise-ish, finite + bounded
  const e = new api.Channel(48000, 2, 4); let ok = true, s = 12345;
  for (let i = 0; i < 480000; i++) { s = (s * 1103515245 + 12345) & 0x7fffffff; const y = e.process(s / 0x40000000 - 1); if (!Number.isFinite(y) || Math.abs(y) > 1) { ok = false; break; } }
  check("10s full-scale drive4 gain+6dB bounded", ok, "clipped " + e.clipped);
}
check("no QLEEBO references", !/qleebo/i.test(html.replace(/qleebo\.github\.io|Qleebo\/Flowdawtest/g, "")));
check("honest labels present", html.includes("not</b> a true-peak limiter") && html.includes("No-op in this build"));

{
  // Bad file decode lands in error log, does not throw
  const before = els.log.children.length;
  await els.file._handlers.change({ target: { files: [{ name: "bad.wav", arrayBuffer: async () => new ArrayBuffer(8) }], value: "x" } });
  const txt = els.log.children.slice(before).map(c => c.textContent).join("\n");
  check("bad file error logged", txt.includes("ERROR decoding bad.wav"), txt);
}
{
  // Cancel mid-process: no partial output enabled
  await els.demo._handlers.click();
  const p = els.process._handlers.click();
  els.cancel._handlers.click();
  await p;
  check("cancel leaves download disabled", els.download.disabled === true);
}

console.log(failures ? `TOTAL FAILs=${failures}` : "TOTAL FAILs=0");
process.exit(failures ? 1 : 0);
