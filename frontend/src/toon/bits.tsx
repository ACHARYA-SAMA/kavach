import { Component, type ButtonHTMLAttributes, type ReactNode } from "react";
import { TAG_INFO, type Flag, type Tag } from "../api";
import { Dhaal, Says } from "./Dhaal";

/* ---------------------------------------------------------------- icons: solid little drawings, 2.4 stroke */
const draw = (d: ReactNode) => function Icon() {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>;
};
export const Icon = {
  play: draw(<path d="M7.500 4.800v14.400l11.500 -7.200z" fill="currentColor" />),
  panels: draw(<><rect x="3" y="4.500" width="18" height="15" rx="2.500" /><path d="M9 4.500v15M15 4.500v15" /></>),
  twins: draw(<><ellipse cx="9" cy="6" rx="6" ry="2.600" /><path d="M3 6v8c0 1.500 2.700 2.600 6 2.600s6 -1.100 6 -2.600v-8" /><path d="M18 9.500c1.800 .400 3 1.200 3 2v6.500c0 1.500 -2.700 2.600 -6 2.600 -2 0 -3.700 -.400 -4.800 -1" /></>),
  lens: draw(<><circle cx="10.500" cy="10.500" r="6.500" /><path d="M15.500 15.500l5 5" /></>),
  lock: draw(<><rect x="4.500" y="10.500" width="15" height="10" rx="2.500" /><path d="M8 10.500v-3a4 4 0 0 1 8 0v3M12 14.500v2" /></>),
  stop: draw(<><circle cx="12" cy="12" r="9" /><path d="M5.800 5.800l12.400 12.400" /></>),
  warn: draw(<><path d="M12 3.500l9.500 16.500h-19z" /><path d="M12 10v4M12 16.800v.200" /></>),
  info: draw(<><circle cx="12" cy="12" r="9" /><path d="M12 11v5.500M12 7.500v.200" /></>),
  tick: draw(<path d="M4.500 12.500l5 5.500 10 -12" />),
  plus: draw(<path d="M12 5v14M5 12h14" />),
  key: draw(<><circle cx="8" cy="15" r="4.500" /><path d="M11.200 11.800l8.300 -8.300M16.500 6.500l2.500 2.500M14 9l2 2" /></>),
  cross: draw(<path d="M5.500 5.500l13 13M18.500 5.500l-13 13" />),
  clock: draw(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3.500 2.500" /></>),
  page: draw(<><path d="M6 3.500h8.500l4 4v13h-12.500z" /><path d="M9 12h6M9 16h4" /></>),
  copy: draw(<><rect x="8" y="8" width="12" height="12" rx="2.500" /><path d="M15.500 4.500h-9a2.500 2.500 0 0 0 -2.500 2.500v9" /></>),
  eye: draw(<><path d="M2.500 12q9.500 -13 19 0q-9.500 13 -19 0z" /><circle cx="12" cy="12" r="2.600" fill="currentColor" /></>),
  shield: draw(<><path d="M12 3c-2.500 2 -5 2.700 -7.500 2.700 -.500 8 2 12.300 7.500 15.300 5.500 -3 8 -7.300 7.500 -15.300 -2.500 0 -5 -.700 -7.500 -2.700z" /><path d="M8.500 12l2.700 2.800 4.500 -5.500" /></>),
  route: draw(<><circle cx="5.500" cy="18" r="2.500" /><circle cx="18.500" cy="6" r="2.500" /><path d="M8 18h6a3 3 0 0 0 0 -6h-4a3 3 0 0 1 0 -6h6" /></>),
  store: draw(<><ellipse cx="12" cy="6" rx="7.500" ry="3" /><path d="M4.500 6v12c0 1.700 3.400 3 7.500 3s7.500 -1.300 7.500 -3v-12M4.500 12c0 1.700 3.400 3 7.500 3s7.500 -1.300 7.500 -3" /></>),
  brush: draw(<><path d="M14.500 4l5.500 5.500 -8 8 -5.500 -5.500z" /><path d="M6.500 12l-2.500 8 8 -2.500" fill="currentColor" /></>),
};

/* ---------------------------------------------------------------- buttons */
export function Btn({ look = "plain", children, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { look?: "plain" | "role" | "ink" | "quiet" | "sun" }) {
  return <button type="button" className={`btn btn--${look} ${className}`} {...rest}>{children}</button>;
}

export function Seg<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: { key: T; text: ReactNode; off?: boolean; title?: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.key} type="button" aria-pressed={value === o.key} disabled={o.off} title={o.title} onClick={() => onChange(o.key)}>{o.text}</button>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- chips */
export function TagChip({ tag }: { tag: Tag | "" }) {
  const info = TAG_INFO[tag as Tag];
  if (!info) return null;
  return <span className="tag" style={{ ["--c" as string]: info.color }} title={info.blurb}>{tag}</span>;
}
export function Stamp({ children, color }: { children: ReactNode; color: string }) {
  return <span className="stamp" style={{ ["--c" as string]: color }}>{children}</span>;
}

/* ---------------------------------------------------------------- notices */
const LEVEL_ICON = { block: Icon.stop, warn: Icon.warn, info: Icon.info, ok: Icon.tick };
export function Notice({ level = "info", title, children, action }: { level?: keyof typeof LEVEL_ICON; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  const I = LEVEL_ICON[level];
  return (
    <div className={`notice notice--${level}`} role={level === "block" ? "alert" : "status"}>
      <span className="notice__icon"><I /></span>
      <div className="notice__body">{title && <strong>{title}</strong>}{children && <span>{children}</span>}</div>
      {action}
    </div>
  );
}

const FLAG_TITLES: Record<string, string> = {
  INFERENCE_FILTER: "Can't filter on personal data", PII_LOOKUP: "This lookup was noted in the audit trail", AGGREGATE_HELD: "Totals hidden for this question",
  FAIL_CLOSED: "Everything hidden to be safe", SEARCH_ORACLE: "Can't search inside personal data", UNTRACED_FILTER: "Can't tell what this compares",
  SMALL_GROUP: "Some groups are too small to show", AGGREGATE_UNCOUNTED: "Nested totals hidden", EXIT_CHECK: "Held at the exit",
};
export function Flags({ flags }: { flags: Flag[] }) {
  if (!flags.length) return null;
  return <div className="stack">{flags.map((f, i) => <Notice key={i} level={f.level ?? "warn"} title={FLAG_TITLES[f.code] ?? "Note"}>{f.message}</Notice>)}</div>;
}

/* ---------------------------------------------------------------- waiting, empty, broken */
export function Looking({ what }: { what: string }) {
  return <div className="empty" role="status"><Dhaal mood="look" size={120} /><p>{what}</p></div>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty"><Dhaal mood="sleep" size={130} />{children}</div>;
}
export function Broken({ what, why, retry }: { what: string; why: string; retry?: () => void }) {
  return (
    <div className="empty" role="alert">
      <Says mood="stop" tone="bad"><b>{what}</b><br />{why}</Says>
      {retry && <Btn onClick={retry}>Try again</Btn>}
    </div>
  );
}

/** One page falling over must not take the rest with it. */
export class PageGuard extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    return this.state.error
      ? <Broken what="This page broke." why={this.state.error.message} retry={() => this.setState({ error: null })} />
      : this.props.children;
  }
}
