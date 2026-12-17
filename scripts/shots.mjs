// Drives headless Edge/Chrome over the DevTools protocol (no dependencies, Node 22+).
//   node scripts/shots.mjs docs/screenshots/after scripts/shots.after.json
// The plan file is a list of { name, hash, width, height, role, js, wait }. Prints console errors and fails on any.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [outDir, planFile] = process.argv.slice(2);
const AUDIT = readFileSync(new URL("audit.js", import.meta.url), "utf8");
const BASE =process.env.KAVACH_URL || "http://127.0.0.1:8765";
const BROWSER = process.env.BROWSER_PATH || [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome", "/usr/bin/chromium",
].find(existsSync);
if (!BROWSER) throw new Error("No browser found: set BROWSER_PATH");
mkdirSync(outDir, { recursive: true });

const port = 9300 + Math.floor(Math.random() * 600);      // two runs at once must not share a browser
const proc = spawn(BROWSER, ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run", "--hide-scrollbars",
  "--force-device-scale-factor=1", `--user-data-dir=${mkdtempSync(join(tmpdir(), "kavach-shots-"))}`, "about:blank"],
  { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function target() {
  for (let i = 0; i < 60; i++) {
    try {
      const t = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((x) => x.type === "page");
      if (t) return t.webSocketDebuggerUrl;
    } catch { /* not up yet */ }
    await sleep(250);
  }
  throw new Error("Browser did not start");
}

const ws = new WebSocket(await target());
await new Promise((r) => (ws.onopen = r));
let id = 0;
const waiting = new Map();
const problems = [];
ws.onmessage = (m) => {
  const d = JSON.parse(m.data);
  if (d.id) { waiting.get(d.id)?.(d); waiting.delete(d.id); return; }
  if (d.method === "Runtime.exceptionThrown") problems.push(d.params.exceptionDetails.exception?.description ?? d.params.exceptionDetails.text);
  if (d.method === "Runtime.consoleAPICalled" && d.params.type === "error") problems.push(d.params.args.map((a) => a.value ?? a.description).join(" "));
};
const send = (method, params = {}) => new Promise((r) => { waiting.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const run = async (js) => {
  const r = await send("Runtime.evaluate", { expression: `(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));const $=s=>document.querySelector(s);const $$=s=>[...document.querySelectorAll(s)];const btn=t=>$$('button,a').find(b=>b.textContent.includes(t));${js}})()`, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) problems.push("plan js: " + (r.result.exceptionDetails.exception?.description ?? "").slice(0, 300));
  return r.result?.result?.value;
};
await send("Page.enable");
await send("Runtime.enable");

const users = { Admin: "admin_anita", Support: "support_ravi", Analyst: "analyst_kavya" };
for (const s of JSON.parse(readFileSync(planFile, "utf8"))) {
  await send("Emulation.setDeviceMetricsOverride", { width: s.width ?? 1440, height: s.height ?? 900, deviceScaleFactor: 1, mobile: (s.width ?? 1440) < 600 });
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: s.reduced ? "reduce" : "no-preference" }] });
  await send("Page.navigate", { url: BASE + "/" });
  await sleep(900);
  if (s.role) {
    await run(`const u=${JSON.stringify(users[s.role])};localStorage.clear();const r=await (await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u})})).json();localStorage.setItem('kavach.tokens',JSON.stringify({[u]:r.token}));localStorage.setItem('kavach.user',u);${s.storage ? `Object.entries(${JSON.stringify(s.storage)}).forEach(([k,v])=>localStorage.setItem(k,v));` : ""}`);
  } else await run("localStorage.clear();");
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: `${BASE}/${s.hash ?? ""}` });
  await sleep(1600);
  const value = s.js ? await run(s.js.replace("AUDIT", () => AUDIT)) : undefined;
  await sleep(s.wait ?? 600);
  const { result } = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!s.full });
  writeFileSync(join(outDir, `${s.name}.png`), Buffer.from(result.data, "base64"));
  const overflow = await run("return document.documentElement.scrollWidth-innerWidth");
  console.log(s.name, value === undefined ? "" : JSON.stringify(value), overflow > 0 ? `HORIZONTAL OVERFLOW ${overflow}px` : "");
}
ws.close();
proc.kill();
if (problems.length) { console.log("\nConsole problems:\n" + [...new Set(problems)].join("\n")); process.exitCode = 1; }
else console.log("\nNo console errors.");
