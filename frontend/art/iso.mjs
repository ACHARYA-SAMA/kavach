// A tiny isometric cartoon kit: flat colour, thick ink, three tones per solid. Everything is drawn back to front by the
// caller. x runs right-down, y runs left-down, z up. The face at y = max is the "left" (front), at x = max the "right".
export const INK = "#1b1238";
const C = Math.cos(Math.PI / 6), S = 0.5;
const n = (v) => +v.toFixed(1);

export const PAL = {
  marigold: "#ffc02e", teal: "#19b5a5", pink: "#ff7eb6", blue: "#4f86ff", orange: "#ff8f2e", cream: "#fff4dc", white: "#ffffff",
  indigo: "#4a3a8c", red: "#f2495c", glass: "#8ff0ee", night: "#261a4d", grey: "#cfc9e2",
};

export function mix(hex, to, t) {
  const p = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const a = p(hex), b = p(to);
  return "#" + a.map((v, i) => Math.round(v + (b[i] - v) * t).toString(16).padStart(2, "0")).join("");
}
export const light = (c, t = 0.42) => mix(c, "#ffffff", t);
export const dark = (c, t = 0.26) => mix(c, "#3a1466", t);

export function scene() {
  const out = [];
  const box = { x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9 };
  /** Make room in the picture for something drawn flat at (a, b): so far left, up, right and down of it. */
  const reach = (a, b, l = 0, u = 0, r = l, d = 0) => {
    box.x0 = Math.min(box.x0, a - l); box.x1 = Math.max(box.x1, a + r); box.y0 = Math.min(box.y0, b - u); box.y1 = Math.max(box.y1, b + d);
  };
  const P = (x, y, z = 0) => { const p = [(x - y) * C, (x + y) * S - z]; reach(...p); return p; };
  const pts = (a) => a.map((p) => `${n(p[0])} ${n(p[1])}`).join("L");
  const poly = (a, fill, w = 2.4, extra = "") => out.push(`<path d="M${pts(a)}Z" fill="${fill}" stroke="${w ? INK : "none"}" stroke-width="${w}" ${extra}/>`);
  const raw = (s) => out.push(s);

  /** A block. c is the front colour; the top is lighter and the side darker. */
  function block(x, y, z, w, d, h, c, o = {}) {
    const top = [P(x, y, z + h), P(x + w, y, z + h), P(x + w, y + d, z + h), P(x, y + d, z + h)];
    const lo = [P(x, y + d, z), P(x + w, y + d, z), P(x + w, y, z)];
    const sw = o.sw ?? 2.4;
    poly([top[3], top[2], lo[1], lo[0]], o.front ?? c, sw);
    poly([top[2], top[1], lo[2], lo[1]], o.side ?? dark(c), sw);
    poly(top, o.top ?? light(c), sw);
    if (!o.plain) raw(`<path d="M${pts([P(x + 5, y + d, z + h - 4), P(x + w - 5, y + d, z + h - 4)])}" stroke="#fff" stroke-width="2" opacity=".55" stroke-linecap="round"/>`);
  }

  const g = (m, body) => raw(`<g transform="matrix(${m.map((v) => +v.toFixed(4)).join(" ")})" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round">${body}</g>`);
  /** Draw flat things on a face: (u right, v down), starting at the face's top left corner. */
  const front = (x, y, z, body) => { const [a, b] = P(x, y, z); g([C, S, 0, 1, a, b], body); };
  const side = (x, y, z, body) => { const [a, b] = P(x, y, z); g([C, -S, 0, 1, a, b], body); };
  const top = (x, y, z, body) => { const [a, b] = P(x, y, z); g([C, S, -C, S, a, b], body); };

  const ring = (f, m = 40) => Array.from({ length: m }, (_, i) => f((i / m) * Math.PI * 2));
  const hull = (ps) => {
    const s = [...ps].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const half = (it) => { const h = []; for (const p of it) { while (h.length > 1 && (h.at(-1)[0] - h.at(-2)[0]) * (p[1] - h.at(-2)[1]) - (h.at(-1)[1] - h.at(-2)[1]) * (p[0] - h.at(-2)[0]) <= 0) h.pop(); h.push(p); } h.pop(); return h; };
    return [...half(s), ...half(s.reverse())];
  };
  /** A round bar between two points along one axis: "x", "y" or "z". (x, y, z) is the centre of the far or lower end. */
  function rod(axis, x, y, z, r, len, c, o = {}) {
    const at = (t, a) => {
      const u = r * Math.cos(a), v = r * Math.sin(a);
      return axis === "x" ? P(x + t, y - u, z + v) : axis === "y" ? P(x + u, y + t, z + v) : P(x + u, y + v, z + t);
    };
    const sw = o.sw ?? 2.4;
    const r2 = o.r2 ?? r;
    const scale = (t, a) => { if (r2 === r || !t) return at(t, a); const k = r2 / r, u = r * k * Math.cos(a), v = r * k * Math.sin(a); return axis === "x" ? P(x + t, y - u, z + v) : axis === "y" ? P(x + u, y + t, z + v) : P(x + u, y + v, z + t); };
    poly(hull([...ring((a) => at(0, a)), ...ring((a) => scale(len, a))]), c, sw);
    const band = (a0, a1, fill, op) => { const k = 10, A = Array.from({ length: k + 1 }, (_, i) => a0 + ((a1 - a0) * i) / k); raw(`<path d="M${pts([...A.map((a) => at(0, a)), ...A.reverse().map((a) => scale(len, a))])}Z" fill="${fill}" opacity="${op}"/>`); };
    if (axis === "z") { band(-0.65, 0.55, dark(c, 0.36), 0.85); band(1.75, 2.0, "#fff", 0.55); }
    else { band(-1.5, -0.3, dark(c, 0.36), 0.85); band(1.35, 1.75, "#fff", 0.55); }
    poly(hull([...ring((a) => at(0, a)), ...ring((a) => scale(len, a))]), "none", sw);
    poly(ring((a) => scale(len, a)), o.cap ?? light(c, 0.3), sw);
    if (o.bore) poly(ring((a) => { const u = r2 * o.bore * Math.cos(a), v = r2 * o.bore * Math.sin(a); return axis === "x" ? P(x + len, y - u, z + v) : axis === "y" ? P(x + u, y + len, z + v) : P(x + u, y + v, z + len); }), o.boreFill ?? INK, sw * 0.8);
  }
  function ball(x, y, z, r, c) {
    const [a, b] = P(x, y, z); P(x + r, y - r, z); P(x - r, y + r, z); P(x, y, z + r * 1.2);
    raw(`<circle cx="${n(a)}" cy="${n(b)}" r="${r}" fill="${c}" stroke="${INK}" stroke-width="2.4"/><path d="M${n(a + r * 0.72)} ${n(b - r * 0.3)}A${r * 0.78} ${r * 0.78} 0 0 1 ${n(a - r * 0.35)} ${n(b + r * 0.72)}A${r} ${r} 0 0 0 ${n(a + r * 0.72)} ${n(b - r * 0.3)}Z" fill="${dark(c, 0.34)}"/><ellipse cx="${n(a - r * 0.35)}" cy="${n(b - r * 0.42)}" rx="${n(r * 0.24)}" ry="${n(r * 0.15)}" fill="#fff" opacity=".85" transform="rotate(-35 ${n(a - r * 0.35)} ${n(b - r * 0.42)})"/>`);
  }
  const floor = (a, fill, op = 1) => raw(`<path d="M${pts(a.map(([x, y]) => P(x, y, 0)))}Z" fill="${fill}" opacity="${op}"/>`);
  const line = (a, w = 2.4, c = INK, extra = "") => raw(`<path d="M${pts(a.map((p) => P(...p)))}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${extra}/>`);

  /** A small person standing on the floor, drawn flat like a comic extra. */
  function person(x, y, o = {}) {
    const [a, b] = P(x, y, o.z ?? 0); reach(a, b, 32 * (o.s ?? 1), 80 * (o.s ?? 1), undefined, 10);
    const skin = o.skin ?? "#a9683f", shirt = o.shirt ?? PAL.blue, legs = o.legs ?? PAL.night, hair = o.hair ?? INK;
    const arms = {
      wave: `<path d="M-8 -44 L-17 -33 L-14 -24"/><path d="M8 -44 L18 -52 L17 -64"/>`,
      hold: `<path d="M-8 -43 L-13 -33 L-2 -31"/><path d="M8 -43 L13 -33 L2 -31"/>`,
      point: `<path d="M-8 -44 L-14 -34 L-11 -25"/><path d="M8 -44 L21 -47 L28 -52"/>`,
      hips: `<path d="M-8 -44 L-18 -36 L-9 -28"/><path d="M8 -44 L18 -36 L9 -28"/>`,
      sneak: `<path d="M-8 -43 L-20 -40 L-25 -46"/><path d="M8 -43 L19 -39 L25 -44"/>`,
    }[o.pose ?? "hips"];
    const stride = o.pose === "sneak" ? `<path d="M-4 -26 L-14 -13 L-9 0"/><path d="M4 -26 L12 -15 L20 -4"/>` : `<path d="M-4.5 -26 L-5.5 0"/><path d="M4.5 -26 L5.5 0"/>`;
    const both = (d, w, c) => `<g fill="none" stroke="${INK}" stroke-width="${w + 4}">${d}</g><g fill="none" stroke="${c}" stroke-width="${w}">${d}</g>`;
    const hairs = {
      bun: `<circle cx="7" cy="-70" r="5" fill="${hair}"/><path d="M-8.5 -59 Q-9 -70 0 -70 Q9 -70 8.5 -59 Q4 -65 -8.5 -59Z" fill="${hair}"/>`,
      short: `<path d="M-8.5 -60 Q-9 -70 0 -70 Q9.5 -70 8.5 -59 L6 -63 L-5 -64Z" fill="${hair}"/>`,
      long: `<path d="M-9 -48 Q-12 -70 0 -70 Q12 -70 9 -48 L6 -58 Q0 -66 -6 -58Z" fill="${hair}"/>`,
      cap: `<path d="M-9 -61 Q-8 -70 0 -70 Q8 -70 9 -61 L16 -60 L-9 -60Z" fill="${hair}"/>`,
    }[o.hairStyle ?? "short"];
    raw(`<g transform="translate(${n(a)} ${n(b)}) scale(${(o.flip ? -1 : 1) * (o.s ?? 1)} ${o.s ?? 1})" stroke-linecap="round" stroke-linejoin="round">
<ellipse cx="3" cy="1" rx="17" ry="6" fill="${INK}" opacity=".22"/>${o.behind ?? ""}${both(stride, 6.5, legs)}
<path d="M-9 -45 Q0 -50 9 -45 L10 -24 Q0 -20 -10 -24Z" fill="${shirt}" stroke="${INK}" stroke-width="2.2"/>${o.chest ?? ""}
${both(arms, 4.6, skin)}<g stroke="${INK}" stroke-width="2.2"><circle cx="0" cy="-59" r="8.6" fill="${skin}"/>${hairs}</g>
<circle cx="-2.6" cy="-58" r="1.2" fill="${INK}"/><circle cx="3.4" cy="-58" r="1.2" fill="${INK}"/>${o.front ?? ""}</g>`);
  }

  function svg({ pad = 12, style = "", title = "", defs = "" } = {}) {
    const x = box.x0 - pad, y = box.y0 - pad, w = box.x1 - box.x0 + 2 * pad, h = box.y1 - box.y0 + 2 * pad;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${n(x)} ${n(y)} ${n(w)} ${n(h)}" stroke-linejoin="round"><title>${title}</title><style>${style}@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>${defs}${out.join("\n")}</svg>\n`;
  }
  return { P, reach, poly, raw, block, front, side, top, rod, ball, floor, line, person, svg, box };
}

/* ---------------------------------------------------------------- things drawn on faces */
export const r = (x, y, w, h, rx, fill, extra = "") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="${fill}" ${extra}/>`;
export const c = (x, y, rad, fill, extra = "") => `<circle cx="${x}" cy="${y}" r="${rad}" fill="${fill}" ${extra}/>`;
export const bolt = (x, y, s = 3.4) => `<circle cx="${x}" cy="${y}" r="${s}" fill="#fff" stroke-width="1.6"/><path d="M${x - s * 0.5} ${y + s * 0.5}L${x + s * 0.5} ${y - s * 0.5}" stroke-width="1.4"/>`;
export const bolts = (x, y, w, h, i = 9) => [[i, i], [w - i, i], [i, h - i], [w - i, h - i]].map(([a, b]) => bolt(x + a, y + b)).join("");
export const vent = (x, y, w, rows, gap = 9) => Array.from({ length: rows }, (_, i) => r(x, y + i * gap, w, 4.6, 2.3, INK, 'stroke="none"')).join("");
export const stripes = (x, y, w, h, a = PAL.marigold, b = INK, id = "s") => `<clipPath id="${id}"><rect x="${x}" y="${y}" width="${w}" height="${h}"/></clipPath><g clip-path="url(#${id})" stroke="none"><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${a}"/>${Array.from({ length: Math.ceil((w + h) / 18) + 1 }, (_, i) => `<path d="M${x + i * 18 - h} ${y + h}l${h} ${-h}h9l${-h} ${h}z" fill="${b}"/>`).join("")}</g><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none"/>`;
export const shield = (x, y, s, fill, inner = "") => `<g transform="translate(${x} ${y}) scale(${s})"><path d="M0 -30 C-9 -23 -18 -21 -26 -21 C-28 4 -22 24 0 36 C22 24 28 4 26 -21 C18 -21 9 -23 0 -30Z" fill="${fill}"/>${inner}</g>`;
/** A data card lying or standing on a face: a photo, two lines, and a number that may be painted over. */
export const card = (x, y, w, h, paint) => {
  const k = h / 40;
  const digits = (a) => `<path d="M${a} ${y + h - 10 * k}h${w * 0.16}" stroke-width="${4 * k}"/>`;
  return `${r(x, y, w, h, 4 * k, "#fff")}${r(x + 5 * k, y + 5 * k, 13 * k, 14 * k, 2 * k, paint ? light(paint, 0.55) : PAL.glass, 'stroke-width="1.6"')}<path d="M${x + 23 * k} ${y + 8 * k}h${w * 0.42}M${x + 23 * k} ${y + 15 * k}h${w * 0.3}" stroke-width="${2.6 * k}"/>${digits(x + w * 0.1)}${paint ? r(x + w * 0.3, y + h - 15 * k, w * 0.42, 10 * k, 3 * k, paint, 'stroke-width="1.8"') : digits(x + w * 0.32) + digits(x + w * 0.54)}${digits(x + w * 0.76)}`;
};
