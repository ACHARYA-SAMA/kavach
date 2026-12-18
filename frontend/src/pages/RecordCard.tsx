import { useCallback, useEffect, useRef, useState } from "react";
import { api, RULE_WORD, type ColumnView, type Grant, type RoleView } from "../api";
import { message, useDesk } from "../desk";
import { Btn, Icon, Notice } from "../toon/bits";
import { Value } from "../toon/Value";

/** The key that points at this record for a masked column: a clear customer_id, or the table's own key. */
function keyFor(col: ColumnView, cols: ColumnView[], row: unknown[], schema: Record<string, string[]>) {
  const src = col.sources.length === 1 && !col.derived ? col.sources[0] : null;
  if (!src) return null;
  const own = (schema[src.table] ?? []).map((c) => c.toLowerCase());
  const pk = own[0];
  for (const name of [pk, "customer_id"]) {
    const at = cols.findIndex((c) => c.strategy === "CLEAR" && c.sources.length === 1 && !c.derived && c.sources[0].column.toLowerCase() === name && (name === "customer_id" || c.sources[0].table === src.table));
    if (at >= 0 && own.includes(name) && row[at] !== null) return { table: src.table, column: src.column, key_column: name, key_value: String(row[at]) };
  }
  return null;
}
const same = (g: Grant, backend: string, k: NonNullable<ReturnType<typeof keyFor>>) =>
  g.backend === backend && g.table.toLowerCase() === k.table.toLowerCase() && g.column.toLowerCase() === k.column.toLowerCase() && g.key_value === k.key_value;

/** One record on an index card. Support and branch staff can ask here to see a single covered field: break the glass. */
export default function RecordCard({ view, row, focus, onClose }: { view: RoleView; row: number; focus: number | null; onClose: () => void }) {
  const d = useDesk();
  const box = useRef<HTMLDialogElement>(null);
  const [asking, setAsking] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [grants, setGrants] = useState<Grant[]>([]);
  const [shown, setShown] = useState<Record<number, { value: unknown; until: number; id: number }>>({});
  const [error, setError] = useState<string | null>(null);
  const cols = view.columns ?? [];
  const values = view.rows?.[row] ?? [];
  const support = ["Support", "Teller", "Manager"].includes(d.user.role);

  const load = useCallback(() => {
    if (support) api.glass(d.user.username).then((g) => {
      setGrants(g.requests);
      setShown((s) => Object.fromEntries(Object.entries(s).filter(([, v]) => g.requests.some((x) => x.id === v.id && x.status === "approved"))));
    }).catch(() => undefined);
  }, [support, d.user.username]);
  useEffect(() => { box.current?.showModal(); load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  useEffect(() => {
    if (focus !== null && support && keyFor(cols[focus], cols, values, d.schema)) setAsking(focus);
    // opened on one field: start there
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    const t = setInterval(() => setShown((s) => Object.fromEntries(Object.entries(s).filter(([, v]) => v.until * 1000 > Date.now()))), 1000);
    return () => clearInterval(t);
  }, []);

  const send = async (i: number) => {
    const k = keyFor(cols[i], cols, values, d.schema);
    if (!k) return;
    try {
      await api.askGlass(d.user.username, { ...k, backend: d.backend, reason, purpose: d.purpose });
      setAsking(null); setReason(""); setError(null); load();
    } catch (e) { setError(message(e)); }
  };
  const reveal = async (i: number, id: number) => {
    try {
      const r = await api.revealGlass(d.user.username, id);
      setShown((s) => ({ ...s, [i]: { value: r.value, until: r.expires_at, id } }));
      setError(null);
    } catch (e) { setError(message(e)); }
  };

  return (
    <dialog ref={box} className="card" onClose={onClose} onClick={(e) => e.target === box.current && box.current?.close()} aria-labelledby="card-title">
      <div className="card__in" data-role={d.user.role}>
        <div className="card__head"><h2 id="card-title">Record {row + 1}</h2><Btn look="quiet" onClick={() => box.current?.close()} aria-label="Close the record"><Icon.cross /></Btn></div>
        {error && <Notice level="block" title="Not done">{error}</Notice>}
        <dl>
          {cols.map((c, i) => {
            const hidden = c.strategy !== "CLEAR" && values[i] !== null;
            const k = support && hidden ? keyFor(c, cols, values, d.schema) : null;
            const g = k && grants.find((x) => same(x, d.backend, k) && (x.status === "pending" || x.status === "approved"));
            return (
              <div key={i} className="card__row" data-focus={focus === i || undefined}>
                <dt>{c.name}{hidden && <small>{RULE_WORD[c.strategy]}{c.reason ? `, ${c.reason}` : ""}</small>}</dt>
                <dd>
                  {shown[i] ? <span className="unmasked"><b>{String(shown[i].value ?? "empty")}</b><small>Covered again at {new Date(shown[i].until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</small></span>
                    : <Value value={values[i]} strategy={c.strategy} spans={view.spans?.[`${row}:${i}`]} kind={c.kind} />}
                  {hidden && !shown[i] && (g?.status === "approved" ? <Btn look="role" onClick={() => void reveal(i, g.id)}>Show it</Btn>
                    : g ? <span className="waiting"><Icon.clock /> Waiting for an Admin</span>
                    : k && asking !== i ? <Btn look="quiet" onClick={() => { setAsking(i); setError(null); }}><Icon.lock /> Ask to see</Btn> : null)}
                  {asking === i && (
                    <form className="card__ask" onSubmit={(e) => { e.preventDefault(); void send(i); }}>
                      <label htmlFor="why">Why do you need this one field? An Admin will read it, and so will the auditor.</label>
                      <textarea id="why" autoFocus rows={2} minLength={15} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Caller lost their phone and needs the old number blocked" />
                      <div><button type="submit" className="btn btn--role">Send request</button><Btn look="quiet" onClick={() => setAsking(null)}>Never mind</Btn></div>
                    </form>
                  )}
                </dd>
              </div>
            );
          })}
        </dl>
        {support && cols.some((c) => c.strategy !== "CLEAR") && !cols.some((c) => c.strategy !== "CLEAR" && keyFor(c, cols, values, d.schema)) &&
          <p className="fine">To ask for a covered field, add customer_id to your question so the request can point at one person.</p>}
        {support && <p className="fine">A yes lasts 15 minutes, for this field of this record only. Requests are on the Access page.</p>}
        {d.user.role === "Analyst" && <p className="fine">Analysts work with patterns, so single fields are never uncovered for this badge.</p>}
      </div>
    </dialog>
  );
}
