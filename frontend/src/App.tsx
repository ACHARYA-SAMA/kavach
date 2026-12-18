import { lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ROLE_INFO, ROLES, SIGNED_OUT, type Meta, type User } from "./api";
import { DeskProvider, message, PAGES, useDesk } from "./desk";
import { Broken, Btn, Icon, Looking, PageGuard, Seg } from "./toon/bits";
import { Dhaal } from "./toon/Dhaal";
import { Portrait } from "./toon/Portrait";
import { Wave } from "./toon/shapes";
import Cover from "./pages/Cover";
import Ask from "./pages/Ask";

const Tour = lazy(() => import("./Tour"));

const PAGE = {
  query: Ask,
  scanner: lazy(() => import("./pages/Catalog")),
  policy: lazy(() => import("./pages/Rules")),
  access: lazy(() => import("./pages/Access")),
  audit: lazy(() => import("./pages/Audit")),
  integrity: lazy(() => import("./pages/Proof")),
};

export default function App() {
  const [boot, setBoot] = useState<{ users: User[]; meta: Meta } | null>(null);
  const [here, setHere] = useState<User[]>([]);          // everyone signed in on this device
  const [user, setUser] = useState<User | null>(null);   // the one whose badge the page wears
  const [adding, setAdding] = useState(false);           // signing someone else in, the others stay signed in
  const [error, setError] = useState<string | null>(null);

  const start = useCallback(() => {
    setError(null);
    api.meta().then(async (meta) => {
      // every stored session is asked about: one that ran out or was taken back is dropped here
      const live = (await Promise.all(api.signedInHere().map((n) => api.me(n).catch(() => null)))).filter((u): u is User => !!u);
      const users = live.length ? await api.users(live[0].username).catch(() => []) : [];
      setBoot({ users, meta });
      setHere(live);
      setUser(live.find((u) => u.username === sessionStorage.getItem("kavach.user")) ?? live[0] ?? null);
    }).catch((e) => setError(message(e)));
  }, []);
  useEffect(start, [start]);
  useEffect(() => {
    const out = (e: Event) => {
      const name = (e as CustomEvent<string>).detail;
      setHere((h) => h.filter((u) => u.username !== name));
      setUser((cur) => (cur?.username === name ? null : cur));
    };
    addEventListener(SIGNED_OUT, out);
    return () => removeEventListener(SIGNED_OUT, out);
  }, []);

  const wear = (u: User) => { sessionStorage.setItem("kavach.user", u.username); setUser(u); setAdding(false); };
  const signedIn = async (u: User) => {
    try {
      const users = boot?.users.length ? boot.users : await api.users(u.username);
      setBoot((b) => b && { ...b, users });
      setHere((h) => [...h.filter((x) => x.username !== u.username), u]);
      wear(u);
      scrollTo(0, 0);
    } catch (e) {
      setError(message(e));
    }
  };
  const signOut = (u: User) => {
    void api.signOut(u.username);
    const rest = here.filter((x) => x.username !== u.username);
    setHere(rest);
    if (rest.length) wear(rest[0]);       // the next person signed in here, usually the Admin, carries on
    else { sessionStorage.removeItem("kavach.sql"); setUser(null); }
  };

  if (error && !boot) return <Broken what="Can't reach the Kavach server." why={`${error}. Is it running on port 8765?`} retry={start} />;
  if (!boot) return <Looking what="Waking Dhaal up" />;
  if (!user || adding) {
    return <Cover meta={boot.meta} here={here} error={error} onSignedIn={(u) => void signedIn(u)} onBack={user ? () => setAdding(false) : undefined} onContinue={wear} />;
  }
  return (
    <DeskProvider users={boot.users} meta={boot.meta} user={user} onWear={wear} onSignOut={() => signOut(user)}>
      <Shell here={here} onAdd={() => { setAdding(true); scrollTo(0, 0); }} />
    </DeskProvider>
  );
}

/** The coloured top of a page: what it is for, and its picture. The colour is the badge being worn. */
export function Stage({ title, children, art, actions }: { title: string; children: ReactNode; art: string; actions?: ReactNode }) {
  return (
    <div className="stage">
      <div className="stage__in">
        <div className="stage__text"><h1>{title}</h1><p>{children}</p>{actions && <div className="stage__actions">{actions}</div>}</div>
        <img src={art} alt="" width="330" height="270" />
      </div>
      <Wave above="var(--hue)" below="var(--tint)" />
    </div>
  );
}

function Shell({ here, onAdd }: { here: User[]; onAdd: () => void }) {
  const d = useDesk();
  const Page = PAGE[d.page];
  const people = ROLES.flatMap((r) => here.filter((u) => u.role === r));
  const dbs = (d.backends.length ? d.backends : [{ key: "sqlite", label: "SQLite", online: true }]).map((b) => ({
    key: b.key, off: !b.online, text: b.online ? b.label : `${b.label} (off)`, title: b.online ? `Ask ${b.label}` : `${b.label} isn't running`,
  }));

  return (
    <div className="app" data-role={d.user.role}>
      <a className="skip" href="#page">Skip to the page</a>
      <header className="bar">
        <a className="brand" href="#query" onClick={() => d.go("query")}><Dhaal size={56} /><span lang="hi">कवच</span><span className="brand__en">Kavach</span></a>
        <nav className="nav" aria-label="Pages">
          {PAGES.map((p) => <a key={p.id} href={`#${p.id}`} aria-current={d.page === p.id ? "page" : undefined}>{p.label}</a>)}
        </nav>
        <div className="bar__db">
          <Seg label="Database" value={d.backend} onChange={d.setBackend} options={dbs} />
          <select className="select" aria-label="Database" value={d.backend} onChange={(e) => d.setBackend(e.target.value)}>{dbs.map((b) => <option key={b.key} value={b.key} disabled={b.off}>{b.text}</option>)}</select>
        </div>
        <div className="crew" role="group" aria-label="Signed in on this device">
          {people.map((u) => (
            <button key={u.username} type="button" data-role={u.role} aria-pressed={u.username === d.user.username} onClick={(e) => void d.wear(u, e.currentTarget)} title={`${ROLE_INFO[u.role].sees} Signed in on this device.`}>
              <Portrait user={u} size={42} /><span><b>{u.display_name}</b>{u.role}</span>
            </button>
          ))}
          {people.length < ROLES.length && <button type="button" className="crew__add" onClick={onAdd} title="Sign someone else in. Everyone signed in here stays signed in."><Icon.plus /><span><b>Sign in</b>someone else</span></button>}
        </div>
      </header>

      <main id="page" className={`page page--${d.page}`} key={`${d.page}:${d.user.username}`} tabIndex={-1}>
        <PageGuard>
          <Suspense fallback={<Looking what="Fetching that page" />}><Page /></Suspense>
        </PageGuard>
      </main>

      <footer className="foot">
        <p>Synthetic data from the ZENITH '26 problem pack. Nobody here is real, and no number here should be called.</p>
        {d.user.role === "Admin" && <Btn onClick={() => d.setTouring(true)}>Take the tour</Btn>}
        <Btn onClick={d.signOut}>Sign out {d.user.display_name}</Btn>
      </footer>
      {d.touring && d.user.role === "Admin" && <Suspense fallback={null}><Tour onClose={() => d.setTouring(false)} /></Suspense>}
    </div>
  );
}
