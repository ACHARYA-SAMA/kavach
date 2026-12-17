// The Masking Machine: Dhaal, a giant shield-robot. Cards ride a belt into its chest, a huge marker paints over what
// shouldn't be seen, and three pipes carry three versions out, one for each badge.
import { bolt, bolts, c, card, dark, INK, light, PAL, r, scene, shield, stripes, vent } from "./iso.mjs";

export function machine() {
  const s = scene();
  const { P, reach, block, front, side, top, rod, ball, floor, line, person, raw } = s;
  const { marigold, teal, pink, blue, orange, cream, indigo, red, glass, night, grey } = PAL;
  const shade = "#1b1238";

  /* shadows on the floor */
  floor([[-120, -76], [130, -76], [490, -76], [490, 84], [160, 84], [160, 100], [-60, 110], [-120, 90]], shade, 0.2);
  floor([[-62, 110], [66, 110], [66, 372], [-62, 372]], shade, 0.2);
  floor([[95, 120], [250, 120], [250, 245], [95, 245]], shade, 0.2);

  /* ---------------- the three pipes out of its side */
  const pipes = [[-58, blue], [0, orange], [58, pink]];
  const leave = (y, col, i) => {
    const down = 190 + i * 18;
    rod("z", down, y, 16, 13, 176, col, { cap: light(col) });
    ball(down, y, 16, 15, col);
    rod("x", 112, y, 192, 13, down - 112, col);
    ball(down, y, 192, 16, col);
    rod("x", 112, y, 192, 18, 10, grey);
  };
  const run = (y, col, i) => {
    const from = 190 + i * 18;
    rod("x", from + 8, y, 16, 13, 150 - i * 18, col);
    rod("x", 330, y, 16, 18, 12, grey);
    rod("x", 342, y, 16, 13, 62, col);
    rod("x", 404, y, 16, 14, 26, col, { r2: 24, bore: 0.78, boreFill: night });
  };

  /* ---------------- raised arm, behind the body: stop */
  rod("x", -152, 0, 300, 30, 40, teal);
  block(-176, -22, 300, 44, 44, 84, marigold);
  front(-176, 22, 384, `${vent(10, 14, 24, 3)}${bolt(22, 70)}`);
  rod("z", -154, 0, 384, 19, 14, grey);
  const palm = (x, w, z, h) => block(x, -12, z, w, 24, h, pink);
  palm(-196, 14, 420, 30);
  block(-184, -14, 398, 62, 28, 46, pink);
  front(-184, 14, 444, c(31, 24, 14, light(pink, 0.5)) + `<path d="M25 18l12 12M37 18l-12 12" stroke-width="4"/>`);
  palm(-182, 16, 444, 34); palm(-162, 16, 444, 40); palm(-142, 16, 444, 34);

  /* ---------------- legs */
  const leg = (x) => {
    block(x - 42, -58, 0, 84, 122, 10, night, { plain: true });
    block(x - 38, -54, 10, 76, 114, 30, teal);
    front(x - 38, 60, 40, `${r(10, 7, 56, 15, 5, light(teal, 0.5))}${[20, 32, 44, 56].map((u) => `<path d="M${u} 8v13"/>`).join("")}`);
    side(x + 38, 60, 40, `${bolt(14, 15)}${bolt(100, 15)}${r(30, 8, 54, 14, 4, dark(teal, 0.5))}`);
    block(x - 26, -32, 40, 52, 60, 18, pink);
    rod("z", x, 0, 58, 19, 34, grey);
    rod("z", x, 0, 66, 25, 8, marigold); rod("z", x, 0, 80, 25, 8, marigold);
    rod("x", x - 32, 0, 106, 22, 64, pink, { cap: light(pink, 0.5) });
    side(x + 32, 22, 128, `${c(22, 22, 12, light(pink, 0.2))}${bolt(22, 22, 5)}`);
  };
  leg(-62);
  leg(62);
  pipes.slice(0, 1).forEach(([y, col], i) => { leave(y, col, 2 - i); run(y, col, 2 - i); });

  /* ---------------- hips and body */
  block(-92, -46, 124, 184, 92, 28, indigo);
  front(-92, 46, 152, [18, 46, 74, 110, 138, 166].map((u) => bolt(u, 14)).join(""));
  block(-118, -74, 152, 236, 148, 190, marigold);
  /* chest */
  front(-118, 74, 342, `
    ${r(8, 8, 220, 174, 14, "none", 'stroke-width="2" opacity=".55"')}${bolts(8, 8, 220, 174, 11)}
    ${vent(24, 24, 32, 4)}
    <g class="lamps">${c(206, 30, 8, blue)}${c(206, 52, 8, orange)}${c(206, 74, 8, pink)}</g>
    ${c(118, 74, 54, grey)}${c(118, 74, 43, night)}
    ${Array.from({ length: 10 }, (_, i) => bolt(+(118 + 48.5 * Math.cos(i * 0.628)).toFixed(1), +(74 + 48.5 * Math.sin(i * 0.628)).toFixed(1), 3)).join("")}
    <clipPath id="port"><circle cx="118" cy="74" r="42"/></clipPath>
    <g clip-path="url(#port)"><circle cx="118" cy="74" r="43" fill="${glass}" stroke="none"/><path d="M64 112L140 22h20L84 122z" fill="#fff" opacity=".45" stroke="none"/>
    <g transform="rotate(-8 118 76)">${card(85, 54, 66, 42, null)}<g class="paint">${r(103, 80.5, 31, 11, 4, red)}</g></g></g>
    <circle cx="118" cy="74" r="43" fill="none"/>
    ${stripes(8, 150, 220, 18, marigold, INK, "haz")}`);
  /* its right side: a hatch, a dial, a lever */
  side(118, 74, 342, `
    ${r(14, 20, 62, 92, 8, light(marigold, 0.12))}${r(21, 27, 48, 34, 5, dark(marigold, 0.4))}${vent(27, 33, 36, 3, 8)}
    ${shield(45, 84, 0.46, teal, `<path d="M-11 1l8 9 14-17" fill="none" stroke="#fff" stroke-width="7"/>`)}${r(72, 34, 7, 16, 2, grey)}${r(72, 80, 7, 16, 2, grey)}
    ${c(110, 42, 20, "#fff")}${c(110, 42, 20, "none")}<path d="M96 48a16 16 0 0 1 28-12" fill="none" stroke="${teal}" stroke-width="5"/><g class="needle"><path d="M110 42l10 -10" stroke-width="3.4" stroke="${red}"/></g>${c(110, 42, 3, INK)}
    ${r(96, 76, 30, 34, 5, dark(marigold, 0.4))}<path d="M111 100V72" stroke-width="5"/>${c(111, 70, 6.5, red)}
    ${bolt(12, 178)}${bolt(136, 12)}${bolt(12, 12)}${bolt(136, 178)}`);
  pipes.slice(1).forEach(([y, col], i) => { leave(y, col, 1 - i); run(y, col, 1 - i); });

  /* ---------------- neck and head */
  rod("z", 0, 0, 342, 34, 9, indigo); rod("z", 0, 0, 351, 27, 14, grey);
  rod("x", -92, 0, 420, 24, 24, teal);
  block(-72, -56, 365, 144, 112, 104, marigold);
  front(-72, 56, 469, `
    ${r(9, 20, 126, 62, 20, grey)}${r(15, 26, 114, 50, 16, night)}<path d="M28 34h26" stroke="#fff" stroke-width="3" opacity=".5"/>
    <g class="eyes" stroke="none"><rect x="36" y="38" width="17" height="27" rx="8.5" fill="${glass}"/><rect x="89" y="38" width="17" height="27" rx="8.5" fill="${glass}"/></g>
    <path d="M61 63q10 7 20 0" fill="none" stroke="${glass}" stroke-width="3.6"/>
    ${[40, 54, 68, 82, 96].map((u) => `<path d="M${u + 4} 90v7" stroke-width="3.4"/>`).join("")}${bolt(12, 94)}${bolt(132, 94)}`);
  side(72, 56, 469, `${bolt(12, 12)}${bolt(100, 12)}${bolt(12, 92)}${bolt(100, 92)}${vent(70, 70, 28, 3, 8)}`);
  rod("x", 72, 0, 420, 25, 15, teal, { cap: light(teal) });
  side(87, 25, 445, `${c(25, 25, 15, teal)}${c(25, 25, 6, "#fff")}`);
  block(-80, -64, 469, 160, 128, 14, teal);
  /* crest and aerials */
  rod("z", -46, -20, 483, 5, 44, grey); ball(-46, -20, 536, 12, red);
  rod("z", 46, -20, 483, 5, 26, grey); ball(46, -20, 516, 9, blue);
  block(-18, 6, 483, 36, 36, 10, indigo);
  front(-20, 64, 497, shield(20, 8, 0.62, red, `<path d="M-11 1l8 9 14-17" fill="none" stroke="#fff" stroke-width="7"/>`));

  /* ---------------- drawing arm, in front: a marker as tall as a person */
  rod("x", 118, 8, 300, 33, 26, teal, { cap: light(teal) });
  block(136, -20, 214, 46, 54, 106, marigold);
  side(182, 34, 320, `${bolt(12, 12)}${bolt(42, 12)}${r(12, 30, 30, 50, 6, dark(marigold, 0.42))}${vent(17, 40, 20, 4, 9)}`);
  rod("x", 132, 8, 206, 24, 56, grey, { cap: light(grey) });
  side(188, 32, 230, bolt(24, 24, 6));
  block(136, 30, 188, 46, 92, 38, marigold);
  side(182, 122, 226, `${r(10, 9, 72, 18, 6, teal)}${[22, 34, 46, 58, 70].map((u) => `<path d="M${u} 10v16"/>`).join("")}`);
  rod("y", 159, 122, 207, 17, 12, grey);

  /* the plinth and the card being painted */
  block(100, 128, 0, 132, 110, 44, indigo);
  front(100, 238, 44, `${stripes(0, 28, 132, 16, marigold, INK, "haz2")}${bolt(14, 14)}${bolt(118, 14)}${c(66, 14, 6, red)}`);
  side(232, 238, 44, `${r(14, 10, 82, 24, 6, dark(indigo, 0.5))}${vent(24, 15, 62, 2, 9)}`);
  top(100, 128, 45, `${r(10, 12, 112, 86, 8, "#fff")}${r(20, 24, 26, 28, 4, light(orange, 0.5))}${c(33, 34, 6, "#a9683f")}<path d="M54 30h54M54 42h38" stroke-width="5"/><path d="M20 78h18M96 78h16" stroke-width="7"/><g class="paint2"><path d="M44 80l6-12 6 14 6-14 6 14 6-14 6 14 6-13" fill="none" stroke="${orange}" stroke-width="10"/></g>`);
  /* the marker, with a hand round it */
  const mx = 160, my = 186;
  block(130, 134, 180, 58, 22, 52, pink);
  side(188, 156, 232, c(11, 26, 6, light(pink, 0.5)));
  rod("z", mx, my, 50, 3, 12, INK, { r2: 8 });
  rod("z", mx, my, 62, 12, 16, grey, { r2: 19 });
  rod("z", mx, my, 78, 21, 206, orange);
  rod("z", mx, my, 100, 22.5, 20, "#ffffff");
  rod("z", mx, my, 284, 21, 8, dark(orange)); rod("z", mx, my, 292, 14, 12, orange);
  for (const z of [184, 202, 220]) { block(126, 196, z, 64, 18, 15, pink, { plain: true }); }
  block(184, 152, 184, 16, 54, 46, pink); side(200, 206, 230, `<path d="M0 16h54M0 31h54"/>`);

  /* ---------------- belt into the chest */
  const belt = (y0, y1) => {
    for (const y of [y0 + 26, y1 - 44]) { block(-50, y, 0, 14, 14, 150, indigo, { plain: true }); block(38, y, 0, 14, 14, 150, indigo, { plain: true }); }
    block(-58, y0, 148, 116, y1 - y0, 20, grey);
    front(-58, y1, 168, c(16, 10, 6, red) + c(100, 10, 6, red));
    side(58, y1, 168, Array.from({ length: Math.floor((y1 - y0) / 32) }, (_, i) => c(18 + i * 32, 10, 6, indigo)).join(""));
    top(-58, y0, 168.5, `${r(9, 0, 98, y1 - y0, 0, night)}<g class="slats" stroke="#6a5aa8" stroke-width="2.4">${Array.from({ length: Math.ceil((y1 - y0) / 22) + 1 }, (_, i) => `<path d="M11 ${i * 22}h94"/>`).join("")}</g>`);
  };
  belt(76, 366);
  block(-70, 74, 150, 140, 24, 58, teal);
  front(-70, 98, 208, `${r(12, 12, 116, 46, 8, night)}${bolt(7, 7, 2.8)}${bolt(133, 7, 2.8)}<path d="M24 12v14M40 12v18M56 12v15M72 12v18M88 12v15M104 12v18M118 12v13" stroke="${red}" stroke-width="7"/>`);
  const ride = (y, i) => top(-58, y, 171, `<g class="ride" style="animation-delay:${-i * 1.5}s">${card(18, 0, 80, 46, null)}</g>`);
  ride(126, 0); ride(196, 1); ride(266, 2); ride(336, 3);

  /* ---------------- people */
  person(548, -64, { shirt: blue, hairStyle: "bun", pose: "wave", skin: "#8f5632", s: 1.2 });
  person(540, 22, { shirt: orange, hairStyle: "short", pose: "point", flip: true, s: 1.2, skin: "#b87546", front: `<path d="M-9 -60a9 9 0 0 1 18 0" fill="none" stroke="${INK}" stroke-width="2.6"/><rect x="-12" y="-62" width="5" height="8" rx="2" fill="${teal}" stroke="${INK}" stroke-width="1.8"/>` });
  person(-150, 246, { shirt: "#fff", hairStyle: "cap", pose: "sneak", skin: "#c98a5b", s: 1.12, chest: `<path d="M-10 -39h20M-10.500 -33h21M-10 -27h20" stroke="${INK}" stroke-width="3"/>`, behind: `<path d="M-16 -52q-16 2 -14 18q8 9 20 2z" fill="${cream}" stroke="${INK}" stroke-width="2.2"/>`, front: `<path d="M-9 -60h18v4.500h-18z" fill="${INK}"/><circle cx="-3" cy="-58" r="1.500" fill="#fff"/><circle cx="4" cy="-58" r="1.500" fill="#fff"/>` });
  person(150, 300, { shirt: teal, hairStyle: "short", pose: "hips", skin: "#8f5632", s: 1.05 });

  const tile = (x, y, z, col, icon, cls) => {
    raw(`<g class="${cls}">`);
    block(x, y, z, 62, 62, 14, col);
    top(x, y, z + 14, `${r(6, 6, 50, 50, 9, "#fff")}<g transform="translate(31 31)" fill="none" stroke-width="5">${icon}</g>`);
    raw("</g>");
  };
  line([[221, -129, 258], [281, -69, 190]], 2.6, INK, 'stroke-dasharray="2 8"');
  tile(190, -160, 250, teal, '<path d="M-15 0Q0 -15 15 0Q0 15 -15 0Z"/><path d="M-14 13L14 -13"/>', "float a");
  tile(250, -100, 176, marigold, '<rect x="-11" y="-3" width="22" height="16" rx="4"/><path d="M-6 -3v-5a6 6 0 0 1 12 0v5"/>', "float b");
  tile(-215, 110, 330, blue, '<path d="M-12 1l8 9 15-18"/>', "float b");

  /* masked cards leaving the pipes */
  [[-58, blue, null], [0, orange, orange], [58, pink, pink]].forEach(([y, , paint], i) => {
    const [a, b] = P(442 + i * 4, y + 6, 22);
    reach(a, b, 8, 30, 66, 30);
    raw(`<g class="out" style="animation-delay:${i * 0.5}s"><g transform="translate(${a.toFixed(1)} ${b.toFixed(1)}) rotate(${[-8, 4, -5][i]})" stroke="${INK}" stroke-width="2.2">${card(-4, -18, 58, 34, paint)}</g></g>`);
  });

  person(500, 128, { shirt: pink, hairStyle: "long", pose: "hold", skin: "#c98a5b", s: 1.2, front: `<rect x="-9" y="-37" width="19" height="12" rx="2" fill="#fff" stroke="${INK}" stroke-width="2"/><g fill="none" stroke="${INK}" stroke-width="1.5"><circle cx="-3" cy="-58" r="3.2"/><circle cx="4" cy="-58" r="3.2"/></g>` });

  return s.svg({
    title: "A giant robot takes in the bank's cards on a belt, paints over the private parts and sends three versions out through three pipes",
    pad: 16,
    style: `.eyes{animation:blink 4.6s infinite;transform-box:fill-box;transform-origin:center}@keyframes blink{0%,94%,100%{transform:scaleY(1)}97%{transform:scaleY(.08)}}
.ride{animation:ride 6s linear infinite}@keyframes ride{0%{transform:translateY(0)}92%,100%{transform:translateY(-70px)}}
.slats{animation:slats 1.9s linear infinite}@keyframes slats{to{transform:translateY(-22px)}}
.paint,.paint2 path{animation:none}.paint{transform-box:fill-box;transform-origin:0 50%;animation:paint 3s ease-in-out infinite}@keyframes paint{0%,12%{transform:scaleX(0)}45%,100%{transform:scaleX(1)}}
.paint2 path{stroke-dasharray:130;animation:ink 3s ease-in-out infinite}@keyframes ink{0%,10%{stroke-dashoffset:130}55%,100%{stroke-dashoffset:0}}
.needle{transform-origin:110px 42px;animation:needle 2.2s ease-in-out infinite alternate}@keyframes needle{to{transform:rotate(-62deg)}}
.lamps circle{animation:lamp 1.8s infinite}.lamps circle:nth-child(2){animation-delay:.6s}.lamps circle:nth-child(3){animation-delay:1.2s}@keyframes lamp{0%,60%{opacity:1}75%{opacity:.35}}
.float{animation:float 4s ease-in-out infinite alternate}.b{animation-delay:-2s}@keyframes float{to{transform:translateY(-12px)}}
.out{animation:bob 2.4s ease-in-out infinite alternate}@keyframes bob{to{transform:translate(5px,3px)}}`,
  });
}
