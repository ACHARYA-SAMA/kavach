// node art/build.mjs : draws every illustration into src/art/*.svg
import { mkdirSync, writeFileSync } from "node:fs";
import { machine } from "./machine.mjs";
import * as spots from "./spots.mjs";

const out = new URL("../src/art/", import.meta.url);
mkdirSync(out, { recursive: true });
const art = { machine, ...spots };
for (const [name, draw] of Object.entries(art)) {
  const svg = draw();
  writeFileSync(new URL(`${name}.svg`, out), svg);
  console.log(`${name}.svg ${(svg.length / 1024).toFixed(0)} kB, ${(svg.match(/<(path|circle|rect|ellipse)/g) ?? []).length} shapes`);
}
