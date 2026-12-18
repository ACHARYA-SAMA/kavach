import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type Assignment, type Grant, type TempPassword } from "../api";
import art from "../art/access.svg";
import { message, useDesk } from "../desk";
import { Broken, Btn, Empty, Icon, Looking, Notice, Stamp } from "../toon/bits";
import { Portrait } from "../toon/Portrait";
import { Qr } from "../toon/Code";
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

/** The second authenticator entry. Its codes approve staff sign-ins and nothing else, so reading one out never hands
    over the Admin's own sign-in. */
function Approvals() {
  const d = useDesk();
  const [qr, setQr] = useState<{ link: string; qr: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const show = async () => { try { setError(null); setQr(await api.approvals(d.user.username)); } catch (e) { setError(message(e)); } };
  return (
    <div className="team__approvals">
      <p className="fine">Read staff the code on a second entry, <b>Kavach approvals</b>, never your sign-in code: a sign-in code would let them sign in as you. Add it once.</p>
      {qr ? <>
        <Qr rows={qr.qr} label={`QR code that adds Kavach approvals for ${d.user.username} to an authenticator app`} />
        <p className="fine"><a href={qr.link}>Open in an authenticator on this device</a> · <button type="button" className="desk__link" onClick={() => setQr(null)}>Hide it</button></p>
      </> : <Btn onClick={() => void show()}><Icon.key /> Add Kavach approvals to my authenticator</Btn>}
      {error && <Notice level="block" title="Not done">{error}</Notice>}
    </div>
  );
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
          ? `Support and branch staff can ask to see one masked field of one person, with a reason. Your yes lasts ${minutes} minutes, and every look goes into the audit trail.`
          : d.user.role === "Manager"
            ? `Your Tellers' requests come to you: your yes lasts ${minutes} minutes. Your own go to an Admin. Every look goes into the audit trail.`
          : d.user.role !== "Analyst"
            ? `When a problem can't be solved with the masks on, open a record on the Ask page, choose the field and say why. ${d.user.role === "Teller" ? "Your Manager or an Admin" : "An Admin"} decides.`
            : "This is for Support and branch staff. Analysts work with patterns, so single fields are never unmasked for this badge."}
      </Stage>
      <div className="body">
      {error && <Notice level="block" title="Not done">{error}</Notice>}
      {list.length === 0 ? (
        <Empty><p><b>No requests.</b> {admin ? "Nobody has needed to break the glass." : "Nothing asked yet."}</p>{!admin && d.user.role !== "Analyst" && <Btn look="role" onClick={() => { d.go("query"); void d.play("identity"); }}>Open a customer's record</Btn>}</Empty>
      ) : (
        <ul className="glass">
          {list.map((g) => {
            // someone since removed from the staff file still has their requests on record
            const person = d.users.find((u) => u.username === g.username) ?? { username: g.username, display_name: g.username, role: "Support" as const, email: "" };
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
                  {g.can_decide && g.status === "pending" && (
                    <>
                      <input className="input" aria-label={`Note to ${who}`} placeholder="Note, if you like" value={notes[g.id] ?? ""} onChange={(e) => setNotes({ ...notes, [g.id]: e.target.value })} />
                      <div className="glass__buttons">
                        <Btn look="role" onClick={() => void act(() => api.decideGlass(d.user.username, g.id, true, notes[g.id] ?? ""))}>Allow {minutes} minutes</Btn>
                        <Btn onClick={() => void act(() => api.decideGlass(d.user.username, g.id, false, notes[g.id] ?? ""))}>Say no</Btn>
                      </div>
                    </>
                  )}
                  {g.can_decide && g.status === "approved" && <Btn onClick={() => void act(() => api.revokeGlass(d.user.username, g.id))}>Take it back</Btn>}
                  {g.username === d.user.username && g.status === "approved" && (shown[g.id]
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

const until = (ts: number) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });

/** Temporary passwords for the desks, and which customers Support may see. */
function Team() {
  const d = useDesk();
  const admin = d.user.role === "Admin";
  const staff = d.users.filter((u) => u.role !== "Admin");
  const support = d.users.filter((u) => u.role === "Support");
  const [list, setList] = useState<Assignment[] | null>(null);
  const [keys, setKeys] = useState<TempPassword[]>([]);
  const [person, setPerson] = useState(support[0]?.username ?? "");
  const [kind, setKind] = useState<"customer_id" | "ticket_id">("customer_id");
  const [id, setId] = useState("");
  const [made, setMade] = useState<{ username: string; password: string; expires_at: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const a = await api.assignments(d.user.username);
      setList(a.assignments);
      if (admin) setKeys(await api.passwords(d.user.username));
    } catch (e) { setError(message(e)); }
  }, [d.user.username, admin]);
  useEffect(() => { void load(); }, [load]);
  const act = async (f: () => Promise<unknown>) => { try { setError(null); setNote(null); await f(); } catch (e) { setError(message(e)); } await load(); };
  const add = (e: FormEvent) => { e.preventDefault(); void act(async () => { await api.assign(d.user.username, person, { [kind]: id.trim() }); setId(""); }); };
  const name = (u: string) => d.users.find((x) => x.username === u)?.display_name ?? u;
  const cases = list?.filter((a) => a.ticket_id).length ?? 0;

  if (d.user.role === "Teller" || d.user.role === "Manager") {
    return <Sheet className="team" label="Your branch"><h2>Branch {d.user.branch}</h2><p>You see only customers whose home branch is yours, in every question and every total. Nobody else's records can be reached from this badge.</p></Sheet>;
  }
  if (d.user.role === "Analyst" || !list) return null;
  if (!admin) {
    return (
      <Sheet className="team" label="Your customers">
        <h2>Your customers</h2>
        <p>You see only these customers, and the customers of these cases while they are open. Ask the Admin to add one.</p>
        {list.length > 0 ? <ul className="team__list">{list.slice(0, 40).map((a) => <li key={a.id} style={{ ["--i" as string]: a.id % 12 }}><code>{a.customer_id ?? a.ticket_id}</code><span>{a.customer_id ? "customer" : "case, while it's open"}</span></li>)}</ul>
          : <p><b>None yet</b>, so every question comes back empty.</p>}
        {list.length > 40 && <p className="fine">and {list.length - 40} more.</p>}
      </Sheet>
    );
  }
  return (
    <div className="team__two">
      <Sheet className="team" label="Temporary passwords">
        <h2>Temporary passwords</h2>
        <p>For the {staff.map((u) => u.display_name).join(" and ")}. Each lasts {d.meta.temp_password_hours} hours, and every sign-in with it also needs the six digits on your 'Kavach approvals' entry at that moment. Making a new one, or taking one back, signs that person out at once.</p>
        <ul className="team__list">
          {staff.map((u, i) => {
            const live = keys.find((k) => k.username === u.username);
            return (
              <li key={u.username} style={{ ["--i" as string]: i }}>
                <span>{u.display_name}</span>
                <span className="fine">{live ? `works until ${until(live.expires_at)}` : "no password"}</span>
                <span className="team__buttons">
                  <Btn look="role" onClick={() => void act(async () => setMade(await api.makePassword(d.user.username, u.username)))}><Icon.key /> {live ? "Make a new one" : "Make one"}</Btn>
                  {live && <Btn look="quiet" onClick={() => void act(async () => { await api.takeBackPassword(d.user.username, u.username); setMade(null); })}>Take it back</Btn>}
                </span>
              </li>
            );
          })}
        </ul>
        <Approvals />
        {made && (
          <p className="team__code" aria-live="polite">
            <code key={made.password}>{made.password}</code>
            <span>for <b>{made.username}</b>. Shown once: hand it over, then read them the code on your 'Kavach approvals' entry when they sign in.</span>
          </p>
        )}
      </Sheet>
      <Sheet className="team" label="Assigned customers">
        <h2>Who Support may see</h2>
        <p>Support sees only the customers listed here, and the customers of cases listed here while those are open. Nothing else, in any question or total.</p>
        <div className="team__row">
          <Btn look="role" onClick={() => void act(async () => { const r = await api.assignOpenCases(d.user.username, person); setNote(r.assigned ? `${r.assigned} open cases handed over.` : `All ${r.open_cases} open cases were already there.`); })}>Give {name(person).split(" ")[0]} every open case</Btn>
          {note && <span className="fine" aria-live="polite">{note}</span>}
        </div>
        <form className="team__row" onSubmit={add}>
          <select className="select" aria-label="Support person" value={person} onChange={(e) => setPerson(e.target.value)}>{support.map((u) => <option key={u.username} value={u.username}>{u.display_name}</option>)}</select>
          <select className="select" aria-label="What to assign" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}><option value="customer_id">Customer</option><option value="ticket_id">Case</option></select>
          <input className="input input--mono" aria-label={kind === "customer_id" ? "Customer ID" : "Case ID"} placeholder={kind === "customer_id" ? "CIF-..." : "Ticket ID"} value={id} onChange={(e) => setId(e.target.value)} />
          <Btn type="submit" look="role" disabled={!id.trim()}>Assign</Btn>
        </form>
        {error && <Notice level="block" title="Not done">{error}</Notice>}
        {list.length > 0 && (
          <>
            <p className="fine">{list.length - cases} customers and {cases} cases assigned.</p>
            <ul className="team__list">
              {list.filter((a) => a.customer_id).concat(list.filter((a) => a.ticket_id).slice(0, 8)).map((a) => (
                <li key={a.id} style={{ ["--i" as string]: a.id % 12 }}>
                  <span>{name(a.username)}</span><code>{a.customer_id ?? a.ticket_id}</code><span>{a.customer_id ? "customer" : "case"}</span>
                  <Btn look="quiet" onClick={() => void act(() => api.unassign(d.user.username, a.id))}>Remove</Btn>
                </li>
              ))}
            </ul>
          </>
        )}
      </Sheet>
    </div>
  );
}
