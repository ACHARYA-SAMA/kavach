// Look at one illustration: node scripts/peek.mjs frontend/src/art/machine.svg out.png 1200 900 "#ff9ccb"
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [file, out, w = "1200", h = "900", bg = "#ff9ccb"] = process.argv.slice(2);
const dir = mkdtempSync(join(tmpdir(), "peek-"));
const page = join(dir, "p.html");
writeFileSync(page, `<body style="margin:0;background:${bg}"><div style="width:${w}px;height:${h}px;display:grid;place-items:center">${readFileSync(file, "utf8").replace("<svg ", `<svg style="max-width:96%;max-height:96%;width:100%;height:100%" `)}</div>`);
const browser = ["C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome"].find(existsSync);
spawnSync(browser, ["--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars", `--user-data-dir=${dir}/u`, `--window-size=${w},${h}`, `--screenshot=${resolve(out)}`, pathToFileURL(page).href], { stdio: "ignore", timeout: 30000 });
