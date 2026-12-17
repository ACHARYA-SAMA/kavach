import { lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ROLE_INFO, ROLES, type Meta, type User } from "./api";
import { DeskProvider, message, PAGES, useDesk } from "./desk";
import { Broken, Btn, Icon, Looking, PageGuard, Seg } from "./toon/bits";
import { Dhaal } from "./toon/Dhaal";
import { Portrait } from "./toon/Portrait";
import { Wave } from "./toon/shapes";
import Cover from "./pages/Cover";
import Ask from "./pages/Ask";
import Tour from "./Tour";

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
  const [user, setUser] = useState<User | null>(null);
  const [tour, setTour] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = useCallback(() => {
    setError(null);
    Promise.all([api.users(), api.meta()]).then(([users, meta]) => {
      setBoot({ users, meta });
      const last = users.find((u) => u.username === localStorage.getItem("kavach.user"));
      if (last && api.token(last.username)) setUser(last);
    }).catch((e) => setError(message(e)));
  }, []);
  useEffect(start, [start]);

  const pick = async (u: User, withTour = false) => {
    try {
      await api.ensure(u.username);
      localStorage.setItem("kavach.user", u.username);
      setTour(withTour);
      setUser(u);
      scrollTo(0, 0);
    } catch (e) {
      setError(message(e));
    }
  };

  if (error && !boot) return <Broken what="Can't reach the Kavach server." why={`${error}. Is it running on port 8765?`} retry={start} />;
  if (!boot) return <Looking what="Waking Dhaal up" />;
  if (!user) return <Cover users={boot.users} error={error} onPick={pick} />;
  return (
    <DeskProvider users={boot.users} meta={boot.meta} first={user} onSignOut={() => setUser(null)}>
      <Shell touring={tour} onTour={setTour} />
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

function Shell({ touring, onTour }: { touring: boolean; onTour: (on: boolean) => void }) {
  const d = useDesk();
  const Page = PAGE[d.page];
  const crew = ROLES.map((r) => (d.user.role === r ? d.user : d.users.find((u) => u.role === r)!));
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
        <div className="crew" role="group" aria-label="Wear a badge">
          {crew.map((u) => (
            <button key={u.username} type="button" data-role={u.role} aria-pressed={u.username === d.user.username} onClick={() => void d.wear(u)} title={ROLE_INFO[u.role].sees}>
              <Portrait user={u} size={42} /><span><b>{u.display_name.split(" ")[0]}</b>{u.role}</span>
            </button>
          ))}
        </div>
      </header>

      <main id="page" className={`page page--${d.page}`} key={d.page} tabIndex={-1}>
        <PageGuard>
          <Suspense fallback={<Looking what="Fetching that page" />}><Page /></Suspense>
        </PageGuard>
      </main>

      <footer className="foot">
        <p>Synthetic data from the ZENITH '26 problem pack. Nobody here is real, and no number here should be called.</p>
        <Btn look="sun" onClick={() => onTour(true)} disabled={touring}><Icon.play /> Take the 90-second tour</Btn>
        <Btn onClick={d.signOut}>Hand back badge</Btn>
      </footer>
      {touring && <Tour onClose={() => onTour(false)} />}
    </div>
  );
}
