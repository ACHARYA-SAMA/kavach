import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type Assignment, type Grant } from "../api";
import art from "../art/access.svg";
import { message, useDesk } from "../desk";
import { Broken, Btn, Empty, Icon, Looking, Notice, Stamp } from "../toon/bits";
import { Portrait } from "../toon/Portrait";
import { Sheet } from "../toon/shapes";
import { Stage } from "../toon/Stage";

const INK: Record<Grant["status"], string> = { pending: "var(--warn)", approved: "var(--good)", denied: "var(--bad)", expired: "var(--ink-3)", revoked: "var(--bad)" };
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

function Left({ until }: { until: number }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(t); }, []);
  const s = Math.max(0, Math.round(until - now));
  return <span className="glass__left"><Icon.clock /> {s ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} left` : "time's up"}</span>;
}

/** Break-glass: Support asks, an Admin decides, the clock runs, the diary remembers. */
export default function Access() {
  const d = useDesk();
  const [list, setList] = useState<Grant[] | null>(null);
  const [minutes, setMinutes] = useState(15);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [shown, setShown] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const admin = d.user.role === "Admin";

  const load = useCallback(() => api.glass(d.user.username).then((g) => { setList(g.requests); setMinutes(g.minutes); }).catch((e) => setError(message(e))), [d.user.username]);
  useEffect(() => { void load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  const act = async (f: () => Promise<unknown>) => { try { setError(null); await f(); } catch (e) { setError(message(e)); } await load(); };

  if (!list) return error ? <Broken what="The desk is closed." why={error} retry={() => void load()} /> : <Looking what="Opening the desk" />;
  return (
    <>
      <Stage title="Break glass in an emergency" art={art}>
        {admin
          ? `Support can ask to see one masked field of one person, with a reason. Your yes lasts ${minutes} minutes, and every look goes into the audit trail.`
          : d.user.role === "Support"
            ? "When a caller's problem can't be solved with the masks on, open a record on the Ask page, choose the field and say why. An Admin decides."
            : "This is for Support. Analysts work with patterns, so single fields are never unmasked for this badge."}
      </Stage>
      <div className="body">
      {error && <Notice level="block" title="Not done">{error}</Notice>}
      {list.length === 0 ? (
        <Empty><p><b>No requests.</b> {admin ? "Nobody has needed to break the glass." : "Nothing asked yet."}</p>{d.user.role === "Support" && <Btn look="role" onClick={() => { d.go("query"); void d.play("identity"); }}>Open a customer's record</Btn>}</Empty>
      ) : (
        <ul className="glass">
          {list.map((g) => {
            const person = d.users.find((u) => u.username === g.username)!;
            const who = person.display_name;
            return (
              <li key={g.id} data-status={g.status}>
                <div className="glass__what">
                  <p className="glass__who"><Portrait user={person} size={44} /><span><b>{who}</b> asked at {clock(g.requested_at)} to see</span></p>
                  <h2>{g.column}<small>{g.table}, {g.key_value ? `${g.key_column} ${g.key_value}` : `record ${g.key_digest}`}</small></h2>
                  <blockquote>{g.reason}</blockquote>
                </div>
                <div className="glass__do">
                  <Stamp color={INK[g.status]}>{g.status}</Stamp>
                  {g.status === "approved" && g.expires_at && <Left until={g.expires_at} />}
                  {g.decided_by && <p className="fine">by {d.users.find((u) => u.username === g.decided_by)?.display_name ?? g.decided_by}{g.note ? `: ${g.note}` : ""}. Seen {g.reveals} {g.reveals === 1 ? "time" : "times"}.</p>}
                  {admin && g.status === "pending" && (
                    <>
                      <input className="input" aria-label={`Note to ${who}`} placeholder="Note, if you like" value={notes[g.id] ?? ""} onChange={(e) => setNotes({ ...notes, [g.id]: e.target.value })} />
                      <div className="glass__buttons">
                        <Btn look="role" onClick={() => void act(() => api.decideGlass(d.user.username, g.id, true, notes[g.id] ?? ""))}>Allow {minutes} minutes</Btn>
                        <Btn onClick={() => void act(() => api.decideGlass(d.user.username, g.id, false, notes[g.id] ?? ""))}>Say no</Btn>
                      </div>
                    </>
                  )}
                  {admin && g.status === "approved" && <Btn onClick={() => void act(() => api.revokeGlass(d.user.username, g.id))}>Take it back</Btn>}
                  {!admin && g.status === "approved" && (shown[g.id]
                    ? <p className="unmasked"><b>{shown[g.id]}</b></p>
                    : <Btn look="role" onClick={() => void act(async () => { const r = await api.revealGlass(d.user.username, g.id); setShown((s) => ({ ...s, [g.id]: String(r.value ?? "empty") })); })}>Show it</Btn>)}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <Team />
      </div>
    </>
  );
}

/** Who may sign in, and which customers Support may see outside demo mode. */
function Team() {
  const d = useDesk();
  const admin = d.user.role === "Admin";
  const support = d.users.filter((u) => u.role === "Support");
  const [list, setList] = useState<Assignment[] | null>(null);
  const [enforced, setEnforced] = useState(false);
  const [person, setPerson] = useState(support[0]?.username ?? "");
  const [kind, setKind] = useState<"customer_id" | "ticket_id">("customer_id");
  const [id, setId] = useState("");
  const [invitee, setInvitee] = useState(d.users[0]?.username ?? "");
  const [code, setCode] = useState<{ username: string; setup_code: string; minutes: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => api.assignments(d.user.username).then((a) => { setList(a.assignments); setEnforced(a.enforced); }).catch((e) => setError(message(e))), [d.user.username]);
  useEffect(() => { void load(); }, [load]);
  const act = async (f: () => Promise<unknown>) => { try { setError(null); await f(); } catch (e) { setError(message(e)); } await load(); };
  const add = (e: FormEvent) => { e.preventDefault(); void act(async () => { await api.assign(d.user.username, person, { [kind]: id.trim() }); setId(""); }); };
  const name = (u: string) => d.users.find((x) => x.username === u)?.display_name ?? u;

  if (d.user.role === "Analyst" || !list) return null;
  if (!admin) {
    return (
      <Sheet className="team" label="Your customers">
        <h2>Your customers</h2>
        <p>{enforced ? "You see only these customers, and the customers of these open cases. Ask an Admin to add one." : "Demo mode: Support sees every customer, so the three badges can be compared on the same rows. Outside demo mode you would see only the ones an Admin assigns to you."}</p>
        {list.length > 0 && <ul className="team__list">{list.map((a) => <li key={a.id} style={{ ["--i" as string]: a.id % 12 }}><code>{a.customer_id ?? a.ticket_id}</code><span>{a.customer_id ? "customer" : "case, while it's open"}</span></li>)}</ul>}
      </Sheet>
    );
  }
  return (
    <div className="team__two">
      <Sheet className="team" label="Authenticators">
        <h2>Set up someone's authenticator</h2>
        <p>Make a one-time setup code and hand it over in person. They type it on the sign-in page, scan the QR code with their phone, and from then on sign in with the six digits it shows.</p>
        <div className="team__row">
          <select className="select" aria-label="Who it's for" value={invitee} onChange={(e) => { setInvitee(e.target.value); setCode(null); }}>{d.users.map((u) => <option key={u.username} value={u.username}>{u.display_name}, {u.role}</option>)}</select>
          <Btn look="role" onClick={() => void act(async () => setCode(await api.invite(d.user.username, invitee)))}><Icon.lock /> Make a setup code</Btn>
        </div>
        {code && <p className="team__code" aria-live="polite"><code key={code.setup_code}>{code.setup_code}</code><span>for {name(code.username)}. Works once, for {code.minutes} minutes.</span></p>}
      </Sheet>
      <Sheet className="team" label="Assigned customers">
        <h2>Who Support may see</h2>
        <p>{enforced ? "Support sees only the customers listed here, and the customers of open cases listed here. Nothing else, in any query." : "Demo mode is on, so Support sees every customer. Outside demo mode, only what is listed here."}</p>
        <form className="team__row" onSubmit={add}>
          <select className="select" aria-label="Support person" value={person} onChange={(e) => setPerson(e.target.value)}>{support.map((u) => <option key={u.username} value={u.username}>{u.display_name}</option>)}</select>
          <select className="select" aria-label="What to assign" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}><option value="customer_id">Customer</option><option value="ticket_id">Open case</option></select>
          <input className="input input--mono" aria-label={kind === "customer_id" ? "Customer ID" : "Case ID"} placeholder={kind === "customer_id" ? "CIF-..." : "Ticket ID"} value={id} onChange={(e) => setId(e.target.value)} />
          <Btn type="submit" look="role" disabled={!id.trim()}>Assign</Btn>
        </form>
        {error && <Notice level="block" title="Not done">{error}</Notice>}
        {list.length > 0 && (
          <ul className="team__list">
            {list.map((a) => (
              <li key={a.id} style={{ ["--i" as string]: a.id % 12 }}>
                <span>{name(a.username)}</span><code>{a.customer_id ?? a.ticket_id}</code><span>{a.customer_id ? "customer" : "case"}</span>
                <Btn look="quiet" onClick={() => void act(() => api.unassign(d.user.username, a.id))}>Remove</Btn>
              </li>
            ))}
          </ul>
        )}
      </Sheet>
    </div>
  );
}
