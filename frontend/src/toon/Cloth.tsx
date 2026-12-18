import { useEffect, useRef, useState, type ReactNode } from "react";

/* The mask over the bank: a printed cloth pinned along the top of the screen. Grab it and pull; it stretches, tears where
   it is strained, and falls once enough of it is gone. Verlet cloth in 3D, drawn with WebGL2 in flat cel tones with ink
   outlines on every edge, torn ones too, so it looks like the rest of Kavach. Without WebGL2, or with reduced motion,
   there is no cloth at all and the page underneath is simply there. */

export type Printer = (ctx: CanvasRenderingContext2D, w: number, h: number) => Promise<void>;

export const clothWanted = () =>
  typeof window !== "undefined" && "WebGL2RenderingContext" in window && matchMedia("(prefers-reduced-motion: no-preference)").matches;

const GRAVITY = 0.34, DAMP = 0.985, TEAR = 2.6, ITER = 5, GRAB_R = 70, PERSP = 1600, EDGE = 4;

const VS = `#version 300 es
in vec3 aPos; in vec3 aNor; in vec2 aUv;
uniform vec2 uSize;
out vec2 vUv; out vec3 vNor;
void main() {
  vec2 c = uSize * 0.5;
  vec2 p = c + (aPos.xy - c) * (${PERSP.toFixed(1)} / (${PERSP.toFixed(1)} - aPos.z));
  gl_Position = vec4(p.x / uSize.x * 2.0 - 1.0, 1.0 - p.y / uSize.y * 2.0, -aPos.z / 4000.0, 1.0);
  vUv = aUv; vNor = aNor;
}`;
const FS = `#version 300 es
precision mediump float;
in vec2 vUv; in vec3 vNor;
uniform sampler2D uTex;
out vec4 o;
void main() {
  vec3 n = normalize(vNor) * (gl_FrontFacing ? 1.0 : -1.0);
  float l = dot(n, normalize(vec3(-0.45, -0.6, 0.66)));
  float shade = l > 0.55 ? 1.0 : l > 0.2 ? 0.87 : 0.74;
  vec3 c = gl_FrontFacing ? texture(uTex, vUv).rgb : vec3(0.93, 0.45, 0.66) + 0.04 * step(0.5, fract((vUv.x + vUv.y) * 22.0));
  float turned = smoothstep(0.34, 0.2, abs(n.z));
  o = vec4(mix(c * shade, vec3(0.106, 0.071, 0.22), turned * 0.9), 1.0);
}`;
const LINE_VS = `#version 300 es
in vec3 aPos; uniform vec2 uSize;
void main() { gl_Position = vec4(aPos.x / uSize.x * 2.0 - 1.0, 1.0 - aPos.y / uSize.y * 2.0, aPos.z, 1.0); }`;
const LINE_FS = `#version 300 es
precision mediump float; out vec4 o; void main() { o = vec4(0.106, 0.071, 0.22, 1.0); }`;

function program(gl: WebGL2RenderingContext, vs: string, fs: string) {
  const p = gl.createProgram()!;
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]] as const) {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "link");
  return p;
}

/** The cloth's state and its physics. Points in screen pixels, z toward the viewer. */
function weave(w: number, h: number) {
  const cols = Math.max(18, Math.min(52, Math.round(w / 30))), rows = Math.max(14, Math.round((cols * h) / w));
  const sx = w / (cols - 1), sy = (h + 30) / (rows - 1), n = cols * rows;
  const pos = new Float32Array(n * 3), prev = new Float32Array(n * 3), uv = new Float32Array(n * 2);
  const pinned = new Uint8Array(n), held = new Float32Array(n);
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
    const k = j * cols + i;
    pos[k * 3] = prev[k * 3] = i * sx;
    pos[k * 3 + 1] = prev[k * 3 + 1] = j * sy - 6;
    uv[k * 2] = i / (cols - 1);
    uv[k * 2 + 1] = j / (rows - 1);
    if (j === 0 && (i % 3 === 0 || i === cols - 1)) pinned[k] = 1;
  }
  const a: number[] = [], b: number[] = [], rest: number[] = [];
  const link = (p: number, q: number, r: number) => { a.push(p); b.push(q); rest.push(r); return a.length - 1; };
  const hl = new Int32Array(n).fill(-1), vl = new Int32Array(n).fill(-1);
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
    const k = j * cols + i;
    if (i < cols - 1) hl[k] = link(k, k + 1, sx);
    if (j < rows - 1) vl[k] = link(k, k + cols, sy);
  }
  return { cols, rows, n, pos, prev, uv, pinned, held, la: Int32Array.from(a), lb: Int32Array.from(b), rest: Float32Array.from(rest),
    alive: new Uint8Array(a.length).fill(1), hl, vl, torn: 0 };
}
type Weave = ReturnType<typeof weave>;

function step(c: Weave, grab: { x: number; y: number; pts: [number, number, number, number][] } | null) {
  const { pos, prev, pinned, n } = c;
  for (let k = 0; k < n; k++) {
    if (pinned[k]) continue;
    const o = k * 3;
    for (let d = 0; d < 3; d++) {
      const v = (pos[o + d] - prev[o + d]) * DAMP;
      prev[o + d] = pos[o + d];
      pos[o + d] += v + (d === 1 ? GRAVITY : 0);
    }
  }
  const fixed = (k: number) => pinned[k] || c.held[k] > 0;
  for (let it = 0; it < ITER; it++) {
    if (grab) for (const [k, ox, oy, lift] of grab.pts) {
      pos[k * 3] = grab.x + ox * 0.82; pos[k * 3 + 1] = grab.y + oy * 0.82; pos[k * 3 + 2] = lift;
    }
    for (let l = 0; l < c.la.length; l++) {
      if (!c.alive[l]) continue;
      const p = c.la[l] * 3, q = c.lb[l] * 3;
      const dx = pos[q] - pos[p], dy = pos[q + 1] - pos[p + 1], dz = pos[q + 2] - pos[p + 2];
      const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) || 0.0001;
      if (dist > c.rest[l] * TEAR) { c.alive[l] = 0; c.torn++; continue; }
      const fp = fixed(c.la[l]), fq = fixed(c.lb[l]);
      if (fp && fq) continue;
      const f = (dist - c.rest[l]) / dist * (fp || fq ? 1 : 0.5);
      if (!fp) { pos[p] += dx * f; pos[p + 1] += dy * f; pos[p + 2] += dz * f; }
      if (!fq) { pos[q] -= dx * f; pos[q + 1] -= dy * f; pos[q + 2] -= dz * f; }
    }
  }
}

/** Triangles whose two structural edges still hold, and the edges that bound them (where the ink goes). */
function shape(c: Weave) {
  const tris: number[] = [], count = new Map<number, number>();
  const edge = (p: number, q: number) => { const key = p < q ? p * c.n + q : q * c.n + p; count.set(key, (count.get(key) ?? 0) + 1); };
  for (let j = 0; j < c.rows - 1; j++) for (let i = 0; i < c.cols - 1; i++) {
    const k = j * c.cols + i, r = k + 1, d = k + c.cols, rd = d + 1;
    if (c.alive[c.hl[k]] && c.alive[c.vl[k]]) { tris.push(k, r, d); edge(k, r); edge(r, d); edge(d, k); }
    if (c.alive[c.vl[r]] && c.alive[c.hl[d]]) { tris.push(r, rd, d); edge(r, rd); edge(rd, d); edge(d, r); }
  }
  const rim: number[] = [];
  for (const [key, m] of count) if (m === 1) rim.push(Math.floor(key / c.n), key % c.n);
  return { tris: Uint32Array.from(tris), rim };
}

export function Cloth({ print, onGone, falling, children }: { print: Printer; onGone: () => void; falling: boolean; children?: ReactNode }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drop = useRef<() => void>(() => undefined);
  const [pins, setPins] = useState<{ x: number; y: number }[]>([]);
  const [down, setDown] = useState(false);

  useEffect(() => { if (falling) drop.current(); }, [falling]);

  useEffect(() => {
    const el = canvas.current!;
    const w = innerWidth, h = innerHeight, dpr = Math.min(devicePixelRatio || 1, 1.5);
    const gl = el.getContext("webgl2", { antialias: true, premultipliedAlpha: false });
    if (!gl) { onGone(); return; }
    let alive = true, raf = 0;
    el.width = Math.round(w * dpr); el.height = Math.round(h * dpr);
    const c = weave(w, h);
    for (let i = 0; i < 90; i++) step(c, null);           // let it settle on its pins before anyone sees it
    setPins(Array.from({ length: c.cols }, (_, i) => i).filter((i) => c.pinned[i]).map((i) => ({ x: c.pos[i * 3], y: c.pos[i * 3 + 1] })));

    let cloth: WebGLProgram, line: WebGLProgram;
    try { cloth = program(gl, VS, FS); line = program(gl, LINE_VS, LINE_FS); } catch { onGone(); return; }
    const buf = (data: ArrayBufferView, target: number = gl.ARRAY_BUFFER, usage: number = gl.DYNAMIC_DRAW) => {
      const b = gl.createBuffer()!; gl.bindBuffer(target, b); gl.bufferData(target, data as BufferSource, usage); return b;
    };
    const nor = new Float32Array(c.n * 3);
    const vao = gl.createVertexArray()!;
    gl.bindVertexArray(vao);
    const posBuf = buf(c.pos), norBuf = buf(nor);
    const attr = (p: WebGLProgram, name: string, b: WebGLBuffer, size: number) => {
      const at = gl.getAttribLocation(p, name); if (at < 0) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, size, gl.FLOAT, false, 0, 0);
    };
    attr(cloth, "aPos", posBuf, 3); attr(cloth, "aNor", norBuf, 3); attr(cloth, "aUv", buf(c.uv, gl.ARRAY_BUFFER, gl.STATIC_DRAW), 2);
    let model = shape(c);
    const idx = buf(model.tris, gl.ELEMENT_ARRAY_BUFFER);
    const lineVao = gl.createVertexArray()!;
    gl.bindVertexArray(lineVao);
    const lineBuf = buf(new Float32Array(6));
    attr(line, "aPos", lineBuf, 3);
    gl.bindVertexArray(null);

    const tex = gl.createTexture()!;
    const paper = document.createElement("canvas");
    paper.width = el.width; paper.height = el.height;
    const ctx = paper.getContext("2d")!;
    ctx.scale(dpr, dpr);
    let printed = false;
    void print(ctx, w, h).then(() => {
      if (!alive) return;
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, paper);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      printed = true;
    });

    let grab: { x: number; y: number; pts: [number, number, number, number][]; id: number } | null = null;
    let dropped = false, idle = performance.now(), nudged = false;
    drop.current = () => {
      if (dropped) return;
      dropped = true;
      c.pinned.fill(0);
      for (let k = 0; k < c.n; k++) c.prev[k * 3 + 2] -= Math.sin(k * 0.37) * 1.6;   // a little twist as it lets go
      setDown(true);
    };
    const at = (e: PointerEvent) => { const r = el.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    const press = (e: PointerEvent) => {
      const p = at(e), pts: [number, number, number, number][] = [];
      for (let k = 0; k < c.n; k++) {
        const dx = c.pos[k * 3] - p.x, dy = c.pos[k * 3 + 1] - p.y, d = Math.hypot(dx, dy);
        if (d < GRAB_R) { pts.push([k, dx, dy, 70 * (1 - d / GRAB_R)]); c.held[k] = 1; }
      }
      if (!pts.length) return;
      el.setPointerCapture(e.pointerId);
      grab = { ...p, pts, id: e.pointerId };
      idle = performance.now();
      el.dataset.grabbing = "";
    };
    const move = (e: PointerEvent) => { if (grab && e.pointerId === grab.id) Object.assign(grab, at(e)); };
    const release = (e: PointerEvent) => {
      if (!grab || e.pointerId !== grab.id) return;
      for (const [k] of grab.pts) c.held[k] = 0;
      grab = null;
      delete el.dataset.grabbing;
      if (c.torn > c.la.length * 0.06) drop.current();     // torn open enough: the rest comes down too
    };
    el.addEventListener("pointerdown", press);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);

    let last = performance.now(), spare = 0, shownRim = -1;
    const frame = (now: number) => {
      if (!alive) return;
      spare = Math.min(spare + (now - last), 50);
      last = now;
      if (!nudged && !grab && now - idle > 1400) {         // a breath of wind, so it reads as cloth before anyone touches it
        nudged = true;
        for (let k = 0; k < c.n; k++) if (!c.pinned[k]) c.prev[k * 3 + 2] -= 2.2 * Math.sin((k % c.cols) / c.cols * Math.PI * 2);
      }
      const torn = c.torn;
      while (spare >= 16) { step(c, grab); spare -= 16; }
      if (c.torn !== torn) {
        model = shape(c);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idx);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, model.tris, gl.DYNAMIC_DRAW);
      }
      nor.fill(0);
      const t = model.tris, P = c.pos;
      for (let i = 0; i < t.length; i += 3) {
        const a = t[i] * 3, b = t[i + 1] * 3, d = t[i + 2] * 3;
        const ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2];
        const vx = P[d] - P[a], vy = P[d + 1] - P[a + 1], vz = P[d + 2] - P[a + 2];
        const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        for (const q of [a, b, d]) { nor[q] += nx; nor[q + 1] += ny; nor[q + 2] += nz; }
      }
      // the ink: a thick quad along every edge that bounds the cloth, in projected screen space
      const rim = model.rim, quads = new Float32Array((rim.length / 2) * 18);
      const proj = (k: number) => { const s = PERSP / (PERSP - P[k * 3 + 2]); return [w / 2 + (P[k * 3] - w / 2) * s, h / 2 + (P[k * 3 + 1] - h / 2) * s, -(P[k * 3 + 2] + 4) / 4000]; };
      for (let e = 0; e < rim.length; e += 2) {
        const [x1, y1, z1] = proj(rim[e]), [x2, y2, z2] = proj(rim[e + 1]);
        const len = Math.hypot(x2 - x1, y2 - y1) || 1, ox = (-(y2 - y1) / len) * EDGE / 2, oy = ((x2 - x1) / len) * EDGE / 2;
        const ex = ((x2 - x1) / len) * EDGE / 2, ey = ((y2 - y1) / len) * EDGE / 2;
        quads.set([x1 - ex + ox, y1 - ey + oy, z1, x1 - ex - ox, y1 - ey - oy, z1, x2 + ex + ox, y2 + ey + oy, z2,
          x2 + ex + ox, y2 + ey + oy, z2, x1 - ex - ox, y1 - ey - oy, z1, x2 + ex - ox, y2 + ey - oy, z2], (e / 2) * 18);
      }
      gl.viewport(0, 0, el.width, el.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clearDepth(1);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      if (printed) {
        gl.enable(gl.DEPTH_TEST);
        gl.depthFunc(gl.LEQUAL);
        gl.frontFace(gl.CW);
        gl.useProgram(cloth);
        gl.uniform2f(gl.getUniformLocation(cloth, "uSize"), w, h);
        gl.bindVertexArray(vao);
        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, c.pos);
        gl.bindBuffer(gl.ARRAY_BUFFER, norBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, nor);
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.drawElements(gl.TRIANGLES, model.tris.length, gl.UNSIGNED_INT, 0);
        gl.useProgram(line);
        gl.uniform2f(gl.getUniformLocation(line, "uSize"), w, h);
        gl.bindVertexArray(lineVao);
        gl.bindBuffer(gl.ARRAY_BUFFER, lineBuf);
        if (shownRim !== quads.length) { gl.bufferData(gl.ARRAY_BUFFER, quads, gl.DYNAMIC_DRAW); shownRim = quads.length; }
        else gl.bufferSubData(gl.ARRAY_BUFFER, 0, quads);
        gl.drawArrays(gl.TRIANGLES, 0, quads.length / 3);
      }
      if (dropped) {
        let lowest = Infinity;
        for (let k = 0; k < c.n; k++) lowest = Math.min(lowest, c.pos[k * 3 + 1]);
        if (lowest > h + 40) { alive = false; onGone(); return; }
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    const gone = () => drop.current();
    addEventListener("resize", gone);
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
      removeEventListener("resize", gone);
      el.removeEventListener("pointerdown", press);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", release);
      el.removeEventListener("pointercancel", release);
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    };
  }, [print, onGone]);

  return (
    <div className="cloth" data-down={down || undefined}>
      <canvas ref={canvas} className="cloth__canvas" aria-hidden="true" />
      {pins.map((p, i) => <i key={i} className="cloth__pin" style={{ left: p.x, top: p.y, ["--i" as string]: i }} aria-hidden="true" />)}
      {children}
    </div>
  );
}
