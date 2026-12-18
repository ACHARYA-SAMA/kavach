import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, TAG_INFO, TAGS, type Finding, type Tag } from "../api";
import art from "../art/catalog.svg";
import { message, useDesk } from "../desk";
import { Broken, Btn, Icon, Looking, Notice, TagChip } from "../toon/bits";
import { Dhaal } from "../toon/Dhaal";
import { Sheet } from "../toon/shapes";
import { Stage } from "../toon/Stage";
import { kindLabel, Value } from "../toon/Value";

const id = (f: Pick<Finding, "table" | "column">) => `${f.table}.${f.column}`;
const pct = (n: number) => `${Math.round(n * 100)}%`;
const STEP_MS = 28;          // the real scan finishes in about two seconds; the lens replays it at a speed eyes can follow

export default function Catalog() {
  const d = useDesk();
  const [found, setFound] = useState<Finding[] | null>(null);
  const [chosen, setChosen] = useState("transactions.ref_no");
  const [only, setOnly] = useState<Tag | null>(null);
  const [scan, setScan] = useState<{ at: string | null; done: number; total: number } | null>(null);
  const [took, setTook] = useState<{ ms: number; columns: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lens, setLens] = useState<{ x: number; y: number } | null>(null);
  const map = useRef<HTMLDivElement>(null);
  const stop = useRef<() => void>(() => undefined);
  const admin = d.user.role === "Admin";

  const load = useCallback(async () => {
    try { setFound(await api.catalog(d.user.username, d.backend)); setError(null); }
    catch (e) { setError(message(e)); }
  }, [d.user.username, d.backend]);
  useEffect(() => { void load(); return () => stop.current(); }, [load]);

  const start = () => {
    stop.current();
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const queue: Finding[] = [];
    let over = false, seen = 0, total = 120;
    setTook(null); setError(null); setFound([]); setScan({ at: null, done: 0, total });
    const src = new AbortController();
    const finish = () => { clearInterval(tick); src.abort(); setScan(null); setLens(null); void load(); };
    const tick = setInterval(() => {
      const next = calm ? queue.splice(0) : queue.splice(0, 1);
      if (next.length) {
        seen += next.length;
        setFound((f) => [...(f ?? []), ...next]);
        setScan({ at: id(next.at(-1)!), done: seen, total });
      } else if (over) finish();
    }, STEP_MS);
    stop.current = () => { clearInterval(tick); src.abort(); };
    api.scan(d.user.username, d.backend, (ev) => {
      if (ev.type === "start") total = ev.columns as number;
      if (ev.type === "column") queue.push(ev.finding as Finding);
      if (ev.type === "done") { setTook({ ms: ev.elapsed_ms as number, columns: ev.columns as number }); over = true; }
      if (ev.type === "error" || ev.type === "busy") { setError(ev.type === "busy" ? "Someone else is scanning this database right now." : String(ev.message)); over = true; }
    }, src.signal).catch((e) => { if (!over && !src.signal.aborted) { setError(e instanceof Error && e.message ? e.message : "The scan was cut off. Try again."); over = true; } }).finally(() => { over = true; });
  };

  useEffect(() => {
    if (!scan?.at || !map.current) return;
    const el = map.current.querySelector<HTMLElement>(`[data-id="${CSS.escape(scan.at)}"]`);
    if (!el) return;
    const a = map.current.getBoundingClientRect(), b = el.getBoundingClientRect();
    setLens({ x: b.left - a.left + b.width / 2, y: b.top - a.top + b.height / 2 });
  }, [scan?.at]);

  const tables = useMemo(() => {
    const m = new Map<string, Finding[]>();
    (found ?? []).forEach((f) => m.set(f.table, [...(m.get(f.table) ?? []), f]));
    return [...m.entries()];
  }, [found]);
  if (error && !found?.length && !scan) return <Broken what="No catalog to show." why={error} retry={() => void load()} />;
  if (!found) return <Looking what="Fetching the catalog" />;
  const counts = Object.fromEntries(TAGS.map((t) => [t, found.filter((f) => f.tag === t).length])) as Record<Tag, number>;
  const secret = found.filter((f) => f.tag).length;
  const pick = found.find((f) => id(f) === chosen);

  return (
    <>
      <Stage title={`${secret} of ${scan ? scan.total : found.length} columns hold personal data`} art={art}
        actions={admin ? <Btn look="ink" onClick={start} disabled={!!scan}><Icon.lens /> {scan ? `Reading ${scan.done} of ${scan.total}` : "Scan again"}</Btn> : undefined}>
        The scanner reads every column of {d.backends.find((b) => b.key === d.backend)?.label ?? d.backend} twice: its header, even when it's short or in Hindi, and a sample of what's really inside. Then it tags it.{admin ? "" : " Only Admins can rescan or retag."}
      </Stage>
      <div className="body">
      {error && <Notice level="warn" title="Scanner">{error}</Notice>}
      {took && <Notice level="ok" title={`Read ${took.columns} columns in ${(took.ms / 1000).toFixed(1)} seconds`}>{scan ? "Slowed down here so you can watch." : "The rules already use the new tags."}</Notice>}

      <div className="legend" role="group" aria-label="Show only one kind">
        {TAGS.map((t) => (
          <button key={t} type="button" aria-pressed={only === t} onClick={() => setOnly(only === t ? null : t)} style={{ ["--c" as string]: TAG_INFO[t].color }} title={TAG_INFO[t].blurb}>
            <i aria-hidden="true" /><code>{t}</code> <b>{counts[t]}</b>
          </button>
        ))}
      </div>

      <div className="catalog">
        <div className="catalog__map" ref={map}>
          {tables.map(([t, cols]) => (
            <section key={t} className="tablecard" aria-label={t}>
              <h2>{t}</h2>
              <div className="tablecard__cols">
                {cols.map((f) => (
                  <button key={f.column} type="button" data-id={id(f)} className="sticker" data-tag={f.tag || undefined} data-dim={(only && f.tag !== only) || undefined} data-new={scan?.at === id(f) || undefined}
                    aria-pressed={chosen === id(f)} onClick={() => setChosen(id(f))} style={{ ["--c" as string]: f.tag ? TAG_INFO[f.tag as Tag].color : undefined }}>
                    {f.column}<span className="sr-only">, {f.tag ? f.tag : f.status === "REVIEW" ? "needs a person to decide" : "nothing private"}</span>
                  </button>
                ))}
              </div>
            </section>
          ))}
          {lens && <span className="lens" style={{ translate: `${lens.x}px ${lens.y}px` }} aria-hidden="true"><Dhaal mood="look" size={96} /></span>}
        </div>
        <Sheet className="evidence" label="Evidence">
          {pick ? <Evidence f={pick} admin={admin} onTag={async (tag) => {
            try { await api.override(d.user.username, d.backend, pick, tag); await load(); } catch (e) { setError(message(e)); }
          }} /> : <Looking what={scan ? "Looking for clues" : "Choose a column to see why it was tagged"} />}
        </Sheet>
      </div>
      </div>
    </>
  );
}

function Evidence({ f, admin, onTag }: { f: Finding; admin: boolean; onTag: (tag: string) => void }) {
  const e = f.evidence;
  const inside = Object.entries(e.entities ?? {}).slice(0, 5);
  const matches = Object.entries(e.match_rates ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 4);
  const most = Math.max(1, ...inside.map(([, n]) => n));
  return (
    <>
            <h2 className="evidence__name"><small>{f.table}</small>{f.column}</h2>
      <p className="evidence__verdict">{f.tag ? <TagChip tag={f.tag} /> : <b>{f.status === "REVIEW" ? "A person should decide" : "Nothing private"}</b>}
        <span>{f.overridden ? "tagged by a person" : `${pct(f.confidence)} sure`}</span></p>
      {f.tag && <p>{e.label}</p>}
      {!!e.notes?.length && <ul className="clues">{e.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      {!!e.examples?.length && <div><h3>Seen in the sample, covered even here</h3><p className="evidence__seen">{e.examples.map((x, i) => <code key={i}><Value value={x.replace(/…$/, "••••")} strategy="PARTIAL" /></code>)}</p></div>}
      {inside.length > 0 && <Bars title={`Found inside ${pct(e.rows_with_pii ?? 0)} of the texts`} rows={inside.map(([k, n]) => [kindLabel(k), n / most, String(n)])} />}
      {inside.length === 0 && matches.length > 0 && <Bars title="How many sampled values fit each pattern" rows={matches.map(([k, v]) => [kindLabel(k), v, pct(v)])} />}
      <p className="fine">{f.sql_type.toLowerCase()}{e.null_rate ? `, ${pct(e.null_rate)} empty` : ""}, {e.sample_size ?? 0} values read</p>
      {admin && (
        <label className="evidence__tag">Disagree? Tag it yourself
          <select className="select" value={f.tag} onChange={(x) => onTag(x.target.value)}>
            <option value="">Nothing private</option>
            {TAGS.map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
      )}
    </>
  );
}

function Bars({ title, rows }: { title: string; rows: [string, number, string][] }) {
  return (
    <div><h3>{title}</h3>
      <dl className="bars">{rows.map(([k, share, n]) => <div key={k}><dt>{k}</dt><dd><span className="bars__track"><span style={{ width: pct(share) }} /></span>{n}</dd></div>)}</dl>
    </div>
  );
}
