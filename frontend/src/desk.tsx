import { flushSync } from "react-dom";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type BackendStatus, type Meta, type QueryResult, type Role, type User } from "./api";
import { SCENARIOS } from "./presets";

/* One desk for the whole app: who is wearing which badge, which database, and the question on the page. Answers stay
   put when you turn to another page, and the judge tour presses the same buttons a person would. */

export type PageId = "query" | "scanner" | "policy" | "access" | "audit" | "integrity";
export const PAGES: { id: PageId; label: string }[] = [
  { id: "query", label: "Ask" },
  { id: "scanner", label: "Catalog" },
  { id: "policy", label: "Rules" },
  { id: "access", label: "Access" },
  { id: "audit", label: "Audit" },
  { id: "integrity", label: "Proof" },
];
type How = "single" | "compare";

interface Desk {
  users: User[];
  user: User;
  admin: User;
  meta: Meta;
  /** from: the badge that was pressed, where the new colour floods in from */
  wear: (u: User, from?: HTMLElement) => Promise<void>;
  signOut: () => void;
  page: PageId;
  go: (p: PageId) => void;
  backends: BackendStatus[];
  backend: string;
  setBackend: (k: string) => void;
  schema: Record<string, string[]>;
  purpose: string;
  setPurpose: (p: string) => void;
  sql: string;
  setSql: (s: string) => void;
  scenario: string | null;
  limit: number;
  setLimit: (n: number) => void;
  how: How;
  result: QueryResult | null;
  running: boolean;
  error: string | null;
  run: (over?: { how?: How; text?: string; as?: User }) => Promise<void>;
  play: (scenario: string, how?: How) => Promise<void>;
  refreshBackends: () => void;
  touring: boolean;
  setTouring: (on: boolean) => void;
}

const Ctx = createContext<Desk | null>(null);
export const useDesk = () => {
  const d = useContext(Ctx);
  if (!d) throw new Error("useDesk outside the desk");
  return d;
};

/** Change badge with the new colour flooding out from the badge pressed. Instant without View Transitions or with
    reduced motion. */
function flood(from: HTMLElement | undefined, change: () => void) {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
  if (!from || !doc.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const r = from.getBoundingClientRect();
  document.documentElement.style.setProperty("--flood-x", `${r.left + r.width / 2}px`);
  document.documentElement.style.setProperty("--flood-y", `${r.top + r.height / 2}px`);
  doc.startViewTransition(() => flushSync(change));
}

const pageFromHash = (): PageId => PAGES.find((p) => p.id === location.hash.slice(1))?.id ?? "query";
const saved = (k: string) => sessionStorage.getItem(`kavach.${k}`);
const save = (k: string, v: string) => sessionStorage.setItem(`kavach.${k}`, v);
export const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function DeskProvider({ users, meta, user, onWear, onSignOut, children }: {
  users: User[]; meta: Meta; user: User; onWear: (u: User) => void; onSignOut: () => void; children: ReactNode;
}) {
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [backends, setBackends] = useState<BackendStatus[]>([]);
  const [backend, pickBackend] = useState(() => saved("backend") || "sqlite");
  const [schema, setSchema] = useState<Record<string, string[]>>({});
  const [purposes, setPurposes] = useState<Record<Role, string>>(meta.default_purpose);
  const [sql, writeSql] = useState(() => saved("sql") || SCENARIOS[0].sql("sqlite"));
  const [scenario, setScenario] = useState<string | null>(() => SCENARIOS.find((s) => s.sql("sqlite") === (saved("sql") || SCENARIOS[0].sql("sqlite")))?.id ?? null);
  const [limit, setLimit] = useState(25);
  const [how, setHow] = useState<How>("single");
  const [answer, setAnswer] = useState<{ who: string; r: QueryResult } | null>(null);
  const result = answer && answer.who === user.username ? answer.r : null;     // never another badge's answer
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touring, setTouring] = useState(false);
  const turn = useRef(0);
  const admin = useMemo(() => users.find((u) => u.role === "Admin")!, [users]);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshBackends = useCallback(() => {
    api.backends(user.username).then((bs) => {
      setBackends(bs);
      pickBackend((cur) => (bs.find((b) => b.key === cur)?.online ? cur : bs.find((b) => b.online)?.key ?? cur));
    }).catch(() => undefined);
  }, [user.username]);
  useEffect(refreshBackends, [refreshBackends]);
  useEffect(() => {
    api.schema(user.username, backend).then((s) => setSchema(Object.fromEntries(s.tables.map((t) => [t.name, t.columns.map((c) => c.name)])))).catch(() => undefined);
  }, [backend, user.username]);

  const ask = async (who: User, where: string, text: string, mode: How, purpose: string | undefined) => {
    const mine = ++turn.current;
    setRunning(true);
    setError(null);
    try {
      // only an Admin compares: the answer is fetched once, as them, then masked for every role
      const r = mode === "compare" ? await api.compare(who.username, where, text, limit, purpose) : await api.query(who.username, where, text, limit, purpose);
      if (mine !== turn.current) return;
      setHow(mode);
      setAnswer({ who: who.username, r });
    } catch (e) {
      if (mine === turn.current) setError(message(e));
    } finally {
      if (mine === turn.current) setRunning(false);
    }
  };

  const desk: Desk = {
    users, user, admin, meta, page, backends, backend, schema, sql, scenario, limit, setLimit, how, result, running, error, refreshBackends, touring, setTouring,
    purpose: purposes[user.role],
    wear: async (u, from) => {
      flood(from, () => onWear(u));
      if (result) await ask(u, backend, sql, "single", purposes[u.role]);
    },
    signOut: onSignOut,
    go: (p) => { location.hash = p; setPage(p); window.scrollTo({ top: 0 }); },
    setBackend: (k) => {
      pickBackend(k);
      save("backend", k);
      const s = SCENARIOS.find((x) => x.id === scenario);
      const text = s ? s.sql(k) : sql;          // scenarios are written for each database
      if (s) writeSql(text);
      if (result) void ask(user, k, text, how, purposes[user.role]);
    },
    setPurpose: (p) => {
      setPurposes({ ...purposes, [user.role]: p });
      if (result) void ask(user, backend, sql, "single", p);
    },
    setSql: (s) => { writeSql(s); save("sql", s); setScenario(null); },
    run: async (over = {}) => {
      const who = over.as ?? user;
      await ask(who, backend, over.text ?? sql, over.how ?? "single", purposes[who.role]);
    },
    play: async (id, mode = "single") => {
      const text = SCENARIOS.find((s) => s.id === id)!.sql(backend);
      writeSql(text);
      save("sql", text);
      setScenario(id);
      await ask(user, backend, text, mode, purposes[user.role]);
    },
  };
  return <Ctx.Provider value={desk}>{children}</Ctx.Provider>;
}
