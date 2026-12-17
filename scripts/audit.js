// Runs inside the page (scripts/shots.mjs replaces AUDIT with this). Returns accessibility problems as short strings.
const lum = (c) => { const f = (v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
const parse = (s) => { const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true }); c.fillStyle = s; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data]; };
const behind = (el) => { for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c[3] > 250) return c; if (e.classList.contains("bar")) return [28, 35, 80, 255]; } return [251, 252, 254, 255]; };
const out = new Set();
const seen = (e) => e.checkVisibility() && e.getClientRects().length && !e.closest(".sr-only");
const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
while (walk.nextNode()) {
  const el = walk.currentNode.parentElement;
  if (!walk.currentNode.data.trim() || !el || !seen(el) || el.closest("svg, :disabled, option")) continue;
  const st = getComputedStyle(el), size = parseFloat(st.fontSize);
  const a = lum(parse(st.color)), b = lum(behind(el));
  const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  const large = size >= 24 || (size >= 18.6 && +st.fontWeight >= 700);
  const outlined = parseFloat(st.webkitTextStrokeWidth) > 2;      // read through its ink outline, not its fill
  if (!outlined && ratio < (large ? 3 : 4.5)) out.add(`contrast ${ratio.toFixed(2)} on "${walk.currentNode.data.trim().slice(0, 28)}" .${el.className}`);
  if (size < 12) out.add(`tiny text ${size}px "${walk.currentNode.data.trim().slice(0, 28)}"`);
}
for (const e of document.querySelectorAll("button, a[href], select, input, textarea, [role=button]")) {
  if (!seen(e)) continue;
  const name = e.getAttribute("aria-label") || e.labels?.[0]?.textContent || e.textContent || e.title;
  if (!name.trim()) out.add(`no name: ${e.outerHTML.slice(0, 80)}`);
  const r = e.getBoundingClientRect();
  if (r.height < 24 && !e.closest("p, .cm-editor")) out.add(`small target ${Math.round(r.height)}px: ${name.trim().slice(0, 30)}`);
}
const heads = [...document.querySelectorAll("h1,h2,h3")].filter(seen).map((h) => +h.tagName[1]);
if (heads.filter((h) => h === 1).length !== 1) out.add(`${heads.filter((h) => h === 1).length} h1 headings`);
heads.forEach((h, i) => { if (i && h > heads[i - 1] + 1) out.add(`heading jumps from h${heads[i - 1]} to h${h}`); });
for (const i of document.querySelectorAll("[id]")) if (document.querySelectorAll(`[id="${CSS.escape(i.id)}"]`).length > 1) out.add(`duplicate id ${i.id}`);
return [...out];
