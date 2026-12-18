export type Role = "Admin" | "Support" | "Analyst" | "Teller" | "Manager";
export type Tag =
  | "PII_HIGH"
  | "PII_MEDIUM"
  | "FINANCIAL_CONFIDENTIAL"
  | "QUASI_IDENTIFIER"
  | "FREE_TEXT_PII"
  | "PSEUDONYMOUS_ID";

export interface User {
  username: string;
  display_name: string;
  role: Role;
  email: string;
  branch?: string;
}

export interface BackendStatus {
  key: string;
  label: string;
  online: boolean;
  latency_ms?: number;
  error?: string;
  tables?: number;
  columns?: number;
  scanned?: boolean;
}

export interface Source {
  table: string;
  column: string;
  tag: Tag | "";
  detector: string | null;
  label: string | null;
  agg: "count" | "stat" | null;
}

export interface ColumnView {
  name: string;
  strategy: string;
  kind: string | null;
  tags: Tag[];
  derived: boolean;
  sources: Source[];
  reason: string;
  steps: string[];
}

export interface Flag {
  level?: "block" | "warn" | "info";
  code: string;
  message: string;
}

export type Span = [number, number, string, string];

export interface RoleView {
  blocked: boolean;
  flags: Flag[];
  columns?: ColumnView[];
  rows?: unknown[][];
  spans?: Record<string, Span[]>;
  masked_cells?: number;
  mask_ms?: number;
  purpose?: string;
  risk?: Reidentification | null;
  doubts?: Record<string, [number, string]>;
}

export interface Reidentification {
  table: string;
  columns: string[];
  population: number;
  k: number;
  median: number;
  below: number;
  rows: number;
  min_k: number;
}

export interface Step {
  step: "parse" | "check" | "trace" | "run" | "mask";
  ms: number;
}

export interface QueryResult {
  ok: boolean;
  error?: { code: string; message: string };
  flags?: Flag[];
  audit_id?: number;
  executed_sql?: string;
  qualified_sql?: string;
  tables?: string[];
  row_count?: number;
  truncated?: boolean;
  exec_ms?: number;
  elapsed_ms?: number;
  views?: Partial<Record<Role, RoleView>>;
  pipeline?: Step[];
  stopped_at?: Step["step"];
}

export interface Meta {
  anyone_enrolled: boolean;
  temp_password_hours: number;
  max_rows: number;
  purposes: { key: string; label: string; why: string; roles: Role[]; needs: Tag[] }[];
  default_purpose: Record<Role, string>;
}

export interface Parity {
  match: boolean;
  rules_match: boolean;
  compared: number;
  note: string | null;
  results: { backend: string; label: string; state: "answered" | "stopped" | "offline"; code?: string | null; elapsed_ms?: number; row_count: number }[];
  diffs: { backend: string; row: number | null; column: string | null; expected: string; got: string }[];
}

export interface Grant {
  can_decide: boolean;
  id: number;
  username: string;
  backend: string;
  table: string;
  column: string;
  key_column: string;
  /** kept only while the request can still be used */
  key_value: string | null;
  key_digest: string;
  reason: string;
  purpose: string;
  status: "pending" | "approved" | "denied" | "expired" | "revoked";
  requested_at: number;
  decided_by: string | null;
  note: string | null;
  expires_at: number | null;
  reveals: number;
}

export interface Assignment {
  id: number;
  username: string;
  customer_id: string | null;
  ticket_id: string | null;
  assigned_by: string;
  assigned_at: number;
}

export interface Setup {
  username: string;
  secret: string;
  link: string;
  /** QR modules, one string of 0s and 1s per row */
  qr: string[];
}

export interface TempPassword {
  username: string;
  expires_at: number;
  issued_by: string;
  issued_at: number;
}

export interface UserRisk {
  username: string;
  display_name: string;
  role: Role;
  score: number;
  level: "normal" | "watch" | "high";
  queries: number;
  reasons: { points: number; text: string }[];
}

export interface Performance {
  live: Record<string, { queries: number; p50: number; p95: number }>;
  load_test: { when: string; users: number; seconds: number; requests: number; errors: number; rps: number;
    backends: Record<string, { p50: number; p95: number }> } | null;
}

export interface Finding {
  table: string;
  column: string;
  sql_type: string;
  detector: string | null;
  tag: Tag | "";
  status: "TAGGED" | "REVIEW" | "CLEAR";
  confidence: number;
  overridden?: boolean;
  evidence: {
    name_hint?: string | null;
    sample_size?: number;
    null_rate?: number;
    match_rates?: Record<string, number>;
    notes?: string[];
    examples?: string[];
    label?: string | null;
    entities?: Record<string, number>;
    rows_with_pii?: number;
    suggested_tag?: string;
  };
}

export interface AuditEntry {
  id: number;
  ts: number;
  username: string;
  role: Role;
  backend: string;
  sql: string;
  outcome: string;
  purpose: string | null;
  rows: number;
  masked_columns: string[];
  flags: Flag[];
  elapsed_ms: number;
  mode: string;
}

export interface Integrity {
  backend: string;
  baseline_at: number;
  checked_at: number;
  elapsed_ms: number;
  intact: boolean;
  rows: number;
  tables: { table: string; rows: number; digest: string; baseline: string; intact: boolean }[];
}

export type Policy = Record<Tag, Record<Role, string>>;
export type Preview = Record<Tag, { sample: string; kind: string | null; roles: Record<Role, { strategy: string; value: unknown; spans: Span[] }> }>;

// sessionStorage, not localStorage: a session and the questions typed in it end when the browser closes, so the next
// person at a shared desk can't carry on as whoever was signed in last
const TOKENS_KEY = "kavach.tokens";
const tokens: Record<string, string> = JSON.parse(sessionStorage.getItem(TOKENS_KEY) || "{}");
const keep = (username: string, token: string | null) => {
  if (token) tokens[username] = token;
  else delete tokens[username];
  sessionStorage.setItem(TOKENS_KEY, JSON.stringify(tokens));
};
/** Fired with the username when the server stops accepting that person's session (it ran out, or their temporary
    password was taken back): the app drops them from this device. */
export const SIGNED_OUT = "kavach:signed-out";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}, as?: string): Promise<T> {
  const token = as ? tokens[as] : undefined;
  const res = await fetch(path, {
    ...init,
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  if (res.status === 401 && as) {
    keep(as, null);
    dispatchEvent(new CustomEvent(SIGNED_OUT, { detail: as }));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const detail = (await res.json()).detail;
      msg = typeof detail === "string" ? detail
        : Array.isArray(detail) ? detail.map((x: { msg?: string }) => x.msg ?? "").filter(Boolean).join("; ") || msg : msg;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  const type = res.headers.get("content-type") || "";
  return (type.includes("json") ? res.json() : res.text()) as Promise<T>;
}

const post = <T,>(path: string, body: unknown, as: string) => call<T>(path, { method: "POST", body: JSON.stringify(body) }, as);

const signedIn = async (path: string, body: unknown): Promise<User> => {
  const r = await call<{ token: string; user: User }>(path, { method: "POST", body: JSON.stringify(body) });
  keep(r.user.username, r.token);
  return r.user;
};

/** Read a server-sent event stream with fetch, so the badge goes in the Authorization header, not the address. */
async function stream(path: string, as: string, onEvent: (ev: Record<string, unknown>) => void, signal: AbortSignal) {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${tokens[as] ?? ""}` }, signal });
  if (!res.ok || !res.body) throw new ApiError(res.status, res.status === 403 ? "Only Admins can run the scanner." : res.statusText);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const events = buffer.split("\n\n");
    buffer = events.pop() ?? "";
    for (const e of events) if (e.startsWith("data: ")) onEvent(JSON.parse(e.slice(6)));
  }
}

export const api = {
  users: (as: string) => call<User[]>("/api/users", {}, as),
  /** An Admin: the six-digit code from their authenticator app. */
  signIn: (username: string, code: string) => signedIn("/api/login", { username, code }),
  /** Anyone else: the temporary password an Admin made, and the code on that Admin's authenticator right now. */
  staffSignIn: (username: string, password: string, approval: string) => signedIn("/api/login", { username, password, approval }),
  /** Everyone with a live session on this device, so one person can sign someone else in without signing out. */
  signedInHere: () => Object.keys(tokens),
  setup: (username: string, setup_code?: string) =>
    call<Setup>("/api/totp/setup", { method: "POST", body: JSON.stringify({ username, setup_code: setup_code || null }) }),
  confirm: (username: string, code: string, setup_code?: string) => signedIn("/api/totp/confirm", { username, code, setup_code: setup_code || null }),
  /** The QR code for the Admin's second authenticator entry, 'Kavach approvals': its codes approve staff sign-ins. */
  approvals: (as: string) => call<{ username: string; link: string; qr: string[] }>("/api/totp/approvals", {}, as),
  passwords: (as: string) => call<TempPassword[]>("/api/passwords", {}, as),
  makePassword: (as: string, username: string) => post<{ username: string; password: string; expires_at: number }>("/api/passwords", { username }, as),
  takeBackPassword: (as: string, username: string) => call(`/api/passwords/${encodeURIComponent(username)}`, { method: "DELETE" }, as),
  me: (as: string) => call<User>("/api/me", {}, as),
  /** Ends the session on the server as well; the device forgets it whether or not the server can be reached. */
  signOut: async (username: string) => {
    const ended = call("/api/logout", { method: "POST" }, username).catch(() => undefined);
    keep(username, null);
    await ended;
  },
  backends: (as: string) => call<BackendStatus[]>("/api/backends", {}, as),
  meta: () => call<Meta>("/api/meta"),
  schema: (as: string, backend: string) =>
    call<{ tables: { name: string; columns: { name: string }[] }[] }>(`/api/schema?backend=${backend}`, {}, as),
  query: (as: string, backend: string, sql: string, limit = 200, purpose?: string) => post<QueryResult>("/api/query", { backend, sql, limit, purpose }, as),
  compare: (as: string, backend: string, sql: string, limit = 50, purpose?: string) =>
    post<QueryResult>("/api/query/compare", { backend, sql, limit, purpose }, as),
  parity: (as: string, backend: string, sql: string, limit: number, purpose?: string) => post<Parity>("/api/parity", { backend, sql, limit, purpose }, as),
  glass: (as: string) => call<{ minutes: number; requests: Grant[] }>("/api/breakglass", {}, as),
  askGlass: (as: string, g: Pick<Grant, "backend" | "table" | "column" | "key_column" | "key_value" | "reason" | "purpose">) => post<Grant>("/api/breakglass", g, as),
  decideGlass: (as: string, id: number, approve: boolean, note: string) => post<Grant>(`/api/breakglass/${id}/decision`, { approve, note }, as),
  revokeGlass: (as: string, id: number) => post<Grant>(`/api/breakglass/${id}/revoke`, {}, as),
  revealGlass: (as: string, id: number) => post<{ value: unknown; expires_at: number; audit_id: number }>(`/api/breakglass/${id}/reveal`, {}, as),
  risk: (as: string) => call<UserRisk[]>("/api/risk/users", {}, as),
  performance: (as: string) => call<Performance>("/api/performance", {}, as),
  report: (as: string, backend: string) => call<string>(`/api/report?backend=${backend}`, {}, as),
  assignments: (as: string) => call<{ enforced: boolean; roles: Role[]; assignments: Assignment[] }>("/api/assignments", {}, as),
  assign: (as: string, username: string, id: { customer_id?: string; ticket_id?: string }) => post<Assignment>("/api/assignments", { username, ...id }, as),
  unassign: (as: string, id: number) => call(`/api/assignments/${id}`, { method: "DELETE" }, as),
  assignOpenCases: (as: string, username: string) => post<{ assigned: number; open_cases: number }>("/api/assignments/open-cases", { username }, as),
  catalog: (as: string, backend: string) => call<Finding[]>(`/api/catalog?backend=${backend}`, {}, as),
  override: (as: string, backend: string, f: Finding, tag: string) =>
    call(`/api/catalog/${backend}/${encodeURIComponent(f.table)}/${encodeURIComponent(f.column)}`, {
      method: "PATCH",
      body: JSON.stringify({ tag }),
    }, as),
  policy: (as: string) => call<{ policy: Policy; strategies: string[] }>("/api/policy", {}, as),
  setPolicy: (as: string, tag: string, role: string, strategy: string) =>
    call<{ policy: Policy }>("/api/policy", { method: "PUT", body: JSON.stringify({ tag, role, strategy }) }, as),
  resetPolicy: (as: string) => call<{ policy: Policy }>("/api/policy/reset", { method: "POST" }, as),
  preview: (as: string) => call<Preview>("/api/policy/preview", {}, as),
  audit: (as: string) => call<AuditEntry[]>("/api/audit?limit=300", {}, as),
  integrity: (as: string, backend: string) => call<Integrity>(`/api/integrity?backend=${backend}`, {}, as),
  views: (as: string, backend: string, role: string) =>
    call<string>(`/api/views?backend=${backend}&role=${role}`, {}, as),
  scan: (as: string, backend: string, onEvent: (ev: Record<string, unknown>) => void, signal: AbortSignal) =>
    stream(`/api/scan/stream?backend=${backend}`, as, onEvent, signal),
};

export const TAG_INFO: Record<Tag, { short: string; label: string; color: string; blurb: string }> = {
  PII_HIGH: { short: "High", label: "PII high", color: "#B3264A", blurb: "Government and payment identifiers: card, Aadhaar, PAN, SSN, account numbers" },
  PII_MEDIUM: { short: "Medium", label: "PII medium", color: "#C27200", blurb: "Contact details, names, dates of birth, visa status" },
  FINANCIAL_CONFIDENTIAL: { short: "Financial", label: "Financial", color: "#3D4FB8", blurb: "Balances, limits, income, credit scores" },
  QUASI_IDENTIFIER: { short: "Quasi", label: "Quasi-identifier", color: "#00917A", blurb: "Harmless alone, identifying together: PIN code, gender" },
  FREE_TEXT_PII: { short: "Free text", label: "Free text with PII", color: "#7A3FA8", blurb: "Notes and narrations people typed, with PII inside" },
  PSEUDONYMOUS_ID: { short: "Linkable", label: "Linkable key", color: "#5E8A1F", blurb: "Internal keys that tie one person across tables" },
};
export const TAGS = Object.keys(TAG_INFO) as Tag[];

export const ROLE_INFO: Record<Role, { color: string; sees: string }> = {
  Admin: { color: "#1F57D6", sees: "Sees every value." },
  Support: { color: "#B34700", sees: "Sees enough to help a caller: last digits, initials, years." },
  Analyst: { color: "#A01F73", sees: "Sees patterns, not people: tokens, ranges and totals." },
  Teller: { color: "#0B6E6E", sees: "Sees their own branch's customers, partly masked." },
  Manager: { color: "#5B3FA8", sees: "Sees their own branch; card, PAN and Aadhaar stay masked." },
};
export const ROLES = Object.keys(ROLE_INFO) as Role[];

export const STRATEGY_INFO: Record<string, string> = {
  CLEAR: "Shown as stored",
  PARTIAL: "Keep the last few characters",
  GENERALIZE: "Replace with a range",
  HASH: "Replace with a keyed token (joins still work)",
  REDACT: "Replace with the kind of data",
  NULLIFY: "Return nothing",
  SCRUB: "Mask only the PII inside the text",
};

/** How a rule is named in the interface, next to what it looks like. */
export const RULE_WORD: Record<string, string> = {
  CLEAR: "full value", PARTIAL: "partial", GENERALIZE: "range", HASH: "hashed", REDACT: "redacted", NULLIFY: "left empty", SCRUB: "masked inside",
};
