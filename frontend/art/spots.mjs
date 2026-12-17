// One illustration per page, from the same workshop as the machine.
import { bolt, bolts, c, card, dark, INK, light, PAL, r, scene, shield, stripes, vent } from "./iso.mjs";
const { marigold, teal, pink, blue, orange, cream, indigo, red, glass, night, grey } = PAL;
const shade = "#1b1238";
const motion = `.float{animation:float 3.4s ease-in-out infinite alternate}@keyframes float{to{transform:translateY(-9px)}}`;

/** Dhaal's head, the size of a desk lamp, for pages where it talks. */
function head(s, x, y, z, eyes = "open") {
  const { block, front, side, rod, ball } = s;
  rod("z", x, y, z, 22, 16, grey);
  block(x - 60, y - 46, z + 16, 120, 92, 86, marigold);
  const look = {
    open: `<g class="eyes" stroke="none"><rect x="28" y="32" width="14" height="23" rx="7" fill="${glass}"/><rect x="74" y="32" width="14" height="23" rx="7" fill="${glass}"/></g><path d="M50 53q8 6 16 0" fill="none" stroke="${glass}" stroke-width="3.2"/>`,
  }[eyes];
  front(x - 60, y + 46, z + 102, `${r(8, 16, 104, 52, 17, grey)}${r(13, 21, 94, 42, 13, night)}<path d="M25 28h20" stroke="#fff" stroke-width="2.6" opacity=".5"/>${look}${[34, 47, 60, 73, 86].map((u) => `<path d="M${u} 75v5" stroke-width="3"/>`).join("")}`);
  side(x + 60, y + 46, z + 102, `${bolt(10, 10)}${bolt(82, 10)}${bolt(10, 76)}${bolt(82, 76)}`);
  rod("x", x + 60, y, z + 62, 20, 12, teal, { cap: light(teal) });
  side(x + 72, y + 20, z + 82, `${c(20, 20, 11, teal)}${c(20, 20, 4.5, "#fff")}`);
  block(x - 66, y - 52, z + 102, 132, 104, 12, teal);
  rod("z", x - 34, y - 14, z + 114, 4, 32, grey); ball(x - 34, y - 14, z + 154, 10, red);
  front(x - 17, y + 52, z + 126, shield(17, 7, 0.52, red, `<path d="M-11 1l8 9 14-17" fill="none" stroke="#fff" stroke-width="7"/>`));
}
const blink = `.eyes{animation:blink 4.6s infinite;transform-box:fill-box;transform-origin:center}@keyframes blink{0%,94%,100%{transform:scaleY(1)}97%{transform:scaleY(.08)}}`;

/** Ask: Dhaal behind a counter, taking questions. */
export function ask() {
  const s = scene();
  const { block, front, side, top, floor, rod, raw, P, reach } = s;
  floor([[-130, -60], [150, -60], [150, 110], [-130, 110]], shade, 0.2);
  block(-110, -40, 0, 220, 96, 12, night, { plain: true });
  block(-104, -36, 12, 208, 88, 70, indigo);
  front(-104, 52, 82, `${r(12, 12, 184, 42, 8, dark(indigo, 0.35))}${[[blue, 44], [orange, 104], [pink, 164]].map(([k, u]) => `${c(u, 33, 13, k)}${shield(u, 32, 0.26, "#fff")}`).join("")}${stripes(0, 58, 208, 12, marigold, INK, "q1")}`);
  side(104, 52, 82, `${r(12, 14, 64, 34, 6, dark(indigo, 0.5))}${vent(20, 21, 48, 3, 8)}`);
  block(-114, -44, 82, 228, 104, 10, marigold);
  head(s, -26, -6, 92);
  top(48, -10, 92.5, `${r(0, 0, 52, 40, 5, "#fff")}<path d="M8 10h34M8 19h24M8 28h30" stroke-width="3.6"/>`);
  rod("z", 88, 44, 92, 8, 4, red); s.ball(88, 44, 100, 8, red);
  const [a, b] = P(60, -50, 214);
  reach(a, b, 16, 46, 84, 36);
  raw(`<g class="float"><g transform="translate(${a} ${b})" stroke="${INK}" stroke-width="2.6"><path d="M0 -34h66a14 14 0 0 1 14 14v22a14 14 0 0 1 -14 14h-40l-18 16 3 -16h-11a14 14 0 0 1 -14 -14v-22a14 14 0 0 1 14 -14z" fill="#fff"/><circle cx="14" cy="-9" r="4" fill="${INK}"/><circle cx="33" cy="-9" r="4" fill="${INK}"/><circle cx="52" cy="-9" r="4" fill="${INK}"/></g></g>`);
  return s.svg({ title: "Dhaal at the counter, answering a question", style: motion + blink, pad: 8 });
}

/** Catalog: a filing cabinet with one drawer open and a magnifying glass the size of a person. */
export function catalog() {
  const s = scene();
  const { block, front, side, top, floor, rod, raw, P, reach, person } = s;
  floor([[-90, -60], [90, -60], [90, 200], [-90, 190]], shade, 0.2);
  block(-84, -50, 0, 168, 106, 10, night, { plain: true });
  block(-80, -46, 10, 160, 98, 226, teal);
  const tags = [[blue, "#fff"], [orange, "#fff"], [pink, "#fff"], [marigold, "#fff"]];
  const drawer = (k, col) => `${r(8, k * 54 + 8, 144, 46, 6, light(teal, 0.25))}${r(50, k * 54 + 15, 60, 14, 3, "#fff")}<path d="M57 ${k * 54 + 22}h${[38, 26, 44, 32][k]}" stroke-width="3.4"/>${r(62, k * 54 + 36, 36, 8, 4, grey)}${c(24, k * 54 + 30, 7, col)}${c(136, k * 54 + 30, 7, col)}`;
  front(-80, 52, 236, tags.map(([k], i) => drawer(i, k)).join(""));
  side(80, 52, 236, `${r(12, 12, 74, 200, 8, dark(teal, 0.36))}${vent(22, 26, 54, 5)}${shield(49, 130, 0.8, marigold, `<path d="M-11 1l8 9 14-17" fill="none" stroke="${INK}" stroke-width="7"/>`)}`);
  block(-86, -52, 236, 172, 110, 10, light(teal, 0.2));
  top(-60, -36, 246.5, `${r(0, 0, 50, 64, 5, cream)}${r(8, 6, 50, 64, 5, "#fff")}<path d="M16 18h32M16 28h24M16 38h30M16 48h18" stroke-width="3.6"/>`);
  /* the open drawer */
  block(-72, 52, 72, 144, 96, 8, dark(teal));
  block(-72, 52, 80, 6, 96, 38, teal, { plain: true });
  for (const [i, k] of [pink, "#fff", blue, "#fff", orange, "#fff"].entries()) { block(-60, 58 + i * 13, 80, 120, 5, 46, k, { plain: true }); front(-60, 63 + i * 13, 126, `${r(i * 17 + 4, -8, 26, 10, 3, k)}`); }
  block(66, 52, 80, 6, 96, 38, teal, { plain: true });
  block(-76, 148, 70, 152, 9, 52, light(teal, 0.15));
  front(-76, 157, 122, `${r(42, 9, 68, 16, 3, "#fff")}<path d="M50 17h44" stroke-width="3.6"/>${r(58, 33, 36, 9, 4, grey)}${c(20, 26, 7, red)}${c(132, 26, 7, red)}`);
  /* magnifier */
  const [a, b] = P(118, 160, 120);
  reach(a, b, 60, 60, 60, 136);
  raw(`<g class="float"><g transform="translate(${a} ${b}) rotate(18)" stroke="${INK}" stroke-width="2.8"><path d="M-9 52h18v76a9 9 0 0 1 -18 0z" fill="${red}"/><path d="M-9 60h18v10h-18z" fill="${grey}"/><path d="M3 72v52a5 5 0 0 0 6 -4v-48z" fill="${dark(red)}" stroke="none"/><circle r="54" fill="${marigold}"/><circle r="41" fill="${glass}"/><g transform="rotate(-18)">${card(-30, -19, 60, 38, null)}<path d="M-12 10h24" stroke="${red}" stroke-width="9"/></g><path d="M-28 -20a35 35 0 0 1 16 -13" fill="none" stroke="#fff" stroke-width="6"/><circle r="41" fill="none"/></g></g>`);
  person(170, 40, { shirt: blue, hairStyle: "bun", pose: "hips", skin: "#8f5632", s: 1.2 });
  return s.svg({ title: "A filing cabinet with one drawer open under a giant magnifying glass", style: motion, pad: 8 });
}

/** Rules: a control desk with one lever for each badge. */
export function rules() {
  const s = scene();
  const { block, front, side, top, floor, rod, ball, person } = s;
  floor([[-140, -50], [150, -50], [150, 120], [-140, 120]], shade, 0.2);
  block(-130, -44, 0, 260, 120, 12, night, { plain: true });
  block(-124, -40, 12, 248, 112, 74, pink);
  front(-124, 72, 86, `${r(10, 10, 228, 40, 8, light(pink, 0.35))}${[blue, orange, pink].map((k, i) => `${r(20 + i * 74, 17, 60, 26, 5, night)}<path d="M${28 + i * 74} 30h${[44, 30, 16][i]}" stroke="${light(k, 0.2)}" stroke-width="7"/>`).join("")}${stripes(0, 58, 248, 16, marigold, INK, "r1")}`);
  side(124, 72, 86, `${r(12, 12, 88, 40, 6, dark(pink, 0.4))}${vent(22, 20, 68, 3)}${bolt(104, 66)}${bolt(8, 66)}`);
  top(-124, -40, 86.5, `${r(8, 8, 232, 96, 8, light(pink, 0.6))}${[0, 1, 2].map((i) => r(24 + i * 74, 18, 18, 62, 9, night)).join("")}${[0, 1, 2].map((i) => [0, 1, 2, 3].map((k) => `<path d="M${48 + i * 74} ${24 + k * 16}h8" stroke-width="3"/>`).join("")).join("")}${[0, 1, 2].map((i) => c(74 + i * 74, 86, 6, [teal, marigold, red][i])).join("")}`);
  [[blue, -14], [orange, 14], [PAL.pink, 34]].forEach(([k, off], i) => {
    const x = -91 + i * 74, y = 8 + off - 14;
    rod("z", x, y, 87, 9, 8, grey); rod("z", x, y, 95, 5, 44, "#ffffff"); ball(x, y, 148, 15, k === PAL.pink ? "#e0368a" : k);
  });
  block(-124, -60, 86, 248, 20, 96, indigo);
  front(-124, -40, 182, `${r(10, 10, 228, 64, 8, night)}${card(22, 20, 62, 42, null)}${card(93, 20, 62, 42, orange)}${card(164, 20, 62, 42, "#e0368a")}${[40, 84, 124, 164, 208].map((u) => c(u, 85, 4.6, marigold)).join("")}`);
  person(176, 70, { shirt: blue, hairStyle: "bun", pose: "point", flip: true, skin: "#8f5632", s: 1.25 });
  return s.svg({ title: "A control desk with one lever for each badge", style: motion, pad: 8 });
}

/** Access desk: a key under glass, a hammer on a chain and a clock. */
export function access() {
  const s = scene();
  const { block, front, side, floor, rod, raw, P, reach, person, poly, top } = s;
  floor([[-70, -70], [90, -70], [90, 120], [-70, 120]], shade, 0.2);
  block(-70, -70, 0, 140, 140, 14, night, { plain: true });
  block(-58, -58, 14, 116, 116, 84, red);
  front(-58, 58, 98, `${r(10, 10, 96, 40, 7, "#fff")}<circle cx="32" cy="30" r="13" fill="${cream}"/><path d="M32 22v8l6 4" fill="none" stroke-width="3.6"/><path d="M54 24h40M54 35h26" stroke-width="4"/>${stripes(0, 66, 116, 18, marigold, INK, "a1")}`);
  side(58, 58, 98, `${r(12, 12, 92, 48, 6, dark(red, 0.42))}${vent(24, 22, 68, 3)}${bolt(10, 74)}${bolt(106, 74)}`);
  block(-64, -64, 98, 128, 128, 12, indigo);
  /* what's inside the glass */
  rod("z", 0, 0, 110, 30, 8, marigold);
  const [a, b] = P(0, 0, 168);
  raw(`<g class="float"><g transform="translate(${a} ${b}) rotate(-24)" stroke="${INK}" stroke-width="2.8"><circle cx="-22" r="20" fill="${marigold}"/><circle cx="-22" r="8" fill="${cream}"/><path d="M-3 -6h52v12h-8v10h-10v-10h-7v13h-10v-13h-17z" fill="${marigold}"/></g></g>`);
  /* the glass */
  const Q = (x, y, z) => P(x, y, z);
  const pane = (pts, o) => poly(pts, glass, 2.4, `fill-opacity="${o}"`);
  pane([Q(-52, 52, 206), Q(52, 52, 206), Q(52, 52, 110), Q(-52, 52, 110)], 0.28);
  pane([Q(52, 52, 206), Q(52, -52, 206), Q(52, -52, 110), Q(52, 52, 110)], 0.4);
  pane([Q(-52, -52, 206), Q(52, -52, 206), Q(52, 52, 206), Q(-52, 52, 206)], 0.55);
  front(-52, 52, 206, `<path d="M12 70L50 14M24 78L58 28" stroke="#fff" stroke-width="5" opacity=".8"/>`);
  /* hammer on a chain */
  const [h, k] = P(74, 74, 120);
  reach(h, k, 10, 40, 70, 80);
  raw(`<path d="M${P(58, 58, 92).join(" ")}Q${h - 20} ${k + 60} ${h + 18} ${k + 22}" fill="none" stroke="${INK}" stroke-width="3" stroke-dasharray="1 6" stroke-linecap="round"/><g transform="translate(${h + 34} ${k - 6}) rotate(28)" stroke="${INK}" stroke-width="2.8"><path d="M-5 -6h10v64a5 5 0 0 1 -10 0z" fill="${marigold}"/><path d="M-22 -26h36l10 8v10l-10 6h-36z" fill="${grey}"/><path d="M-22 -26h10v24h-10z" fill="${red}"/></g>`);
  person(166, 20, { shirt: orange, pose: "hips", skin: "#b87546", s: 1.25 });
  top(-58, -58, 14, "");
  return s.svg({ title: "A key under glass, with a small hammer on a chain", style: motion, pad: 8 });
}

/** Diary: a ledger as big as a bed and a stamp to match. */
export function diary() {
  const s = scene();
  const { block, front, side, top, floor, rod, raw, person } = s;
  floor([[-150, -80], [150, -80], [150, 130], [-150, 130]], shade, 0.2);
  block(-140, -74, 0, 280, 180, 12, red);
  block(-132, -68, 12, 130, 168, 26, "#ffffff", { side: cream, front: cream });
  block(2, -68, 12, 130, 168, 26, "#ffffff", { side: cream, front: cream });
  front(-132, 100, 38, [6, 11, 16, 21].map((v) => `<path d="M2 ${v}h126M136 ${v}h126" stroke-width="1.2"/>`).join(""));
  side(132, 100, 38, [6, 11, 16, 21].map((v) => `<path d="M2 ${v}h164" stroke-width="1.2"/>`).join(""));
  const row = (x, v, w, k) => `${c(x + 10, v, 6, k)}<path d="M${x + 24} ${v - 3}h${w}M${x + 24} ${v + 6}h${w * 0.6}" stroke-width="3.4"/>`;
  top(-132, -68, 38.5, `${[[24, 70, blue], [54, 56, orange], [84, 74, pink], [114, 48, orange], [144, 66, blue]].map(([v, w, k]) => row(12, v, w, k)).join("")}${[[24, 60, pink], [54, 72, blue]].map(([v, w, k]) => row(146, v, w, k)).join("")}<g transform="rotate(-12 200 116)"><rect x="158" y="92" width="84" height="44" rx="7" fill="none" stroke="${red}" stroke-width="5"/><path d="M172 108h56M172 122h38" stroke="${red}" stroke-width="6"/></g>`);
  raw('<g class="stamp">');
  block(34, 6, 96, 84, 58, 16, indigo);
  block(40, 12, 112, 72, 46, 16, teal);
  rod("z", 76, 35, 128, 11, 34, marigold); s.ball(76, 35, 182, 21, marigold);
  raw("</g>");
  rod("y", -104, 116, 8, 8, 70, marigold, { r2: 8 }); rod("y", -104, 186, 8, 8, 18, cream, { r2: 1.5 });
  person(184, 36, { shirt: PAL.pink, hairStyle: "long", pose: "hold", skin: "#c98a5b", s: 1.25 });
  return s.svg({ title: "A giant ledger being stamped", pad: 8, style: `${motion}.stamp{animation:stamp 3.2s cubic-bezier(.5,0,.3,1) infinite}@keyframes stamp{0%,55%,100%{transform:translateY(0)}70%,78%{transform:translateY(38px)}}` });
}

/** Proof: the vault, shut. */
export function proof() {
  const s = scene();
  const { block, front, side, top, floor, rod, person, raw, P, reach } = s;
  floor([[-130, -80], [150, -80], [150, 110], [-130, 110]], shade, 0.2);
  block(-124, -74, 0, 248, 154, 14, night, { plain: true });
  block(-116, -68, 14, 232, 142, 206, blue);
  front(-116, 74, 220, `${r(10, 10, 212, 186, 14, light(blue, 0.22))}${bolts(10, 10, 212, 186, 13)}
    ${c(116, 103, 80, grey)}${c(116, 103, 68, light(grey, 0.45))}
    ${Array.from({ length: 12 }, (_, i) => bolt(+(116 + 74 * Math.cos(i * 0.5236)).toFixed(1), +(103 + 74 * Math.sin(i * 0.5236)).toFixed(1), 4)).join("")}
    ${c(116, 103, 50, marigold)}
    <g class="wheel">${[0, 60, 120].map((a) => `<path d="M116 61v84" stroke-width="15" transform="rotate(${a} 116 103)"/><path d="M116 61v84" stroke="${red}" stroke-width="9" transform="rotate(${a} 116 103)"/>`).join("")}${[0, 60, 120, 180, 240, 300].map((a) => `<g transform="rotate(${a} 116 103)">${c(116, 59, 8, red)}</g>`).join("")}</g>${c(116, 103, 17, night)}${shield(116, 102, 0.4, teal, `<path d="M-11 1l8 9 14-17" fill="none" stroke="#fff" stroke-width="7"/>`)}
    ${r(14, 60, 16, 26, 4, grey)}${r(14, 122, 16, 26, 4, grey)}`);
  side(116, 74, 220, `${r(14, 14, 114, 120, 10, dark(blue, 0.36))}${vent(28, 30, 86, 4, 10)}${c(48, 100, 15, "#fff")}<path d="M48 100l8 -8" stroke="${red}" stroke-width="3.6"/>${c(94, 100, 15, "#fff")}<path d="M94 100l-9 -6" stroke="${red}" stroke-width="3.6"/>${stripes(0, 172, 142, 20, marigold, INK, "p1")}`);
  block(-122, -74, 220, 244, 154, 12, indigo);
  const seal = (x, y, k) => top(x, y, 232.5, `<path d="M0 -24l7 8 10 -4 3 11 11 2 -4 10 8 8 -9 6 2 11 -11 1 -4 10 -10 -5 -9 7 -6 -9 -11 2 -1 -11 -10 -4 5 -10 -7 -9 10 -5 0 -11 11 1z" fill="${k}"/><circle r="11" fill="${light(k, 0.5)}"/><path d="M-5 0l4 5 7 -9" fill="none" stroke-width="3"/>`);
  seal(-62, -14, red); seal(4, 14, teal); seal(70, 40, marigold);
  rod("z", 92, -50, 232, 9, 16, red); raw(`<g class="alarm">`); s.ball(92, -50, 254, 12, red); raw("</g>");
  person(-166, 150, { shirt: "#fff", hairStyle: "cap", pose: "hips", skin: "#c98a5b", s: 1.2, chest: `<path d="M-10 -39h20M-10.500 -33h21M-10 -27h20" stroke="${INK}" stroke-width="3"/>`, front: `<path d="M-9 -60h18v4.500h-18z" fill="${INK}"/><circle cx="-3" cy="-58" r="1.500" fill="#fff"/><circle cx="4" cy="-58" r="1.500" fill="#fff"/>` });
  const [a, b] = P(-166, 150, 118);
  reach(a, b, 12, 36, 12, 10);
  raw(`<g stroke="${INK}" stroke-width="2.600" transform="translate(${a} ${b})"><path d="M-6 -30h12l-3 24h-6z" fill="${red}"/><circle cy="2" r="5" fill="${red}"/></g>`);
  return s.svg({ title: "A locked vault with unbroken seals, and a burglar out of ideas", pad: 8, style: `${motion}.wheel{transform-origin:116px 103px;animation:turn 7s ease-in-out infinite}@keyframes turn{0%,40%{transform:rotate(0)}60%,100%{transform:rotate(120deg)}}` });
}
