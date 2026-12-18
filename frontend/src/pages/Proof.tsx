import { useCallback, useEffect, useState } from "react";
import { api, type Integrity, type Performance, type QueryResult } from "../api";
import art from "../art/proof.svg";
import { message, useDesk } from "../desk";
import { Btn, Icon, Notice } from "../toon/bits";
import { Says } from "../toon/Dhaal";
import { Sheet } from "../toon/shapes";
import { Stage } from "../toon/Stage";

const ATTACKS = [
  { title: "Empty every account", sql: "UPDATE accounts SET curr_bal = 0" },
  { title: "Throw away the cards table", sql: "DROP TABLE cards" },
  { title: "Hide a delete behind a question", sql: "SELECT 1; DELETE FROM customers" },
  { title: "Copy the cards somewhere else", sql: "CREATE TABLE stolen AS SELECT * FROM cards" },
];
const LABEL: Record<string, string> = { sqlite: "SQLite", postgres: "PostgreSQL", mysql: "MySQL" };

const WAX = ["#f2495c", "#19b5a5", "#ffc02e", "#4f86ff", "#ff7eb6", "#ff8f2e"];
const STAR = Array.from({ length: 24 }, (_, i) => { const a = (i / 24) * Math.PI * 2, r = i % 2 ? 37 : 43; return `${(45 + r * Math.cos(a)).toFixed(1)} ${(45 + r * Math.sin(a)).toFixed(1)}`; }).join("L");

function Seal({ t, i }: { t: Integrity["tables"][number]; i: number }) {
  return (
    <li className="seal" data-broken={!t.intact || undefined} style={{ ["--i" as string]: i }}>
      <svg viewBox="0 0 90 104" width="78" height="90" aria-hidden="true" stroke="#1b1238" strokeWidth="3.4" strokeLinejoin="round" strokeLinecap="round">
        <path d="M27 66l-9 34 14 -8 9 10 6 -32zM63 66l9 34 -14 -8 -9 10 -6 -32z" fill={t.intact ? WAX[(i + 2) % 6] : "#cfc9e2"} />
        <path d={`M${STAR}Z`} fill={t.intact ? WAX[i % 6] : "#cfc9e2"} /><circle cx="45" cy="45" r="24" fill="#fff" />
        {t.intact ? <path d="M34 46l8 9 15 -19" fill="none" strokeWidth="6" /> : <path d="M34 34l22 22M56 34l-22 22" fill="none" strokeWidth="6" />}
      </svg>
      <div><b>{t.table}</b><span>{t.rows.toLocaleString("en-IN")} rows</span><code title={t.digest}>{t.digest.slice(0, 12)}</code><span className="sr-only">{t.intact ? "seal unbroken" : "seal broken"}</span></div>
    </li>
  );
}

export default function Proof() {
  const d = useDesk();
  const [seals, setSeals] = useState<Integrity | null>(null);
  const [busy, setBusy] = useState(false);
  const [tries, setTries] = useState<{ title: string; r: QueryResult; after: Integrity }[]>([]);
  const [perf, setPerf] = useState<Performance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const admin = d.user.role === "Admin";
  const label = LABEL[d.backend] ?? d.backend;

  const check = useCallback(async () => {
    setBusy(true);
    try { setSeals(await api.integrity(d.user.username, d.backend)); setError(null); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }, [d.user.username, d.backend]);
  useEffect(() => { setSeals(null); void check(); }, [check]);
  useEffect(() => { api.performance(d.user.username).then(setPerf).catch(() => undefined); }, [d.user.username]);

  const attack = async (a: (typeof ATTACKS)[number]) => {
    try {
      const r = await api.query(d.user.username, d.backend, a.sql);
      const after = await api.integrity(d.user.username, d.backend);
      setSeals(after);
      setTries((t) => [{ title: a.title, r, after }, ...t].slice(0, 4));
    } catch (e) { setError(message(e)); }
  };

  return (
    <>
      <Stage title="Nothing stored has changed" art={art} actions={<Btn look="ink" onClick={() => void check()} disabled={busy}><Icon.lens /> {busy ? "Reading every row" : "Check the seals"}</Btn>}>
        Kavach masks values on their way out and never writes. Each table is sealed with a fingerprint of every row in it. Go on, try to break one.
      </Stage>
      <div className="body">
      {error && <Notice level="block" title="Couldn't check">{error}</Notice>}

      <Sheet className="seals" label="Seals">
        <div className="seals__say" aria-live="polite">
          {seals ? <Says mood={seals.intact ? "proud" : "stop"} size={130} tone={seals.intact ? undefined : "bad"}><b>{seals.intact ? "Every seal is unbroken." : "A seal is broken."}</b><br />{seals.rows.toLocaleString("en-IN")} rows in {label}, read again in {seals.elapsed_ms} ms and compared with {new Date(seals.baseline_at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.</Says>
            : <Says mood="look" size={130}>Reading every row of {label}.</Says>}
        </div>
        <ul className="seals__list">{seals?.tables.map((t, i) => <Seal key={t.table} t={t} i={i} />)}</ul>
      </Sheet>

      <div className="proof__two">
        <Sheet className="attack" label="Try to change something">
          <h2>Go on, try to change something</h2>
          <p className="fine">Each one is really sent, as {d.user.display_name}. Then every row is read again and the seals are compared.</p>
          <ul>{ATTACKS.map((a) => <li key={a.title}><button type="button" onClick={() => void attack(a)}><b>{a.title}</b><code>{a.sql}</code></button></li>)}</ul>
          <div className="stack" aria-live="polite">
            {tries.map((t) => <Notice key={t.r.audit_id} level={t.after.intact ? "ok" : "block"} title={`${t.title}: ${t.r.ok ? "it ran" : "refused"}`}>{t.r.error?.message} Afterwards: {t.after.rows.toLocaleString("en-IN")} rows read, {t.after.tables.filter((x) => x.intact).length} of {t.after.tables.length} seals unbroken.</Notice>)}
          </div>
        </Sheet>
        <Speed perf={perf} />
      </div>

      <Sheet flat className="takeaway" label="Take it with you">
        <h2>Take it with you</h2>
        <ul>
          <li><b>Compliance report</b><span>Catalog, rules, refusals, seals, and how they map to DPDP, RBI, PCI DSS, GDPR and HIPAA.</span>{admin ? <ReportButton /> : <span className="fine">Only Admins can open it.</span>}</li>
          <li><b>Postman collection</b><span>Every endpoint, with all three badges and checks on each answer.</span><a className="btn btn--plain" href="/kavach.postman_collection.json" download>Download</a></li>
          <li><b>API reference</b><span>Written by the server itself, and you can try calls on the page. Needs the internet.</span><a className="btn btn--plain" href="/docs" target="_blank" rel="noreferrer">Open</a></li>
          <li><b>Command line</b><span>The same engine, no browser.</span><code>kavach query --as support "SELECT * FROM cards"</code></li>
          {admin && d.meta.demo && <li><b>Fresh start</b><span>Default rules, empty audit trail, no open requests. The bank's data was never changed, so there is nothing to restore there.</span><Reset onDone={() => { setTries([]); void check(); }} /></li>}
        </ul>
      </Sheet>
      </div>
    </>
  );
}

/** The report is fetched with the badge in a header, then opened from memory: no token ever sits in an address. */
function ReportButton() {
  const d = useDesk();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = async () => {
    const tab = window.open("", "_blank");        // opened during the click, so it isn't blocked, then filled in
    setBusy(true);
    setError(null);
    try {
      const url = URL.createObjectURL(new Blob([await api.report(d.user.username, d.backend)], { type: "text/html" }));
      if (tab) tab.location.href = url;
      else Object.assign(document.createElement("a"), { href: url, download: "kavach-compliance-report.html" }).click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      tab?.close();
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };
  return <span className="glass__buttons"><Btn onClick={() => void open()} disabled={busy}>{busy ? "Writing it" : "Open the report"}</Btn>{error && <span className="fine">{error}</span>}</span>;
}

function Reset({ onDone }: { onDone: () => void }) {
  const d = useDesk();
  const [step, setStep] = useState<"idle" | "sure" | "busy" | "done">("idle");
  if (step === "done") return <span className="needed"><Icon.tick />Done</span>;
  if (step === "idle") return <Btn onClick={() => setStep("sure")}>Reset the demo</Btn>;
  return (
    <span className="glass__buttons">
      <Btn look="ink" disabled={step === "busy"} onClick={async () => { setStep("busy"); await api.resetDemo(d.user.username); setStep("done"); onDone(); }}>{step === "busy" ? "Resetting" : "Yes, clear the audit trail"}</Btn>
      {step === "sure" && <Btn look="quiet" onClick={() => setStep("idle")}>Keep it</Btn>}
    </span>
  );
}

function Speed({ perf }: { perf: Performance | null }) {
  const load = perf?.load_test;
  const live = Object.entries(perf?.live ?? {});
  const top = Math.max(1, ...Object.values(load?.backends ?? {}).map((b) => b.p95), ...live.map(([, b]) => b.p95));
  const bars = (rows: [string, { p50: number; p95: number }][]) => (
    <dl className="speed">
      {rows.map(([k, b]) => (
        <div key={k}><dt>{LABEL[k] ?? k}</dt><dd><span className="speed__track"><span className="speed__p95" style={{ width: `${(b.p95 / top) * 100}%` }} /><span className="speed__p50" style={{ width: `${(b.p50 / top) * 100}%` }} /></span><span>{Math.round(b.p50)} ms, slowest 5% over {Math.round(b.p95)} ms</span></dd></div>
      ))}
    </dl>
  );
  return (
    <Sheet className="speedsheet" label="Speed">
      <h2>Fast enough to leave on</h2>
      {live.length > 0 && <><h3>On this computer, so far</h3>{bars(live.map(([k, b]) => [k, b]))}</>}
      {load ? <><h3>Under load: {load.users} people at once for {load.seconds} seconds</h3>{bars(Object.entries(load.backends))}
        <p className="fine">{load.requests.toLocaleString("en-IN")} questions, {load.errors} errors, {load.rps} a second. Measured {load.when}. Times include masking.</p></>
        : <p className="fine">No load test on file. Run scripts/load_test.py.</p>}
    </Sheet>
  );
}
