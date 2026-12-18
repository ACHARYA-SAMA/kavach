"""Dynamic masking engine: analyse → guard → execute read-only → mask per role → audit."""
from __future__ import annotations

import datetime as dt
import math
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from . import connectors, purposes, settings
from . import scope as scoping
from .detectors import COMMON_NAMES, FREE_TEXT, PII_HIGH, PII_MEDIUM, PSEUDO, TAGS, doubt, label_of, name_words, said
from .exitcheck import ExitCheck
from .lineage import Analysis, Output, QueryRejected, analyze, computed
from .masking import CLEAR, REDACT, SCRUB, STRICTNESS, Masker
from .risk import Reidentification
from .store import Store

IDENTIFYING = {PII_HIGH, PII_MEDIUM, PSEUDO}
RELEASABLE_IN_AGGREGATE = {"FINANCIAL_CONFIDENTIAL", "QUASI_IDENTIFIER", ""}


def text_rules(policy: dict, role: str, purpose: purposes.Purpose | None) -> dict[str, str]:
    """How each kind of value found inside free text is masked: by the policy, and never looser than REDACT for a kind
    the purpose doesn't need, the same rule columns follow."""
    rules = {t: policy.get(t, {}).get(role, REDACT) for t in TAGS}
    if role != "Admin" and purpose is not None:
        rules = {t: s if t in purpose.needs or STRICTNESS[s] >= STRICTNESS[REDACT] else REDACT for t, s in rules.items()}
    return rules


def effective_tag(entry: dict | None, role: str) -> str:
    """Admins see the catalog as tagged. Everyone else is protected by suggestions under review and by
    anything the scanner never saw."""
    if entry is None:
        return "" if role == "Admin" else PII_HIGH
    if entry["status"] == "TAGGED":
        return entry["tag"]
    if entry["status"] == "REVIEW" and role != "Admin" and not entry.get("overridden"):
        return entry["evidence"].get("suggested_tag") or PII_HIGH
    return ""
EXACT_LOOKUP = {"EQ", "IN", "NULLSAFEEQ"}
MIN_GROUP = 5          # aggregates over fewer rows or people than this are suppressed for non-Admins
MAX_TYPED = 3          # whole personal values one query may look someone up by: a long list is guessing
MAX_LOOKUPS = 20       # such queries per person in LOOKUP_WINDOW_S
LOOKUP_WINDOW_S = 900
COMMON_WORD = 20       # a word in this many different texts is ordinary enough to search for
MAX_SHARE = 0.6        # so are totals where one person holds more than this share


@dataclass
class ColumnPlan:
    name: str
    strategy: str
    kind: str | None
    tags: list[str]
    derived: bool
    sources: list[dict[str, Any]]
    reason: str
    aggregate: bool = False
    coarsen: bool = False
    blank: bool = False      # never computed: shown as redacted whatever came back, empty included
    steps: list[str] = field(default_factory=list)


@dataclass
class Guard:
    blocked: bool = False
    aggregate_release: bool = True
    flags: list[dict[str, str]] = field(default_factory=list)


def _jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return format(v.normalize(), "f") if v == v.to_integral() else str(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return bytes(v).hex()
    if isinstance(v, (dict, list)):
        import json
        return json.dumps(v, ensure_ascii=False)
    return v


def _person_keys(catalog: dict) -> dict[str, Any]:
    """Per table, the column that says whose row it is: the customer key, else the account number, looked up in the
    table that says which customer owns each account (one person may hold several accounts)."""
    keys: dict[str, Any] = {}
    for detector in ("ACCOUNT_NUMBER", "CUSTOMER_ID"):
        keys.update({t: e["column"] for (t, _), e in catalog.items() if e["detector"] == detector})
    owners = {t: (e["table"], e["column"]) for (t, _), e in catalog.items()
              if e["detector"] == "CUSTOMER_ID" and any(o == t and f["detector"] == "ACCOUNT_NUMBER"
                                                         for (o, _), f in catalog.items())}
    for t, (table, owner) in sorted(owners.items())[:1]:
        account = next(f["column"] for (o, _), f in catalog.items() if o == t and f["detector"] == "ACCOUNT_NUMBER")
        for k, col in list(keys.items()):
            if k != t and catalog.get((k, col.lower()), {}).get("detector") == "ACCOUNT_NUMBER":
                keys[k] = (col, table, account, owner)
    return keys


def _coarsen(v: Any) -> Any:
    """Round a released total to 3 significant figures: two totals that differ by one record no longer
    reveal that record (differencing), while trends and comparisons survive."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return v
    if x == 0 or x != x:
        return 0
    digits = 2 - math.floor(math.log10(abs(x)))
    r = round(x, digits)
    return int(r) if digits <= 0 else r


class MaskingEngine:
    def __init__(self, store: Store, masker: Masker):
        self.store = store
        self.masker = masker
        self._names: dict[tuple, frozenset[str]] = {}
        self._words: dict[tuple, frozenset[str]] = {}
        self.exit = ExitCheck(masker.secret)
        self.reid = Reidentification()
        self._keys: dict[tuple[str, str], list[str]] = {}

    # ------------------------------------------------------------ who may see which customers
    def scope(self, user: dict, backend: connectors.Backend, catalog: dict) -> scoping.Scope | None:
        """None means whole tables, for Admins and Analysts. Support reads assigned customers only, branch staff
        their own branch; a branch role with no branch on file reads nothing."""
        local = user["role"] in scoping.BRANCH_ROLES
        if not local and user["role"] not in scoping.ROLES:
            return None
        mine = [] if local else self.store.assignments(user["username"])

        def keys_of(t: str) -> list[str]:
            return self._keys.setdefault((backend.key, t), backend.keys(t))
        return scoping.Scope(backend.dialect, catalog, keys_of, [a["customer_id"] for a in mine if a["customer_id"]],
                     [a["ticket_id"] for a in mine if a["ticket_id"]], user["branch"] if local else "")

    def clean(self, text: str, backend: connectors.Backend) -> str:
        """Free text someone typed (a reason, a note), with every identifier and known name in it redacted."""
        catalog = self.store.catalog_index(backend.key)
        return self.masker.scrub(text, {t: REDACT for t in TAGS}, self.known_names(backend, catalog))[0]

    # ------------------------------------------------------------ guard
    def guard(self, analysis: Analysis, role: str, catalog: dict, backend: connectors.Backend,
              hides: Callable[[str, str], bool]) -> Guard:
        g = Guard()
        typed = 0
        for use in analysis.uses:
            if use.table == "?" and role != "Admin":
                g.blocked = True
                g.flags.append({"level": "block", "code": "UNTRACED_FILTER",
                                "message": "Part of this question compares or sorts by something that can't be traced to a "
                                           "column, so it could be a way to guess a hidden value."})
                continue
            entry = catalog.get((use.table.lower(), use.column.lower()))
            tag = effective_tag(entry, role)
            if not tag or role == "Admin":
                continue
            ident = f"{use.table}.{use.column}"
            label = said(entry["detector"] if entry else None)
            if use.clause == "link":
                if hides(use.table, use.column) and not hides(*use.other):
                    g.blocked = True
                    g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                    "message": f"Matching {ident} with {'.'.join(use.other)}, which you can see, would show someone's "
                                               f"{label} wherever the two are equal."})
                continue
            if use.clause == "group" and not use.bare and (tag in (PII_HIGH, PII_MEDIUM) or tag == PSEUDO and role == "Analyst"):
                g.blocked = True
                g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                "message": f"Grouping by a piece of {ident} would sort people by parts of their {label}."})
                continue
            if use.clause == "order":
                # rank is a value too: sorting next to a guessed row narrows a number down step by step
                if tag in IDENTIFYING and not (use.bare and (tag == PSEUDO or tag == PII_MEDIUM and role in ("Support", "Manager"))):
                    g.blocked = True
                    g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                    "message": f"Sorting by {ident} would show whose {label} comes first, and a guess slipped "
                                               f"into the list could close in on one. {role} can't sort by it."})
                continue
            lookup = use.clause == "filter" and use.bare and use.op in EXACT_LOOKUP
            if lookup and (tag in (PII_HIGH, PII_MEDIUM) and role != "Analyst" or tag == FREE_TEXT and role == "Support"):
                typed += use.typed
                if not use.typed or typed > MAX_TYPED:
                    # letters joined up inside the query would try every PAN there is in one go
                    g.blocked = True
                    g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                    "message": f"To look someone up by {ident}, write the whole value in quotes, {MAX_TYPED} at most. "
                                               f"Values worked out inside the query, or long lists of them, are a way to guess."})
                    continue
            if tag == FREE_TEXT and role == "Support" and lookup:
                g.flags.append({"level": "warn", "code": "PII_LOOKUP",
                                "message": f"A record was looked up by the exact value of {ident}. That's allowed for Support, and noted."})
                continue
            if tag == FREE_TEXT and (use.clause == "filter" and not self._ordinary(use.patterns, backend, catalog)
                                     or use.clause == "group" and not use.bare):
                g.blocked = True
                g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                "message": f"{ident} can be searched for everyday words, but not for names, digits, e-mail addresses or "
                                           f"pieces of words: people type private details into it."})
                continue
            if use.clause == "filter" and role == "Analyst" and tag in IDENTIFYING:
                g.blocked = True
                g.flags.append({"level": "block", "code": "INFERENCE_FILTER",
                                "message": f"Filtering on {ident} would let an Analyst test guesses about someone's {label}."})
            elif use.clause == "filter" and tag in (PII_HIGH, PII_MEDIUM):
                if use.bare and use.op in EXACT_LOOKUP:
                    g.flags.append({"level": "warn", "code": "PII_LOOKUP",
                                    "message": f"Someone was looked up by their {label} ({ident}). That's allowed for Support, and noted."})
                else:
                    g.blocked = True
                    g.flags.append({"level": "block", "code": "SEARCH_ORACLE",
                                    "message": f"{role} can look someone up by their whole {label}, but not search inside "
                                               f"{ident}: that gives it away piece by piece."})
            if tag in IDENTIFYING and g.aggregate_release:
                g.aggregate_release = False
                g.flags.append({"level": "info", "code": "AGGREGATE_HELD",
                                "message": f"{'Filtering' if use.clause == 'filter' else 'Grouping'} by {ident} "
                                           f"ties each total to one person, so sums and averages are hidden too."})
        return g

    def known_names(self, backend: connectors.Backend, catalog: dict) -> frozenset[str]:
        """Name words from the columns tagged as names, kept in memory, so scrubbing finds them in free text."""
        cols = tuple(sorted((e["table"], e["column"]) for e in catalog.values()
                            if e["detector"] == "PERSON_NAME" and e["tag"]))
        key = (backend.key, cols)
        if key not in self._names:
            # shortcut: read once per process; restart after a bulk load of customers with new names
            self._names[key] = COMMON_NAMES | name_words(n for t, c in cols for n in backend.distinct(t, c))
        return self._names[key]

    def common_words(self, backend: connectors.Backend, catalog: dict) -> frozenset[str]:
        """Whole words many free texts use and no name does. Searching for anything else spells a name out letter by
        letter: '%my name is S%', then '%my name is Su%'."""
        cols = tuple(sorted((e["table"], e["column"]) for e in catalog.values() if e["tag"] == FREE_TEXT))
        key = (backend.key, cols)
        if key not in self._words:
            seen = Counter(w for t, c in cols for text in backend.distinct(t, c) for w in set(re.findall(r"[^\W\d_]{3,}", text.lower())))
            names = {n for n in self.known_names(backend, catalog) if len(n) > 3}
            starts = {n[:i] for n in names for i in range(5, len(n) + 1)}      # payment notes cut names short: bhattach
            self._words[key] = frozenset(
                w for w, n in seen.items() if n >= COMMON_WORD and w not in starts
                and not any(w[:i] in names for i in range(4, len(w) + 1))) - self.known_names(backend, catalog)
        return self._words[key]

    def _ordinary(self, patterns: tuple[str, ...], backend: connectors.Backend, catalog: dict) -> bool:
        words = [w for p in patterns for w in re.findall(r"[^\W\d_]+", p.lower())]
        return bool(words) and not any("_" in p for p in patterns) and set(words) <= self.common_words(backend, catalog)

    # ------------------------------------------------------------ planning
    @staticmethod
    def hides(role: str, catalog: dict, policy: dict, purpose: purposes.Purpose) -> Callable[[str, str], bool]:
        """Which columns hold something about a person that this role isn't shown in full. Money and quasi-identifiers
        are left out: everyone may filter on those, so computing with them gives nothing more away."""
        def hidden(table: str, column: str) -> bool:
            tag = effective_tag(catalog.get((table.lower(), column.lower())), role)
            return role != "Admin" and tag in IDENTIFYING | {FREE_TEXT} and (
                policy.get(tag, {}).get(role, REDACT) != CLEAR or tag not in purpose.needs)
        return hidden

    def plan(self, analysis: Analysis, role: str, catalog: dict, policy: dict, guard: Guard,
             names: list[str], purpose: purposes.Purpose) -> list[ColumnPlan]:
        plans = []
        hides = self.hides(role, catalog, policy, purpose)
        for out, name in zip(analysis.outputs, names):
            if out.sources is None:
                strat = CLEAR if role == "Admin" else REDACT
                plans.append(ColumnPlan(name, strat, None, [], True, [], "lineage not provable: fail closed",
                                        blank=role != "Admin"))
                continue
            chosen, kinds, tags, srcs, reasons = CLEAR, set(), set(), [], []
            derived = not (len(out.sources) == 1 and out.sources[0].direct and out.sources[0].agg is None)
            coarsen = False
            for s in out.sources:
                entry = catalog.get((s.table.lower(), s.column.lower()))
                tag = effective_tag(entry, role)
                det = entry["detector"] if entry else None
                srcs.append({"table": s.table, "column": s.column, "tag": tag, "detector": det,
                             "label": label_of(det) if det else None, "agg": s.agg})
                if not tag:
                    continue
                if s.agg == "count":
                    reasons.append("COUNT reveals no values")
                    continue
                if (s.agg == "stat" and s.direct and guard.aggregate_release and role != "Admin" and tag in RELEASABLE_IN_AGGREGATE
                        and tag in purpose.needs):
                    reasons.append("shown only for 5+ people, rounded to 3 significant figures")
                    coarsen = True
                    continue
                strat = policy.get(tag, {}).get(role, REDACT)
                if role != "Admin" and tag not in purpose.needs and STRICTNESS[strat] < STRICTNESS[REDACT]:
                    strat = REDACT
                    reasons.append(f"not needed for {purpose.label.lower()}")
                if strat == SCRUB and tag != FREE_TEXT:
                    strat = REDACT
                if derived and strat != CLEAR:
                    # partial views, bands and tokens of a computed value leak the original bit by bit
                    strat = REDACT
                    reasons.append("computed from protected data")
                tags.add(tag)
                if STRICTNESS[strat] > STRICTNESS[chosen]:
                    chosen, kinds = strat, {det}
                elif STRICTNESS[strat] == STRICTNESS[chosen] and strat != CLEAR:
                    kinds.add(det)
            kind = next(iter(kinds)) if len(kinds) == 1 else None
            plans.append(ColumnPlan(name, chosen, kind, sorted(tags), derived, srcs,
                                    "; ".join(dict.fromkeys(reasons)), out.aggregate,
                                    coarsen and chosen == CLEAR, computed(out.sources, hides), out.steps))
        return plans

    def mask_rows(self, rows: list[tuple], plans: list[ColumnPlan], role: str, policy: dict,
                  names: frozenset[str] = frozenset(), purpose: purposes.Purpose | None = None
                  ) -> tuple[list[list[Any]], dict[str, list], int]:
        text_policy = text_rules(policy, role, purpose)
        out, spans, masked = [], {}, 0
        for r, row in enumerate(rows):
            new = []
            for c, (v, p) in enumerate(zip(row, plans)):
                if p.coarsen and v is not None:
                    new.append(_coarsen(v))
                    masked += 1
                    continue
                if p.blank:
                    v = "hidden"      # the same for every row: an empty cell would answer a yes-or-no question
                if p.strategy == CLEAR or v is None:
                    new.append(_jsonable(v))
                    continue
                mv, sp = self.masker.apply(_jsonable(v), p.strategy, p.kind, derived=p.derived,
                                           text_policy=text_policy, names=names)
                if sp:
                    spans[f"{r}:{c}"] = sp
                if mv != _jsonable(v):
                    masked += 1
                new.append(mv)
            out.append(new)
        return out, spans, masked

    def _suppress(self, analysis: Analysis, plans: list[ColumnPlan], rows: list[list[Any]], groups: Groups | None,
                  ) -> tuple[int, list[dict[str, str]]]:
        """Hide totals that are about too few people. Works on already masked rows, in place."""
        hidden, small, flags = 0, 0, []
        outs = analysis.outputs
        uncounted = [i for i, (p, o) in enumerate(zip(plans, outs))
                     if p.aggregate and groups is None or o.inner_count == "computed" and not p.aggregate]
        for i in uncounted:
            plans[i].strategy = REDACT
            for row in rows:
                row[i] = "[AGGREGATE]"
        if uncounted:
            flags.append({"level": "info", "code": "AGGREGATE_UNCOUNTED",
                          "message": "Totals worked out inside sub-queries or unions can't be size-checked, so they are masked."})
        for r, row in enumerate(rows):
            before = hidden
            for i, (p, o) in enumerate(zip(plans, outs)):
                if i in uncounted:
                    continue
                if o.inner_count == "plain" and isinstance(row[i], (int, float)) and row[i] < MIN_GROUP:
                    row[i] = f"<{MIN_GROUP} rows"
                    hidden += 1
                elif p.aggregate and (why := groups.too_small(r, o.stats if p.coarsen else None)):
                    row[i] = why
                    hidden += 1
            small += hidden > before
        if small:
            flags.append({"level": "info", "code": "SMALL_GROUP",
                          "message": f"{small} {'group covers' if small == 1 else 'groups cover'} fewer than {MIN_GROUP} rows or people, or "
                                     f"one person holds most of the total. Showing those totals would single someone out."})
        return hidden, flags

    # ------------------------------------------------------------ entry points
    def run(self, user: dict, backend_key: str, sql: str, limit: int | None = None,
            roles: list[str] | None = None, purpose: str | None = None) -> dict[str, Any]:
        """Run once, return one masked view per role (the caller's own role unless Admin asks for more)."""
        t0 = time.perf_counter()
        backend = connectors.get(backend_key)
        limit = max(1, min(int(limit or 200), settings.MAX_ROWS))
        role = user["role"]
        roles = roles or [role]
        base = {"backend": backend_key, "username": user["username"], "role": role,
                "mode": "compare" if len(roles) > 1 else "query", "purpose": purpose or purposes.DEFAULT[role]}
        pipeline: list[dict[str, Any]] = []

        def ms(since: float) -> float:
            return round((time.perf_counter() - since) * 1000, 2)

        def stopped(outcome: str, code: str, message: str, flags: list[dict] | None = None, at: str = "parse") -> dict:
            # a refused question may not even parse, so only that it was refused is written down
            audit_id = self.store.log(**base, sql=None if outcome == "REJECTED" else sql, outcome=outcome,
                                      flags=flags or [{"code": code, "message": message}], elapsed_ms=ms(t0))
            return {"ok": False, "error": {"code": code, "message": message}, "flags": flags or [], "stopped_at": at,
                    "pipeline": pipeline, "audit_id": audit_id}

        try:
            chosen = {r: purposes.resolve(r, purpose if len(roles) == 1 or r in purposes.PURPOSES.get(
                purpose, purposes.PURPOSES["oversight"]).roles else None) for r in roles}
        except ValueError as e:
            return stopped("REJECTED", "PURPOSE", str(e), at="check")
        catalog, policy = self.store.catalog_index(backend_key), self.store.policy()
        # Compare runs once for an Admin, who sees every value anyway
        hides = self.hides(role, catalog, policy, chosen[role]) if roles == [role] and role != "Admin" else None
        try:
            analysis = analyze(sql, backend.dialect, backend.schema(), _person_keys(catalog), hides)
        except RecursionError:
            return stopped("REJECTED", "TOO_COMPLEX", "This question is too deeply nested to check. Ask it more simply.", at="check")
        except QueryRejected as e:
            return stopped("REJECTED", e.code, e.message,
                           at="trace" if e.code == "LINEAGE_ERROR" else "parse" if e.code == "PARSE_ERROR" else "check")
        pipeline += [{"step": "parse", "ms": analysis.parse_ms}, {"step": "trace", "ms": analysis.trace_ms}]

        t1 = time.perf_counter()
        guards = {r: self.guard(analysis, r, catalog, backend, self.hides(r, catalog, policy, chosen[r])) for r in roles}
        pipeline.insert(1, {"step": "check", "ms": ms(t1)})
        if all(g.blocked for g in guards.values()):
            flags = guards[roles[0]].flags
            worst = next((f for f in flags if f["level"] == "block"), flags[0])
            return stopped("BLOCKED", "INFERENCE_GUARD", worst["message"], flags, at="check")

        asked = guards[role].flags if role in guards else []
        if any(f["code"] == "PII_LOOKUP" for f in asked) and self.store.lookups(user["username"], time.time() - LOOKUP_WINDOW_S) >= MAX_LOOKUPS:
            msg = f"You have looked people up by a personal value {MAX_LOOKUPS} times in {LOOKUP_WINDOW_S // 60} minutes. Wait a while, or ask for the field you need."
            return stopped("BLOCKED", "LOOKUP_LIMIT", msg, [{"level": "block", "code": "LOOKUP_LIMIT", "message": msg}], at="check")

        scope = self.scope(user, backend, catalog)
        run_sql, counted_sql, check_sql = analysis.sql, analysis.counted_sql, analysis.check_sql
        if scope is not None:
            try:
                run_sql = scope.restrict(run_sql)
                counted_sql = counted_sql and scope.restrict(counted_sql)
                check_sql = check_sql and scope.restrict(check_sql)
            except QueryRejected as e:
                return stopped("BLOCKED", e.code, e.message, [{"level": "block", "code": e.code, "message": e.message}],
                               at="check")

        t1 = time.perf_counter()
        groups: Groups | None = None
        try:
            if counted_sql and any(r != "Admin" for r in roles):
                names, rows, truncated = backend.run(counted_sql, limit)
                groups = Groups(analysis, rows)
                width = analysis.hidden_keys + analysis.hidden_counts
                names, rows = names[:-width], [r[:-width] for r in rows]
                if check_sql and any(not g.blocked and g.aggregate_release and r != "Admin" for r, g in guards.items()):
                    _, shares, cut = backend.run(check_sql, MAX_GROUPS)
                    groups.add_shares(shares if not cut else [])
            else:
                names, rows, truncated = backend.run(run_sql, limit)
        except Exception as e:  # noqa: BLE001 - database errors are reported, not raised
            msg = str(e).splitlines()[0][:300]
            # the lookup still counts: whether it failed can depend on whether it matched
            out = stopped("DB_ERROR", "DB_ERROR", msg, [*asked, {"level": "warn", "code": "DB_ERROR", "message": ""}], at="run")
            if role != "Admin":
                # error text can quote stored values (cast errors, XPath errors): only Admins see it
                out["error"]["message"] = (
                    f"The database rejected the query ({type(e).__name__}). Its error text can quote stored values, "
                    f"so it isn't shown to {role} or kept in the audit trail. An Admin can run the same query to see it.")
            return out
        exec_ms = ms(t1)
        pipeline.append({"step": "run", "ms": exec_ms})

        fail_closed = len(names) != len(analysis.outputs)
        if fail_closed:
            analysis.outputs = [Output(i, n, None) for i, n in enumerate(names)]
        for i, o in enumerate(analysis.outputs):      # an expanded * lost the column's own spelling (CARD_NO)
            if o.sources and len(o.sources) == 1 and o.sources[0].column.lower() == names[i].lower():
                entry = catalog.get((o.sources[0].table.lower(), names[i].lower()))
                names[i] = entry["column"] if entry else names[i]

        views: dict[str, Any] = {}
        masked_cols_all: set[str] = set()
        mask_total = 0.0
        for r in roles:
            g = guards[r]
            if g.blocked:
                views[r] = {"blocked": True, "flags": g.flags}
                continue
            t2 = time.perf_counter()
            plans = self.plan(analysis, r, catalog, policy, g, names, chosen[r])
            known = self.known_names(backend, catalog) if any(p.strategy == SCRUB for p in plans) else frozenset()
            masked_rows, spans, masked_cells = self.mask_rows(rows, plans, r, policy, known, chosen[r])
            flags = list(g.flags)
            risk = None
            if r != "Admin":
                hidden, notes = self._suppress(analysis, plans, masked_rows, groups)
                masked_cells += hidden
                flags += notes
                secret_tags = {t for t in TAGS if policy.get(t, {}).get(r, REDACT) != CLEAR}
                stored = self.exit.load(backend, catalog)
                clear = [i for i, p in enumerate(plans) if p.strategy == CLEAR]
                if any(self.exit.leak(row[i], stored, secret_tags, sql) for row in masked_rows for i in clear):
                    flags.insert(0, {"level": "block", "code": "EXIT_CHECK",
                                     "message": "Held at the exit: a column believed to be harmless contained a customer's "
                                                "identifier. Nothing was shown and the attempt was reported."})
                    views[r] = {"blocked": True, "flags": flags}
                    continue
                text_policy = text_rules(policy, r, chosen[r])
                # k is counted against whole tables, which a scoped user may not read: left out for them
                risk = None if scope is not None else self.reid.measure(backend, catalog, plans, masked_rows, lambda v, p: self.masker.apply(
                    _jsonable(v), p.strategy, p.kind, text_policy=text_policy)[0] if p.strategy != CLEAR else _jsonable(v))
            if scope is not None:
                flags.append({"level": "info", "code": "ASSIGNED_ONLY",
                              "message": f"Only customers of your branch, {scope.branch}, are included." if scope.branch else
                              "Only customers assigned to you, directly or through an open case, are included."})
            if fail_closed:
                flags.append({"level": "warn", "code": "FAIL_CLOSED",
                              "message": "Result shape did not match the analysed query: every column masked."})
            # the bank's own column names: a title the user made up could hold anything
            masked_cols_all.update(c for p in plans if p.strategy != CLEAR for c in [s["column"] for s in p.sources] or ["untraced"])
            mask_ms = ms(t2)
            mask_total += mask_ms
            views[r] = {
                "blocked": False, "purpose": chosen[r].key,
                "columns": [{"name": p.name, "strategy": p.strategy, "kind": p.kind, "tags": p.tags, "derived": p.derived,
                             "sources": p.sources, "reason": p.reason, "steps": p.steps} for p in plans],
                "rows": masked_rows, "spans": spans, "masked_cells": masked_cells, "risk": risk,
                "doubts": {f"{ri}:{ci}": d for ci, p in enumerate(plans) if p.strategy == SCRUB
                           for ri, row in enumerate(masked_rows) if row[ci] is not None and (d := doubt(str(row[ci])))},
                "flags": flags, "mask_ms": mask_ms}
        pipeline.append({"step": "mask", "ms": round(mask_total, 2)})

        own = views.get(role) or next(iter(views.values()))
        if len(roles) == 1 and own["blocked"]:
            return stopped("BLOCKED", own["flags"][0]["code"], own["flags"][0]["message"], own["flags"], at="mask")
        elapsed = ms(t0)
        audit_id = self.store.log(**base, sql=sql, outcome="OK", rows=len(rows), masked_columns=sorted(masked_cols_all),
                                  flags=[f for f in own.get("flags", []) if f.get("level") != "info"],
                                  elapsed_ms=elapsed)
        return {"ok": True, "audit_id": audit_id, "executed_sql": analysis.sql,
                "qualified_sql": analysis.qualified_sql, "tables": analysis.tables, "row_count": len(rows),
                "truncated": truncated, "exec_ms": exec_ms, "elapsed_ms": elapsed, "pipeline": pipeline, "views": views}


MAX_GROUPS = 100_000


class Groups:
    """What is known about each result row's group: rows, people, and who contributes to each total."""

    def __init__(self, analysis: Analysis, rows: list[tuple]):
        k, c = analysis.hidden_keys, analysis.hidden_counts
        self.keys = [tuple(str(v) for v in r[len(r) - k - c:len(r) - c]) for r in rows]
        self.rows = [int(r[-c] or 0) for r in rows]
        self.people = [min(int(n or 0) for n in r[-c:]) for r in rows]
        self.shares: dict[tuple, tuple[int, float, float]] = {}

    def add_shares(self, rows: list[tuple]) -> None:
        for *key, total_no, people, top, everybody in rows:
            self.shares[(*map(str, key), int(total_no))] = (int(people or 0), float(top or 0), float(everybody or 0))

    def too_small(self, r: int, totals: list[int] | None) -> str | None:
        """Why this row's aggregate must be hidden, or None. totals: the released SUM/AVG columns it is built from."""
        if self.rows[r] < MIN_GROUP:
            return f"<{MIN_GROUP} rows"
        if totals is None:
            return None
        if self.people[r] < MIN_GROUP or not totals:
            return f"<{MIN_GROUP} people"
        for t in totals:
            people, top, everybody = self.shares.get((*self.keys[r], t), (0, 0.0, 0.0))
            if people < MIN_GROUP:
                return f"<{MIN_GROUP} people"
            if top > MAX_SHARE * everybody:
                return "1 person dominates"
        return None
