import { useEffect, useMemo, useState } from "react";

/** Six boxes for a six-digit code. One real input sits on top, so typing, pasting, autofill and screen readers all work. */
export function CodeBoxes({ value, onChange, state, label = "Six-digit code from your authenticator app", autoFocus }: {
  value: string; onChange: (v: string) => void; state?: "wrong" | "right"; label?: string; autoFocus?: boolean;
}) {
  return (
    <span className="code" data-state={state}>
      <input className="code__input" aria-label={label} inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]*"
        maxLength={6} value={value} autoFocus={autoFocus} onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))} />
      {Array.from({ length: 6 }, (_, i) => (
        <span key={i} className="code__box" data-on={i === Math.min(value.length, 5) || undefined} style={{ ["--i" as string]: i }} aria-hidden="true">
          {value[i] && <b key={value[i] + i}>{value[i]}</b>}
        </span>
      ))}
    </span>
  );
}

/** Seconds until the code on the phone changes. Codes change every 30 seconds, on the clock. */
export function Countdown() {
  const [left, setLeft] = useState(() => 30 - (Math.floor(Date.now() / 1000) % 30));
  useEffect(() => { const t = setInterval(() => setLeft(30 - (Math.floor(Date.now() / 1000) % 30)), 1000); return () => clearInterval(t); }, []);
  return (
    <span className="countdown" data-low={left <= 5 || undefined} title="Authenticator codes change every 30 seconds">
      <svg viewBox="0 0 44 44" width="44" height="44" aria-hidden="true">
        <circle cx="22" cy="22" r="17" className="countdown__track" />
        <circle cx="22" cy="22" r="17" className="countdown__left" style={{ strokeDashoffset: 106.8 * (1 - left / 30) }} />
      </svg>
      <span><b>{left}</b> s<span className="sr-only"> until the code changes</span></span>
    </span>
  );
}

/** The QR code an authenticator app scans, drawn as one path, with a quiet zone of four modules. */
export function Qr({ rows, label }: { rows: string[]; label: string }) {
  const n = rows.length, size = n + 8;
  const d = useMemo(() => rows.flatMap((r, y) => [...r].map((c, x) => (c === "1" ? `M${x + 4} ${y + 4}h1v1h-1z` : "")).filter(Boolean)).join(""), [rows]);
  return (
    <span className="qr">
      <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label} shapeRendering="crispEdges">
        <rect width={size} height={size} fill="#fff" />
        <path d={d} fill="#1b1238" />
      </svg>
      <i className="qr__beam" aria-hidden="true" />
    </span>
  );
}
