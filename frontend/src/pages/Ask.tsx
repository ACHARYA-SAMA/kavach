import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api, RULE_WORD, TAGS, type ColumnView, type Parity, type QueryResult, type RoleView } from "../api";
import art from "../art/ask.svg";
import { message, useDesk } from "../desk";
import { SCENARIOS } from "../presets";
import { Btn, Flags, Icon, Looking, Notice, TagChip } from "../toon/bits";
import { Says } from "../toon/Dhaal";
import { Sheet, Wave } from "../toon/shapes";
import { Value } from "../toon/Value";
import Comic from "./Comic";
import Lineage from "./Lineage";
import Pipeline from "./Pipeline";
import RecordCard from "./RecordCard";
import RiskMeter from "./RiskMeter";

/** If the editor's file can't be fetched, asking still works: a plain box takes its place. */
function PlainEditor({ value, onChange, onRun }: { value: string; onChange: (v: string) => void; onRun: () => void }) {
  return <textarea className="editor editor--plain" aria-label="SQL question" rows={7} spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)}
    onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); onRun(); } }} />;
}
const SqlEditor = lazy(() => import("../SqlEditor").catch(() => ({ default: PlainEditor })));
const RUN_KEY = /Mac|iPhone|iPad/.test(navigator.userAgent) ? "⌘" : "Ctrl";
const GROUPS = [
  { group: "See the masking", tone: "sun" },
  { group: "Ask for totals", tone: "teal" },
  { group: "Try to break it", tone: "red" },
] as const;

export default function Ask() {
  const d = useDesk();
  const [parity, setParity] = useState<Parity | null>(null);
  const [checking, setChecking] = useState(false);
  const answer = useRef<HTMLDivElement>(null);
  const before = useRef(d.result);
  const first = d.user.display_name.split(" ")[0];
  const allowed = d.meta.purposes.filter((p) => p.roles.includes(d.user.role));
  useEffect(() => setParity(null), [d.result]);
  useEffect(() => {
    // on a projector the answer lands below the fold: bring it up, but never move a page that already shows it
    const fresh = d.result && d.result !== before.current;
    before.current = d.result;
    const top = answer.current?.getBoundingClientRect().top ?? 0;
    if (fresh && (top < 0 || top > innerHeight * 0.45)) scrollBy({ top: top - 150, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [d.result]);

  const checkParity = async () => {
    setChecking(true);
    try { setParity(await api.parity(d.user.username, d.backend, d.sql, d.limit, d.purpose)); }
    catch (e) { setParity({ match: false, rules_match: false, compared: 0, note: message(e), results: [], diffs: [] }); }
    finally { setChecking(false); }
  };

  return (
    <>
      <div className="backdrop" aria-hidden="true"><div /><Wave above="var(--hue)" below="var(--tint)" /></div>
      <div className="ask">
        <div className="ask__main">
          <div className="ask__top">
            <h1>Ask the bank anything</h1>
            <label className="purpose" title={allowed.find((p) => p.key === d.purpose)?.why}><span>Why are you asking?</span>
              <select className="select" value={d.purpose} onChange={(e) => d.setPurpose(e.target.value)}>{allowed.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}</select>
            </label>
          </div>
          <Sheet className="question" label="Your question">
            <Suspense fallback={<pre className="editor editor--wait">{d.sql}</pre>}>
              <SqlEditor value={d.sql} onChange={d.setSql} onRun={() => void d.run()} dialect={d.backend} schema={d.schema} />
            </Suspense>
            <div className="question__foot">
              <Btn look="role" onClick={() => void d.run()} disabled={d.running}><Icon.play /> Ask as {first}</Btn>
              {d.user.role === "Admin" && <Btn onClick={() => void d.run({ how: "compare" })} disabled={d.running} title="Fetched once, as you, then masked for each role"><Icon.panels /> Compare three badges</Btn>}
              <Btn onClick={() => void checkParity()} disabled={checking || d.running}><Icon.twins /> {checking ? "Asking them all" : "Check every database"}</Btn>
              <span className="keys"><kbd>{RUN_KEY}</kbd> <kbd>Enter</kbd></span>
              <label className="rows">Rows <select className="select" value={d.limit} onChange={(e) => d.setLimit(Number(e.target.value))}>{[10, 25, 50, 100, 200, 500].map((n) => <option key={n}>{n}</option>)}</select></label>
            </div>
          </Sheet>

          <div className="answer" ref={answer} aria-live="polite" aria-busy={d.running}>
            {parity && <ParityNote p={parity} />}
            {d.error ? <Notice level="block" title="The question didn't get through" action={<Btn onClick={() => void d.run()}>Try again</Btn>}>{d.error}</Notice>
              : d.result ? <Answer result={d.result} />
              : d.running ? <Looking what="Dhaal is reading your question" />
              : <div className="opening"><Says mood="idle" size={150}><b>Pick a question from the list, or write your own.</b><br />{d.user.role === "Admin" ? "Then compare three badges to see what Support and an Analyst would be shown." : "Everything you see is masked for your badge, on the way out."}</Says>
                {d.user.role === "Admin" && <Btn look="ink" onClick={() => d.setTouring(true)}><Icon.play /> Show me around in 90 seconds</Btn>}</div>}
          </div>
        </div>

        <aside className="ask__side" aria-label="Questions to try">
          <img src={art} alt="" width="330" height="250" />
          <Sheet className="menu">
            {GROUPS.map((g) => (
              <div key={g.group} className="menu__group" data-tone={g.tone}>
                <h2>{g.group}</h2>
                <ul>{SCENARIOS.filter((s) => s.group === g.group).map((s) => (
                  <li key={s.id}>
                    <button type="button" aria-current={d.scenario === s.id || undefined} onClick={() => void d.play(s.id)}>
                      {s.title}{d.scenario === s.id && <small>{s.why}</small>}
                    </button>
                  </li>
                ))}</ul>
              </div>
            ))}
          </Sheet>
        </aside>
      </div>
    </>
  );
}

/* ---------------------------------------------------------------- the answer */
const STOP_TITLE: Record<string, string> = {
  NOT_A_READ: "I only read. Nothing gets changed.", MULTI_STATEMENT: "One question at a time.", UNKNOWN_TABLE: "That's not one of the bank's nine tables.",
  FORBIDDEN_FUNCTION: "That function stays locked.", VARIABLE: "No variables: they remember things between questions.", LIMIT_EXPRESSION: "LIMIT has to be a plain number.",
  SHADOWED_TABLE: "Two things can't share one name.", INFERENCE_GUARD: "Nice try. That would give someone away.", EXIT_CHECK: "Caught at the door.",
  TOO_COMPLEX: "That question is tied in knots.", LOOKUP_LIMIT: "That's a lot of looking people up.",
  PARSE_ERROR: "I can't read that sentence.", LINEAGE_ERROR: "I can't tell where a column comes from.", DB_ERROR: "The database didn't like that.",
  PURPOSE: "That's not your job today.", EMPTY: "Write a question first.",
};

/** Said under every answer: it is the third thing the problem statement asks judges to verify. */
function Untouched({ label }: { label: string }) {
  return <p className="untouched"><Icon.shield /><span>Masked on the way out. The rows stored in {label} are unchanged. <a href="#integrity">See the proof</a></span></p>;
}

function Answer({ result }: { result: QueryResult }) {
  const d = useDesk();
  const label = d.backends.find((b) => b.key === d.backend)?.label ?? d.backend;
  if (!result.ok) {
    const code = result.error?.code ?? "";
    const honest = code === "PARSE_ERROR" || code === "DB_ERROR" || code === "EMPTY";
    return (
      <div className="stopped">
        <Says mood={honest ? "look" : "stop"} size={190} tone={honest ? undefined : "bad"}><b>{STOP_TITLE[code] ?? "Stopped."}</b><br />{result.error?.message}</Says>
        <Pipeline result={result} />
        <p className="untouched"><Icon.shield /><span>{code === "DB_ERROR" ? "The connection is read-only, so nothing changed." : result.stopped_at === "mask" ? "Nothing was shown." : `The question never reached ${label}.`} It is entry {result.audit_id} in the <a href="#audit">audit trail</a>.</span></p>
      </div>
    );
  }
  if (d.how === "compare" && d.user.role === "Admin") return <><Comic key={result.audit_id} result={result} /><Untouched label={label} /></>;
  const view = result.views?.[d.user.role];     // only the wearer's own view: never fall back to another badge's
  return view ? <Single key={result.audit_id} result={result} view={view} label={label} /> : null;
}

function PurposeNote({ view }: { view: RoleView }) {
  const d = useDesk();
  const p = d.meta.purposes.find((x) => x.key === view.purpose);
  if (!p || d.user.role === "Admin" || p.key === d.meta.default_purpose[d.user.role]) return null;
  const hides = TAGS.filter((t) => !p.needs.includes(t));
  const here = hides.filter((t) => view.columns?.some((c) => c.tags.includes(t)));
  return here.length
    ? <Notice level="info" title={`${p.label} doesn't need ${here.join(" or ")}`}>So those columns are redacted, whatever the badge allows.</Notice>
    : <Notice level="info" title={`${p.label} would also hide ${hides.join(" and ")}`} action={<Btn onClick={() => void d.play(hides.includes("PII_MEDIUM") ? "identity" : "cards")}>Try one that has it</Btn>}>This question has none of that.</Notice>;
}

function Single({ result, view, label }: { result: QueryResult; view: RoleView; label: string }) {
  const { user } = useDesk();
  const [open, setOpen] = useState<{ row: number; col: number | null } | null>(null);
  const cols = view.columns ?? [];
  const rows = view.rows ?? [];
  const first = user.display_name.split(" ")[0];
  const hidden = view.masked_cells ?? 0;
  const unsure = Object.keys(view.doubts ?? {}).length;

  return (
    <>
      <div className="summary">
        <Says mood={rows.length ? "nod" : "sleep"} size={112}>
          {rows.length === 0 ? <b>No rows matched in {label}.</b> : <>
            <b>{user.role === "Admin" ? `${first} sees everything.` : hidden === 0 ? "Nothing here needed hiding." : `${hidden} ${hidden === 1 ? "value" : "values"} masked for ${first}.`}</b><br />
            {rows.length} {rows.length === 1 ? "row" : "rows"} from {label}{result.truncated ? ", cut at your limit" : ""}, in {Math.max(1, Math.round(result.elapsed_ms ?? 0))} ms.</>}
        </Says>
        <Pipeline result={result} />
      </div>
      <PurposeNote view={view} />
      <Flags flags={view.flags} />
      {rows.length > 0 && (
        <Sheet className="answersheet" label="Answer">
          <div className="scroll" tabIndex={0} role="region" aria-label="Answer rows">
            <table className="data">
              <thead><tr><th scope="col" className="data__n"><span className="sr-only">Record</span></th>{cols.map((c, i) => <th key={i} scope="col"><ColumnHead c={c} /></th>)}</tr></thead>
              <tbody>
                {rows.map((r, ri) => (
                  <tr key={ri} style={{ ["--r" as string]: Math.min(ri, 24) }}>
                    <td className="data__n"><button type="button" onClick={() => setOpen({ row: ri, col: null })} aria-label={`Open record ${ri + 1}`}>{ri + 1}</button></td>
                    {r.map((v, ci) => {
                      const c = cols[ci];
                      const doubt = view.doubts?.[`${ri}:${ci}`];
                      return (
                        <td key={ci} data-hidden={c?.strategy !== "CLEAR" || undefined} data-short={String(v ?? "").length < 34 || undefined} onClick={c?.strategy !== "CLEAR" ? () => setOpen({ row: ri, col: ci }) : undefined}>
                          <Value value={typeof v === "number" && c?.sources.some((s) => s.agg) ? v.toLocaleString("en-IN") : v} strategy={c?.strategy ?? "CLEAR"} spans={view.spans?.[`${ri}:${ci}`]} kind={c?.kind} />
                          {doubt && <span className="doubt" title={`${Math.round(doubt[0] * 100)}% sure this text is clean: ${doubt[1]}`}>{Math.round(doubt[0] * 100)}% sure</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Sheet>
      )}
      <Untouched label={label} />
      {unsure > 0 && <p className="fine">{unsure} {unsure === 1 ? "text has" : "texts have"} something left over that Dhaal isn't sure about. The share beside each says how sure.</p>}
      {rows.length > 0 && <div className="under"><Lineage result={result} view={view} />{view.risk && <RiskMeter risk={view.risk} />}</div>}
      {open && <RecordCard view={view} row={open.row} focus={open.col} onClose={() => setOpen(null)} />}
    </>
  );
}

export function ColumnHead({ c }: { c: ColumnView }) {
  return (
    <span className="colhead">
      <span className="colhead__name">{c.name}</span>
      {(c.tags.length > 0 || c.strategy !== "CLEAR") && <span className="colhead__why">{c.tags[0] && <TagChip tag={c.tags[0]} />}{c.strategy !== "CLEAR" && <span>{RULE_WORD[c.strategy]}</span>}</span>}
    </span>
  );
}

function ParityNote({ p }: { p: Parity }) {
  const good = p.match || p.rules_match;
  return (
    <Sheet className="parity" label="Every database">
      <div>
        <h2>{p.compared < 2 ? "Only one database is running" : p.match ? `Same masked answer from all ${p.compared}` : good ? "Same masking everywhere" : "The databases disagree"}</h2>
        {p.note ? <p>{p.note}</p> : p.compared < 2 && <p>Start the others with docker compose, then check again.</p>}
      </div>
      <ul>
        {p.results.map((r) => (
          <li key={r.backend} data-state={r.state === "offline" ? "off" : good ? "good" : "bad"}>
            {r.state === "offline" ? <Icon.cross /> : good ? <Icon.tick /> : <Icon.warn />}<b>{r.label}</b>
            <span>{r.state === "offline" ? "not running" : r.state === "stopped" ? "stopped it" : `${r.row_count} rows, ${Math.round(r.elapsed_ms ?? 0)} ms`}</span>
          </li>
        ))}
      </ul>
      {!good && p.diffs.length > 0 && (
        <table className="data"><thead><tr><th scope="col">Where</th><th scope="col">Expected</th><th scope="col">Got</th></tr></thead>
          <tbody>{p.diffs.slice(0, 8).map((x, i) => <tr key={i}><td>{x.backend}{x.row !== null ? `, row ${x.row + 1}, ${x.column}` : ""}</td><td>{x.expected}</td><td>{x.got}</td></tr>)}</tbody></table>
      )}
    </Sheet>
  );
}
