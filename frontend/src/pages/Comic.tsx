import { useEffect, useState } from "react";
import { ROLES, type QueryResult, type Role, type RoleView } from "../api";
import { useDesk } from "../desk";
import { Btn, Empty, Flags } from "../toon/bits";
import { Portrait } from "../toon/Portrait";
import { Value } from "../toon/Value";

function caption(role: Role, v: RoleView | undefined): string {
  if (!v || v.blocked) return "No answer for this badge.";
  if (role === "Admin") return "The whole person.";
  if (v.flags?.some((f) => f.code === "SMALL_GROUP")) return "Too few people to say.";
  if (!v.columns?.some((c) => c.strategy !== "CLEAR")) return "Nothing here to hide.";
  return role === "Support" ? "Enough to help on the phone." : "A pattern, not a person.";
}

/** One record, three badges, side by side like a comic strip. Rows line up across the panels. */
export default function Comic({ result }: { result: QueryResult }) {
  const { users, admin } = useDesk();
  const [n, setN] = useState(0);
  const views = result.views ?? {};
  const base = ROLES.map((r) => views[r]).find((v) => v && !v.blocked);
  const cols = base?.columns ?? [];
  const total = base?.rows?.length ?? 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest(".cm-editor, input, textarea, select, dialog")) return;
      if (e.key === "ArrowRight") setN((x) => Math.min(total - 1, x + 1));
      if (e.key === "ArrowLeft") setN((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [total]);

  if (!total) return <Empty><p>No rows matched, so there is nobody to compare.</p></Empty>;
  return (
    <section className="comic" aria-label="Same record, three badges">
      <div className="comic__head">
        <h2>Same customer, three badges</h2>
        <div className="comic__nav">
          <Btn onClick={() => setN(n - 1)} disabled={n === 0}>Previous</Btn>
          <span aria-live="polite">Record {n + 1} of {total}</span>
          <Btn onClick={() => setN(n + 1)} disabled={n >= total - 1}>Next</Btn>
        </div>
      </div>
      <div className="comic__strip" style={{ ["--rows" as string]: cols.length }}>
        {ROLES.filter((r) => views[r]).map((r, i) => {
          const v = views[r];
          const who = users.find((u) => u.role === r)!;
          return (
            <article key={r} className="panel" data-role={r} style={{ ["--p" as string]: i }} aria-label={`${who.display_name}, ${r}`}>
              <header>
                <Portrait user={who} size={104} plain />
                <div><b>{who.display_name.split(" ")[0]}</b><span>{r}</span></div>
                <p>{caption(r, v)}</p>
              </header>
              {!v || v.blocked ? <div className="panel__blocked"><Flags flags={v?.flags.slice(0, 1) ?? []} /></div> : (
                <dl key={n}>
                  {cols.map((c, ci) => (
                    <div key={ci} style={{ ["--r" as string]: ci }}>
                      <dt>{c.name}</dt>
                      <dd><Value value={v.rows?.[n]?.[ci]} strategy={v.columns?.[ci]?.strategy ?? "CLEAR"} spans={v.spans?.[`${n}:${ci}`]} kind={v.columns?.[ci]?.kind} /></dd>
                    </div>
                  ))}
                </dl>
              )}
            </article>
          );
        })}
      </div>
      <p className="fine">Fetched once as {admin.display_name}, who may see it all, then masked three ways. Arrow keys turn to the next record.</p>
    </section>
  );
}
