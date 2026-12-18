// Runs the Postman collection without Postman, so CI can keep it honest: node scripts/run_postman.mjs [baseUrl] [database]
// Understands only what our own collection uses.
import { readFileSync } from "node:fs";
import { mint, secret, STAFF } from "./session.mjs";

const c = JSON.parse(readFileSync(new URL("../frontend/public/kavach.postman_collection.json", import.meta.url), "utf8"));
const vars = Object.fromEntries(c.variable.map((v) => [v.key, v.value]));
if (process.argv[2]) vars.base = process.argv[2];
if (process.argv[3]) vars.database = process.argv[3];
const fill = (s) => s.replace(/\{\{(\w+)\}\}/g, (_, k) => vars[k]);
let failed = 0, passed = 0;
// The sign-in folder needs codes off Arman's phone. Without them, a script makes sessions with the server's secret and
// skips that folder; everything after it runs as normal.
const byScript = !vars.admin && secret();
if (byScript) for (const [k, u] of [["admin", STAFF.Admin], ["support", STAFF.Support], ["analyst", STAFF.Analyst]]) vars[k] = mint(u);

const want = (x) => {
  const ok = (cond, what) => { if (!cond) throw new Error(`${JSON.stringify(x)?.slice(0, 120)} ${what}`); };
  const type = Array.isArray(x) ? "array" : typeof x;
  return { to: {
    eql: (y) => ok(JSON.stringify(x) === JSON.stringify(y), `is not ${JSON.stringify(y)}`), match: (r) => ok(r.test(x), `does not match ${r}`),
    include: (y) => ok(x.includes(y), `does not include ${y}`),
    be: { a: (t) => ok(type === t, `is not a ${t}`), above: (n) => ok(x > n, `is not above ${n}`), oneOf: (ys) => ok(ys.includes(x), `is not one of ${ys}`) },
    have: { members: (ys) => ok(x.length === ys.length && ys.every((y) => x.includes(y)), `is not ${ys}`) },
  } };
};

for (const folder of c.item) {
  console.log(folder.name);
  if (byScript && folder.name.includes("(by hand)")) { console.log("  skipped: sessions made by the script"); continue; }
  for (const it of folder.item) {
    const r = it.request;
    const res = await fetch(fill(r.url), { method: r.method, headers: Object.fromEntries(r.header.map((h) => [h.key, fill(h.value)])), body: r.body && fill(r.body.raw) });
    const text = await res.text();
    const lines = [];
    const pm = {
      response: { code: res.status, text: () => text, json: () => JSON.parse(text), to: { have: { status: (s) => { if (res.status !== s) throw new Error(`got ${res.status}: ${text.slice(0, 160)}`); } } } },
      collectionVariables: { set: (k, v) => { vars[k] = String(v); } }, expect: want,
      test: (name, f) => { try { f(); passed++; } catch (e) { failed++; lines.push(`    FAILED ${name}: ${e.message}`); } },
    };
    try { new Function("pm", it.event[0].script.exec.join("\n"))(pm); } catch (e) { failed++; lines.push(`    FAILED script: ${e.message}`); }
    console.log(`  ${lines.length ? "x" : "ok"} ${it.name}`);
    lines.forEach((l) => console.log(l));
  }
}
console.log(`\n${passed} checks passed, ${failed} failed`);
process.exitCode = failed ? 1 : 0;
