import { useCallback, useEffect, useState } from "react";
import { api, ROLE_INFO, ROLES, RULE_WORD, STRATEGY_INFO, TAG_INFO, TAGS, type Policy, type Preview, type Role, type Tag } from "../api";
import art from "../art/rules.svg";
import { message, useDesk } from "../desk";
import { Broken, Btn, Icon, Looking, Notice, Seg, TagChip } from "../toon/bits";
import { Portrait } from "../toon/Portrait";
import { Sheet } from "../toon/shapes";
import { Stage } from "../toon/Stage";
import { Value } from "../toon/Value";

export default function Rules() {
  const d = useDesk();
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [choices, setChoices] = useState<string[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [changed, setChanged] = useState<{ tag: Tag; role: Role; from: Preview[Tag]["roles"][Role] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const admin = d.user.role === "Admin";

  const load = useCallback(async () => {
    try {
      const [p, v] = await Promise.all([api.policy(d.user.username), api.preview(d.user.username)]);
      setPolicy(p.policy); setChoices(p.strategies); setPreview(v); setError(null);
    } catch (e) { setError(message(e)); }
  }, [d.user.username]);
  useEffect(() => { void load(); }, [load]);

  if (error && !policy) return <Broken what="The rules didn't load." why={error} retry={() => void load()} />;
  if (!policy || !preview) return <Looking what="Fetching the rules" />;

  const change = async (tag: Tag, role: Role, strategy: string) => {
    const from = preview[tag].roles[role];
    try { await api.setPolicy(d.user.username, tag, role, strategy); await load(); setChanged({ tag, role, from }); }
    catch (e) { setError(message(e)); }
  };

  return (
    <>
      <Stage title="Who sees what" art={art} actions={admin ? <Btn onClick={async () => { try { await api.resetPolicy(d.user.username); setChanged(null); setError(null); await load(); } catch (e) { setError(message(e)); } }}>Restore the default rules</Btn> : undefined}>
        One rule for each kind of data and each badge. A change works from the very next question, on every database, and no stored value is touched.
      </Stage>
      <div className="body">
        {!admin && <Notice level="info" title="Only Admins can change these">You can see what every badge gets.</Notice>}
        {error && <Notice level="block" title="That change wasn't saved">{error}</Notice>}

        <div className="board" role="table" aria-label="Masking rules">
          <div className="board__row board__row--head" role="row">
            <span role="columnheader"><span className="sr-only">Kind of data</span></span>
            {ROLES.map((r) => <span key={r} role="columnheader" data-role={r} className="board__role">{(() => { const who = d.users.find((u) => u.role === r); return who && <Portrait user={who} size={56} />; })()}<span><b>{r}</b>{ROLE_INFO[r].sees}</span></span>)}
          </div>
          {TAGS.map((t) => (
            <div key={t} className="board__row" role="row">
              <div role="rowheader" className="board__kind"><TagChip tag={t} /><p>{TAG_INFO[t].blurb}</p></div>
              {ROLES.map((r) => {
                const p = preview[t].roles[r];
                const was = changed?.tag === t && changed.role === r ? changed.from : null;
                return (
                  <div key={r} role="cell" className="rule" data-role={r} data-changed={!!was || undefined}>
                    <select className="select" value={policy[t][r]} disabled={!admin} onChange={(e) => void change(t, r, e.target.value)} aria-label={`${t} for ${r}`} title={STRATEGY_INFO[policy[t][r]]}>
                      {choices.filter((s) => s !== "SCRUB" || t === "FREE_TEXT_PII").map((s) => <option key={s} value={s}>{RULE_WORD[s]}</option>)}
                    </select>
                    <div className="rule__show" aria-live="polite">
                      {was && <><span className="rule__was"><Value value={was.value} strategy={was.strategy} spans={was.spans} kind={preview[t].kind} /></span><span className="rule__now">now</span></>}
                      <Value key={p.strategy} value={p.value} strategy={p.strategy} spans={p.spans} kind={preview[t].kind} />
                    </div>
                  </div>
                );
              })}
            </div>
          ))}
        </div>

        <Sheet className="purposes" label="Purposes">
          <h2>And why they're asking</h2>
          <p>A badge says who you are. A purpose says what you need today, and Kavach redacts the rest. A purpose can only take away, never add. That is the purpose limitation in India's Digital Personal Data Protection Act, 2023.</p>
          <div className="scroll" tabIndex={0} role="region" aria-label="Purposes and the data they need">
            <table className="data purposes__table">
              <thead><tr><th scope="col">Purpose</th><th scope="col">Open to</th>{TAGS.map((t) => <th key={t} scope="col"><TagChip tag={t} /></th>)}</tr></thead>
              <tbody>
                {d.meta.purposes.map((p) => (
                  <tr key={p.key}>
                    <th scope="row">{p.label}<small>{p.why}</small></th><td>{p.roles.join(", ")}</td>
                    {TAGS.map((t) => <td key={t}>{p.needs.includes(t) ? <span className="needed"><Icon.tick />as the badge allows</span> : <span className="redacted">redacted</span>}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Sheet>
        {admin && <Export />}
      </div>
    </>
  );
}

function Export() {
  const d = useDesk();
  const [role, setRole] = useState<Role>("Support");
  const [ddl, setDdl] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.views(d.user.username, d.backend, role).then((t) => { setDdl(t); setError(null); }).catch((e) => setError(message(e)));
  }, [d.user.username, d.backend, role]);
  return (
    <Sheet flat className="export" label="The same rules as database views">
      <div className="export__head">
        <div><h2>Take the rules into the database too</h2><p className="fine">A second layer for the database team: one masked view per table. Views can't trace queries or scrub free text, so use them alongside Kavach.</p></div>
        <Seg label="Badge" value={role} onChange={setRole} options={ROLES.map((r) => ({ key: r, text: r }))} />
        <Btn onClick={async () => {
          try { await navigator.clipboard.writeText(ddl); setCopied(true); setTimeout(() => setCopied(false), 1500); }
          catch { const pre = document.querySelector(".export pre"); if (pre) getSelection()?.selectAllChildren(pre); }
        }}><Icon.copy /> {copied ? "Copied" : "Copy SQL"}</Btn>
      </div>
      {error ? <Notice level="warn" title="Can't write the views">{error}</Notice> : <pre tabIndex={0}>{ddl}</pre>}
    </Sheet>
  );
}
