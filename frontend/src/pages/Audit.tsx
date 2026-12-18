import { useCallback, useEffect, useState } from "react";
import { api, type AuditEntry, type UserRisk } from "../api";
import art from "../art/diary.svg";
import { message, useDesk } from "../desk";
import { Broken, Btn, Empty, Looking, Seg, Stamp } from "../toon/bits";
import { Portrait } from "../toon/Portrait";
import { Sheet } from "../toon/shapes";
import { Stage } from "../toon/Stage";

const STAMP: Record<string, { word: string; color: string; group: "answered" | "stopped" | "glass" | "other" }> = {
  OK: { word: "answered", color: "var(--good)", group: "answered" },
  BLOCKED: { word: "blocked", color: "var(--bad)", group: "stopped" },
  REJECTED: { word: "refused", color: "var(--warn)", group: "stopped" },
  DB_ERROR: { word: "error", color: "var(--ink-3)", group: "other" },
  ASKED: { word: "asked", color: "var(--warn)", group: "glass" },
  APPROVED: { word: "allowed", color: "var(--good)", group: "glass" },
  DENIED: { word: "denied", color: "var(--bad)", group: "glass" },
  REVOKED: { word: "taken back", color: "var(--bad)", group: "glass" },
  UNMASKED: { word: "uncovered", color: "var(--bad)", group: "glass" },
  SIGNED_IN: { word: "signed in", color: "var(--good)", group: "other" },
  SIGNED_OUT: { word: "signed out", color: "var(--ink-3)", group: "other" },
  SIGNIN_FAILED: { word: "wrong sign-in", color: "var(--bad)", group: "other" },
  PASSWORD_MADE: { word: "password made", color: "var(--warn)", group: "other" },
  PASSWORD_TAKEN: { word: "password taken", color: "var(--warn)", group: "other" },
  RULE_CHANGED: { word: "rule changed", color: "var(--warn)", group: "other" },
  TAG_CHANGED: { word: "tag changed", color: "var(--warn)", group: "other" },
  SCANNED: { word: "scanned", color: "var(--ink-3)", group: "other" },
  ASSIGNED: { word: "assigned", color: "var(--ink-3)", group: "other" },
  UNASSIGNED: { word: "unassigned", color: "var(--ink-3)", group: "other" },
  APPROVALS_SHOWN: { word: "code shown", color: "var(--warn)", group: "other" },
  RESET: { word: "fresh start", color: "var(--ink-3)", group: "other" },
};
type Show = "all" | "answered" | "stopped" | "glass";
const PAGE = 40;

export default function Audit() {
  const d = useDesk();
  const [log, setLog] = useState<AuditEntry[] | null>(null);
  const [risks, setRisks] = useState<UserRisk[]>([]);
  const [show, setShow] = useState<Show>("all");
  const [upTo, setUpTo] = useState(PAGE);
  const [error, setError] = useState<string | null>(null);
  const admin = d.user.role === "Admin";

  const load = useCallback(async () => {
    try {
      const [a, r] = await Promise.all([api.audit(d.user.username), api.risk(d.user.username)]);
      setLog(a); setRisks(r); setError(null);
    } catch (e) { setError(message(e)); }
  }, [d.user.username]);
  useEffect(() => { void load(); const t = setInterval(() => void load(), 4000); return () => clearInterval(t); }, [load]);

  if (!log) return error ? <Broken what="The audit trail won't open." why={error} retry={() => void load()} /> : <Looking what="Fetching the audit trail" />;
  const rows = log.filter((e) => show === "all" || STAMP[e.outcome]?.group === show);
  const name = (u: string) => d.users.find((x) => x.username === u)?.display_name ?? u;
  const odd = risks.filter((r) => r.level !== "normal");

  return (
    <>
      <Stage title="Everything anyone asked" art={art}>{admin ? "Every badge" : "Your own questions"}, newest first. Answered, blocked or refused, it's all written down. Nobody can skip this page, not even an Admin.</Stage>
      <div className="body">
      <div className="audit__bar">
        <Seg label="Show" value={show} onChange={(v) => { setShow(v); setUpTo(PAGE); }} options={[{ key: "all", text: "Everything" }, { key: "answered", text: "Answered" }, { key: "stopped", text: "Stopped" }, { key: "glass", text: "Break-glass" }]} />
      </div>
      <div className="audit">
        {rows.length === 0 ? <Empty><p><b>Nothing here yet.</b> Ask a question and it shows up within seconds.</p><Btn look="role" onClick={() => d.go("query")}>Ask something</Btn></Empty> : (
          <ol className="audit__list">
            {rows.slice(0, upTo).map((e) => {
              const s = STAMP[e.outcome] ?? STAMP.DB_ERROR;
              return (
                <li key={e.id} data-role={e.role}>
                  <time dateTime={new Date(e.ts * 1000).toISOString()}>{new Date(e.ts * 1000).toLocaleTimeString("en-GB")}</time>
                  <div className="audit__entry">
                    <p><b>{name(e.username)}</b> <span className="fine">{e.role}, {e.backend}{e.purpose ? `, ${d.meta.purposes.find((p) => p.key === e.purpose)?.label.toLowerCase() ?? e.purpose}` : ""}{e.mode === "compare" ? ", comparing badges" : ""}</span></p>
                    <code>{e.sql}</code>
                    {e.flags.map((f, i) => <p key={i} className="audit__note">{f.message}</p>)}
                    {e.outcome === "OK" && <p className="fine">{e.rows} rows{e.masked_columns.length ? `, covered ${e.masked_columns.slice(0, 6).join(", ")}${e.masked_columns.length > 6 ? ` and ${e.masked_columns.length - 6} more` : ""}` : ""}</p>}
                  </div>
                  <Stamp color={s.color}>{s.word}</Stamp>
                </li>
              );
            })}
            {rows.length > upTo && <li className="audit__more"><Btn onClick={() => setUpTo(upTo + PAGE)}>Show {Math.min(PAGE, rows.length - upTo)} older</Btn></li>}
          </ol>
        )}
        <Sheet className="odd" label="Anything odd?">
          <h2>{odd.length ? "Something looks odd" : "Nothing looks odd"}</h2>
          <p className="fine">Plain rules over the last 15 minutes, each with its reason. Out of 100.</p>
          <ul>
            {risks.filter((r) => admin ? r.queries > 0 || r.score > 0 : true).map((r) => (
              <li key={r.username} data-level={r.level}>
                <p className="odd__who"><Portrait user={d.users.find((u) => u.username === r.username) ?? { ...r, email: "" }} size={36} /><b>{r.display_name}</b><span>{r.level === "high" ? "Look now" : r.level === "watch" ? "Keep an eye" : "Fine"} <b>{r.score}</b></span></p>
                <div className="odd__bar" role="meter" aria-label={`${r.display_name}, oddness`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={r.score}><span style={{ width: `${Math.max(2, r.score)}%` }} /></div>
                {r.reasons.length > 0 && <dl className="odd__why">{r.reasons.map((x, i) => <div key={i}><dt>{x.points} pts</dt><dd>{x.text}</dd></div>)}</dl>}
              </li>
            ))}
          </ul>
          {admin && risks.every((r) => r.queries === 0) && <p>Nobody has asked anything yet.</p>}
        </Sheet>
      </div>
      </div>
    </>
  );
}
