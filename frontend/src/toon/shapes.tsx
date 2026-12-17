import type { CSSProperties, ReactNode } from "react";

/** A card. The ones that matter stand on a ledge; `flat` ones lie down. */
export function Sheet({ children, className = "", label, flat, style }: {
  children: ReactNode; className?: string; label?: string; flat?: boolean; style?: CSSProperties;
}) {
  return <section className={`sheet${flat ? " sheet--flat" : ""} ${className}`} aria-label={label} style={style}>{children}</section>;
}

/** A short length of coloured pipe, with what happens inside written on it. */
export function Pipe({ children, color }: { children?: ReactNode; color?: string }) {
  return <span className="pipe" style={color ? { ["--c" as string]: color } : undefined}><i aria-hidden="true" />{children && <span className="pipe__label">{children}</span>}</span>;
}

const HUMPS = Array.from({ length: 10 }, (_, i) => `q60 ${i % 2 ? 26 : -26} 120 0`).join("");
/** The wavy edge between two colours. `above` is the colour it hangs from, `below` the one it meets. */
export function Wave({ above, below }: { above: string; below: string }) {
  return (
    <svg className="wave" viewBox="0 0 1200 40" preserveAspectRatio="none" aria-hidden="true" style={{ background: below }}>
      <path d={`M0 -4V20${HUMPS}V-4Z`} fill={above} stroke="none" />
      <path d={`M0 20${HUMPS}`} fill="none" stroke="#1b1238" strokeWidth="3.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
