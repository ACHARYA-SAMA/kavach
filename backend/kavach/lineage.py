"""Query interception: parse a user's SQL, refuse anything but a read, and trace every output column back
to the physical table columns it was computed from. Masking decisions are made on that lineage, so
aliases, CTEs, sub-queries, UNIONs and functions cannot launder a sensitive value."""
from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope
from sqlglot.schema import MappingSchema

SQLGLOT_DIALECT = {"sqlite": "sqlite", "postgres": "postgres", "mysql": "mysql"}

_FORBIDDEN_NODES = tuple(getattr(exp, n) for n in (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command", "Merge", "TruncateTable", "Into",
    "Pragma", "Set", "Use", "Copy", "Attach", "Detach", "Grant", "Revoke", "Transaction", "Commit", "Rollback",
    "LoadData", "Analyze", "Kill") if hasattr(exp, n))
_FORBIDDEN_FUNCS = {
    "load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "pg_read_file", "pg_read_binary_file",
    "pg_sleep_for", "pg_sleep_until", "repeat",
    "pg_ls_dir", "pg_stat_file", "lo_import", "lo_export", "lo_get", "dblink", "dblink_exec", "pg_sleep",
    "sleep", "benchmark", "load_file", "set_config", "pg_terminate_backend", "pg_cancel_backend",
    "pg_reload_conf", "query_to_xml", "database_to_xml", "pg_logdir_ls", "sys_exec", "sys_eval",
    "extractvalue", "updatexml"}
_STAT_AGGS = tuple(getattr(exp, n) for n in ("Sum", "Avg", "Stddev", "StddevPop", "StddevSamp", "Variance",
                                               "VariancePop") if hasattr(exp, n))
_PREDICATE_OPS = tuple(getattr(exp, n) for n in ("EQ", "NEQ", "GT", "GTE", "LT", "LTE", "Like", "ILike", "In",
                                                   "Between", "RegexpLike", "Glob", "NullSafeEQ") if hasattr(exp, n))


# Functions sqlglot has no class for. Only these are known to look at nothing but their arguments; any other
# (table_to_xml('cards', ...), ts_stat('select ...')) may read tables by itself, so its output is never trusted.
_PURE_FUNCS = {"total", "printf", "format", "typeof", "julianday", "strftime", "unixepoch", "date_format", "to_char",
               "quote", "zeroblob", "char", "octet_length", "likely", "unlikely", "glob"}
_STATE_NODES = tuple(getattr(exp, n) for n in ("Parameter", "SessionParameter", "Placeholder") if hasattr(exp, n))
_RECORD_NODES = tuple(getattr(exp, n) for n in ("TableColumn", "Table") if hasattr(exp, n))


MAX_STEPS = 50_000      # tracing a query that doubles itself at every level would otherwise never end
_budget = threading.local()


class QueryRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Source:
    table: str
    column: str
    agg: str | None      # 'count' | 'stat' | None (row-level)
    direct: bool         # value passes through unchanged (no function or operator)


@dataclass
class Output:
    index: int
    name: str
    sources: list[Source] | None       # None = lineage could not be proven: fail closed
    aggregate: bool = False             # value is an aggregate of the outer query (subject to small-cell suppression)
    inner_count: str = ""               # a COUNT from a sub-query: 'plain' (the value is the count) or 'computed'
    stats: list[int] = field(default_factory=list)   # which released SUM/AVG columns of the check query it needs
    steps: list[str] = field(default_factory=list)   # functions and sub-queries the value passed through


@dataclass
class Ctx:
    """What the tracer knows on the way down. `seen` is shared by every level of one output column."""
    root: bool = False          # still in the outer query, where group sizes can be checked
    untouched: bool = True      # no function or operator has changed the value so far
    seen: dict = field(default_factory=lambda: {"steps": []})

    def inner(self) -> Ctx:
        return replace(self, root=False)

    def step(self, name: str) -> None:
        if name not in self.seen["steps"]:
            self.seen["steps"].append(name)


@dataclass
class Use:
    table: str
    column: str
    clause: str          # 'filter' | 'group' | 'order' | 'link' (matched with another plain column)
    op: str
    bare: bool = True    # the column itself is the operand (not wrapped in a function)
    patterns: tuple[str, ...] = ()   # whole column searched for text spelled out here: no digits, no @
    typed: int = 0       # how many whole values, spelled out here as text, the column is compared with
    other: tuple[str, str] = ("", "")      # the column a link matches it with


@dataclass
class Analysis:
    sql: str                        # regenerated from the parse tree: exactly what was analysed runs
    qualified_sql: str
    outputs: list[Output]
    uses: list[Use] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    counted_sql: str | None = None   # same query plus hidden columns: group keys, then rows, then people per table
    hidden_keys: int = 0
    hidden_counts: int = 0
    check_sql: str | None = None     # per group: for each total, how many people contribute, the largest share, the sum
    parse_ms: float = 0
    trace_ms: float = 0


def _normalise(tree: exp.Expression, dialect: str) -> exp.Expression:
    """Fold identifier case the way each engine resolves names, so cards.card_no and "CARD_NO" meet."""
    for ident in tree.find_all(exp.Identifier):
        if dialect in ("sqlite", "mysql") or not ident.quoted:
            ident.set("this", ident.this.lower())
    return tree


def _schema_for(schema: dict[str, list[tuple[str, str]]], dialect: str) -> MappingSchema:
    fold = (lambda s: s.lower()) if dialect in ("sqlite", "mysql") else (lambda s: s)
    mapping = {fold(t): {fold(c): "text" for c, _ in cols} for t, cols in schema.items()}
    return MappingSchema(mapping, dialect=SQLGLOT_DIALECT[dialect], normalize=False)


def _validate(root: exp.Expression) -> None:
    if not isinstance(root, (exp.Select, exp.SetOperation, exp.Subquery)):
        raise QueryRejected("NOT_A_READ", f"Only SELECT queries are allowed (got {root.key.upper()}).")
    for node in root.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise QueryRejected("NOT_A_READ", f"{node.key.upper()} is not allowed: Kavach is read-only.")
        if isinstance(node, _STATE_NODES):
            # MySQL keeps @x between queries: SELECT @x := card_no, then SELECT @x
            raise QueryRejected("VARIABLE", "Variables and placeholders are not allowed.")
        if isinstance(node, (exp.Limit, exp.Offset, exp.Fetch)):
            n = node.args.get("count") if isinstance(node, exp.Fetch) else node.expression
            if n is not None and not isinstance(n, exp.Literal):
                raise QueryRejected("LIMIT_EXPRESSION", "LIMIT and OFFSET must be plain numbers: the number of rows "
                                                        "returned would reveal a computed value.")
        if (isinstance(node, (exp.Unnest, exp.Values)) or isinstance(node, exp.Lateral) and not isinstance(node.this, exp.Subquery)
                or isinstance(node, exp.Table) and not isinstance(node.this, exp.Identifier)):
            # how many rows these make can depend on a hidden value: LATERAL generate_series(1, ascii(pan_no))
            raise QueryRejected("UNKNOWN_TABLE", "Table functions and VALUES lists are not allowed: query the bank "
                                                 "tables directly.")
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in _FORBIDDEN_FUNCS:
                raise QueryRejected("FORBIDDEN_FUNCTION", f"Function {name}() is blocked.")


def _leftmost(scope: Scope) -> Scope:
    while scope.set_operation_scopes:
        scope = scope.set_operation_scopes[0]
    return scope


def _indexes_of(scope: Scope, name: str) -> list[int]:
    """Positions of an output name. Names are compared exactly: _normalise already folded them where the database
    does, and PostgreSQL treats "X" and x as two columns."""
    return [i for i, p in enumerate(_leftmost(scope).expression.expressions) if p.alias_or_name == name]


def _resolve(scope: Scope, table: str):
    """Find the source behind a column's table alias, walking out through correlated sub-queries."""
    s = scope
    while s is not None:
        src = s.sources.get(table)
        if src is not None:
            return src
        s = s.parent
    return None


def _lineage_at(scope: Scope, idx: int, agg: str | None, direct: bool, ctx: Ctx) -> list[Source] | None:
    if scope.set_operation_scopes:
        branches = []
        for branch in scope.set_operation_scopes:
            r = _lineage_at(branch, idx, agg, direct, ctx.inner())
            if r is None:
                return None
            branches.append(r)
        out = [s for b in branches for s in b]
        if out and any(not b for b in branches):
            # a literal branch would let a caller feed chosen values through the same mask (token oracle)
            out = [Source(s.table, s.column, s.agg, False) for s in out]
        return out
    projections = scope.expression.expressions
    if idx >= len(projections):
        return None
    return _trace(projections[idx], scope, agg, direct, ctx)


def _child_scope(scope: Scope, select: exp.Expression) -> Scope | None:
    for child in scope.subquery_scopes:
        if child.expression is select:
            return child
    return None


def _trace(node: exp.Expression, scope: Scope, agg: str | None, direct: bool, ctx: Ctx) -> list[Source] | None:
    _budget.left -= 1
    if _budget.left < 0:
        raise QueryRejected("TOO_COMPLEX", "This question is too deeply nested to check. Ask it more simply.")
    if isinstance(node, exp.Alias):
        return _trace(node.this, scope, agg, direct, ctx)
    if isinstance(node, _RECORD_NODES):
        # a whole table row passed as a value (to_jsonb(c), array_agg(c)) carries every column: fail closed
        return None
    if isinstance(node, exp.Star) or isinstance(node, exp.Column) and isinstance(node.this, exp.Star):
        # COUNT(*) reveals no values; anything else over a whole row (row_to_json(t.*)) can't be traced
        return [] if agg == "count" else None
    if isinstance(node, exp.Column):
        src = _resolve(scope, node.table)
        if isinstance(src, exp.Table):
            return [Source(src.name, node.name, None if agg == "raw" else agg, direct)]
        if isinstance(src, Scope):
            if agg == "stat":
                agg = "raw"     # a total over a sub-query can't be checked for how many people it covers
            if src.is_cte and src.parent and src not in src.parent.cte_scopes:
                return None     # a recursive CTE reading itself: columns can shift sideways on every step
            at = _indexes_of(src, node.name)
            ctx.step(node.table)
            return _lineage_at(src, at[0], agg, direct, ctx.inner()) if len(at) == 1 else None
        return None
    if isinstance(node, exp.Exists):
        return []               # yes or no; what it tests is inspected where it is tested
    if isinstance(node, (exp.Subquery, exp.Select, exp.SetOperation)):
        child = _child_scope(scope, node.this if isinstance(node, exp.Subquery) else node)
        if child is None:
            return None
        found: list[Source] = []
        for i in range(len(_leftmost(child).expression.expressions)):      # (a, b) IN (SELECT x, y): all of them
            r = _lineage_at(child, i, agg, False, ctx.inner())
            if r is None:
                return None
            found += r
        return found
    if agg == "count" and not isinstance(node, exp.Distinct):
        agg = "raw"             # COUNT(x) where x is computed further down answers yes/no questions about its inputs
    if isinstance(node, exp.Window):
        # a windowed aggregate is still one value per row: treat as row-level
        return _trace(node.this, scope, "raw", False, ctx)
    if isinstance(node, exp.Anonymous) and node.name.lower() not in _PURE_FUNCS:
        return None
    if isinstance(node, exp.Filter) and not isinstance(node.this, exp.Count):
        ctx.seen["aggregate"] = ctx.root
        agg = "raw"             # SUM(x) FILTER (WHERE id = ...) can single out one record
    if isinstance(node, (exp.Func, exp.Binary)) and not isinstance(node, (exp.And, exp.Or)):
        ctx.step(node.name.lower() if isinstance(node, exp.Anonymous)
                 else node.sql_name().lower() if isinstance(node, exp.Func) else node.key)
    next_agg = agg
    if agg is None and isinstance(node, exp.AggFunc):
        if ctx.root:
            ctx.seen["aggregate"] = True
        if isinstance(node, exp.Count):
            arg = node.this
            if isinstance(arg, exp.Distinct):
                arg = arg.expressions[0] if len(arg.expressions) == 1 else arg
            # COUNT(*) / COUNT(col) reveal no values; COUNT(CASE WHEN card_no LIKE ...) is a search oracle
            bare = arg is None or isinstance(arg, (exp.Star, exp.Column))
            next_agg = "count" if bare else "raw"
            if not ctx.root and ctx.seen.get("inner_count") != "computed":
                ctx.seen["inner_count"] = "plain" if ctx.untouched else "computed"
        elif isinstance(node, _STAT_AGGS) and ctx.root:
            next_agg = "stat"
        else:
            next_agg = "raw"
        if not ctx.root:
            ctx.seen["nested"] = True
    out = []
    below = replace(ctx, untouched=False)
    for child in node.iter_expressions():
        plain_total = agg is None and next_agg == "stat" and isinstance(child, exp.Column)
        r = _trace(child, scope, next_agg, plain_total, below)
        if r is None:
            return None
        out += r
    return out


def _operand_sources(operand: exp.Expression, scope: Scope) -> list[Source] | None:
    if isinstance(operand, (exp.Tuple, exp.Array)):
        out: list[Source] = []
        for e in operand.expressions:
            r = _trace(e, scope, None, True, Ctx())
            if r is None:
                return None
            out += r
        return out
    return _trace(operand, scope, None, True, Ctx())


def _conditions(node: exp.Expression) -> Iterator[exp.Expression]:
    """The separate tests inside a WHERE / HAVING / ON, with AND, OR, NOT and brackets taken apart."""
    if isinstance(node, (exp.Where, exp.Having, exp.Not, exp.Paren)):
        yield from _conditions(node.this)
    elif isinstance(node, (exp.And, exp.Or)):
        yield from _conditions(node.left)
        yield from _conditions(node.right)
    else:
        yield node


def _plain(sources: list[Source] | None) -> bool:
    return bool(sources) and all(s.direct for s in sources)


def _links(*sides: list[Source]) -> Iterator[Use]:
    """Two columns matched with each other. If one is shown in clear, it gives away the other wherever they meet."""
    for i, side in enumerate(sides):
        for s in side:
            for o in (o for j, rest in enumerate(sides) if j != i for o in rest):
                if (s.table, s.column) != (o.table, o.column):
                    yield Use(s.table, s.column, "link", "=", other=(o.table, o.column))


def _join_sides(cond: exp.Expression, scope: Scope) -> tuple[list[Source], list[Source]] | None:
    """A plain column = a plain column, or a plain column IN (SELECT one plain column): a link between tables."""
    if isinstance(cond, exp.EQ):
        sides = [_operand_sources(o, scope) if isinstance(o, exp.Column) else None for o in (cond.left, cond.right)]
        return (sides[0], sides[1]) if all(_plain(s) for s in sides) else None
    if isinstance(cond, exp.In) and isinstance(cond.this, exp.Column) and cond.args.get("query") is not None:
        query = cond.args["query"]
        child = _child_scope(scope, query.this if isinstance(query, exp.Subquery) else query)
        if child is not None and len(_leftmost(child).expression.expressions) == 1:
            mine, theirs = _operand_sources(cond.this, scope), _lineage_at(child, 0, None, True, Ctx())
            return (mine, theirs) if _plain(mine) and _plain(theirs) else None
    return None


def _condition_uses(cond: exp.Expression, scope: Scope) -> Iterator[Use]:
    """Everything a condition tests, except IS NULL on a plain column."""
    op = cond.key.upper()
    if (isinstance(cond, exp.Is) and isinstance(cond.this, exp.Column) and isinstance(cond.expression, exp.Null)
            and _plain(_operand_sources(cond.this, scope))):
        return
    if sides := _join_sides(cond, scope):
        yield from _links(*sides)
        return
    if isinstance(cond, _PREDICATE_OPS):
        operands = list(cond.iter_expressions()) + list(cond.args.get("expressions") or [])
        if cond.args.get("query") is not None:
            operands.append(cond.args["query"])
    else:
        operands = [cond]      # instr(card_no, '4111'), card_no IS '4111...', a bare column used as a truth value
    operands = list(dict.fromkeys(operands))
    for operand in operands:
        t = _operand_sources(operand, scope)
        if t is None:
            yield Use("?", "?", "filter", op, False)
            continue
        inner = operand.this if isinstance(operand, (exp.Lower, exp.Upper)) else operand
        # the pattern must be spelled out here: one built from pieces could hold any digits
        others = [o for o in operands if o is not operand]
        spelled = all(isinstance(o, exp.Literal) and o.is_string for o in others)
        patterns = tuple(str(o.this) for o in others) if (
            spelled and isinstance(inner, exp.Column) and isinstance(cond, (exp.EQ, exp.NEQ, exp.Like, exp.ILike, exp.In))
            and not any(re.search(r"[\d@]", str(o.this)) for o in others)) else ()
        for s in t:
            if s.agg != "count":
                yield Use(s.table, s.column, "filter", op, isinstance(operand, exp.Column) and s.direct, patterns,
                          len(others) if spelled else 0)


def _named_sources(key: exp.Expression, scope: Scope, columns: dict[str, set[str]]) -> list[Source] | None:
    """Sources of an ORDER BY expression that mentions output names. Databases disagree on whether a name inside an
    expression means the output or the table column, so both count."""
    if key.find(exp.Query) or any(f.name.lower() not in _PURE_FUNCS for f in key.find_all(exp.Anonymous)):
        return None
    out: list[Source] = []
    for c in key.find_all(exp.Column):
        found = [_trace(c, scope, None, False, Ctx())] if c.table else [
            _lineage_at(scope, i, None, False, Ctx()) for i in _indexes_of(scope, c.name)]
        if not c.table:
            for src in scope.sources.values():
                if isinstance(src, exp.Table):
                    found += [[Source(src.name, c.name, None, False)]] if c.name in columns.get(src.name, ()) else []
                else:
                    found += [_lineage_at(src, i, None, False, Ctx()) for i in _indexes_of(src, c.name)]
        if not found or any(f is None for f in found):
            return None
        out += [replace(s, direct=False) for f in found for s in f]
    return out


def _key_uses(keys: list[exp.Expression], clause: str, scope: Scope, columns: dict[str, set[str]]) -> Iterator[Use]:
    """GROUP BY / ORDER BY / PARTITION BY keys, given as expressions, output names or positions."""
    for key in keys:
        key = key.this if isinstance(key, exp.Ordered) else key
        at: list[int] = []
        if isinstance(key, exp.Literal) and not key.is_string:
            at = [int(key.this) - 1]
        elif isinstance(key, exp.Column) and not key.table:
            at = _indexes_of(scope, key.name)
        plain = bool(at) or isinstance(key, exp.Column)
        if at:
            traced = [_lineage_at(scope, i, None, True, Ctx()) for i in at]
            t = None if any(x is None for x in traced) else [s for x in traced for s in x]
        elif any(not c.table for c in key.find_all(exp.Column)):
            t = _named_sources(key, scope, columns)
        else:
            t = _operand_sources(key, scope)
        if t is None:
            yield Use("?", "?", clause, clause.upper(), False)
        if plain:      # a UNION can feed two columns into one key, which lines their equal values up
            yield from _links(*([s] for s in t or [] if s.agg != "count"))
        for s in t or []:
            if s.agg != "count":
                yield Use(s.table, s.column, clause, f"{clause.upper()} BY", plain and s.direct)


def _merge_uses(scope: Scope) -> Iterator[Use]:
    """UNION / INTERSECT / EXCEPT compare rows, so a guessed value in one branch is tested against the other."""
    for i in range(len(_leftmost(scope).expression.expressions)):
        branches = [_lineage_at(b, i, None, True, Ctx()) for b in scope.set_operation_scopes]
        if all(b and all(s.direct for s in b) for b in branches):
            yield from _links(*branches)
            continue
        for s in (s for b in branches for s in b or []):
            if s.agg != "count":
                yield Use(s.table, s.column, "filter", scope.expression.key.upper(), False)


def _column_uses(root: Scope, columns: dict[str, set[str]]) -> list[Use]:
    """Every place a column steers the result without being shown: conditions, grouping, ordering, windows
    and row comparison, across every scope."""
    uses: list[Use] = []
    for scope in root.traverse():
        sel = scope.expression
        order = sel.args.get("order")
        if order:
            uses += _key_uses(order.expressions, "order", scope, columns)
        if isinstance(sel, exp.SetOperation) and not (isinstance(sel, exp.Union) and sel.args.get("distinct") is False):
            uses += _merge_uses(scope)
        if not isinstance(sel, exp.Select):
            continue
        joins = list(scope.find_all(exp.Join))      # joins inside brackets hang off the table, not the SELECT
        if any(j.args.get("using") for j in joins):
            uses.append(Use("?", "?", "filter", "USING", False))
        for clause in [sel.args.get("where"), sel.args.get("having"), *(j.args.get("on") for j in joins)]:
            for cond in _conditions(clause) if clause else ():
                uses += _condition_uses(cond, scope)
        group = sel.args.get("group")
        if group:
            keys = list(group.expressions)
            for extra in ("rollup", "cube", "grouping_sets"):
                for g in group.args.get(extra) or []:
                    keys += list(g.find_all(exp.Column)) if isinstance(g, exp.Expression) else []
            uses += _key_uses(keys, "group", scope, columns)
        if sel.args.get("distinct"):
            on = sel.args["distinct"].args.get("on")
            keys = on.expressions if isinstance(on, exp.Tuple) else [on] if on else []
            uses += _key_uses([p.unalias() for p in sel.expressions] + list(keys), "group", scope, columns)
        for w in scope.find_all(exp.Window):
            uses += _key_uses(list(w.args.get("partition_by") or []), "group", scope, columns)
            uses += _key_uses(w.args["order"].expressions if w.args.get("order") else [], "order", scope,
                              columns)
    return uses


def computed(sources: list[Source] | None, hides: Callable[[str, str], bool]) -> bool:
    """A value worked out from a hidden column, or from something that can't be traced. COUNT of a plain column isn't."""
    return sources is None or any(s.agg != "count" and not (s.direct and s.agg is None) and hides(s.table, s.column)
                                  for s in sources)


def _blank(ran: exp.Expression, analysed: exp.Expression, root: Scope, hides: Callable[[str, str], bool],
           dialect: str) -> exp.Expression:
    """The same query with every such value, at every level, replaced by NULL before the database sees it. Masking it
    afterwards is too late: whether it came back empty, failed or took long already answers a question about the column
    (CASE WHEN pan_no LIKE 'O%' THEN 1 END)."""
    ran = ran.copy()
    scopes = {id(s.expression): s for s in root.traverse()}
    mine, theirs = list(ran.find_all(exp.Select)), list(analysed.find_all(exp.Select))
    if len(mine) != len(theirs) or any(len(a.expressions) != len(b.expressions) or id(b) not in scopes
                                       for a, b in zip(mine, theirs)):
        raise QueryRejected("LINEAGE_ERROR", "Could not match every part of the query to its columns. Try writing it more simply.")
    todo = [(p, _lineage_at(scopes[id(b)], i, None, True, Ctx())) for a, b in zip(mine, theirs)
            for i, p in enumerate(a.expressions)]
    for p, sources in todo:
        if computed(sources, hides):
            totals = any(not isinstance(f.parent, exp.Window) and f.parent_select is p.parent_select
                         for f in p.find_all(exp.AggFunc))      # still one row, where a total made it one row
            p.replace(exp.alias_(exp.Max(this=exp.Null()) if totals else exp.Null(),
                                 p.alias or p.sql(dialect=dialect)[:60], quoted=True))
    return ran


PersonKey = str | tuple[str, str, str, str]     # a column, or (column, table, its column, owner column) to look the owner up


def whose(t: exp.Table, key: PersonKey) -> exp.Expression:
    """Who a row of t belongs to. A row keyed by account number belongs to the account's owner, not the account:
    one customer's five accounts are one person."""
    name = t.args["alias"].this if t.args.get("alias") else t.this
    if isinstance(key, str):
        return exp.Column(this=exp.to_identifier(key, quoted=True), table=name.copy())
    col, via, via_col, owner = key
    mine = exp.Column(this=exp.to_identifier(col, quoted=True), table=name.copy())
    return exp.select(exp.column(owner, table="kavach_owner", quoted=True)).from_(
        exp.Table(this=exp.to_identifier(via), alias=exp.TableAlias(this=exp.to_identifier("kavach_owner")))).where(
        exp.column(via_col, table="kavach_owner", quoted=True).eq(mine)).subquery()


def _check_query(original: exp.Select, schema: dict[str, list[tuple[str, str]]], person_keys: dict[str, PersonKey],
                 ) -> tuple[list[exp.Expression], list[list[int]], exp.Expression | None]:
    """For every plain SUM/AVG column: who contributes to it, and how much does the largest contributor hold?

    Returns the group keys, the totals each output depends on, and a query that adds up |amount| per person inside
    each group, then reports per group: contributing people, the top person's amount, everybody's amount. Counting
    rows is not enough: a join repeats one person's rows, and empty or tiny rows pad a group with strangers."""
    tables = {(t.alias_or_name if t.args.get("alias") else t.name).lower(): t
              for t in original.find_all(exp.Table) if t.parent_select is original}
    cols = {t.lower(): {c.lower() for c, _ in cs} for t, cs in schema.items()}

    def owner(c: exp.Column) -> exp.Table | None:
        if c.table:
            return tables.get(c.table.lower())
        found = [t for t in tables.values() if c.name.lower() in cols.get(t.name.lower(), ())]
        return found[0] if len(found) == 1 else None

    group = original.args.get("group")
    if group and any(group.args.get(x) for x in ("rollup", "cube", "grouping_sets", "totals")):
        return [], [], None
    keys: list[exp.Expression] = []
    for g in group.expressions if group else []:
        if isinstance(g, exp.Literal) and not g.is_string:
            g = original.expressions[int(g.this) - 1].unalias()
        elif isinstance(g, exp.Column) and not g.table and owner(g) is None:
            g = next((p.unalias() for p in original.expressions if p.alias_or_name.lower() == g.name.lower()), g)
        keys.append(g.copy())

    totals: dict[str, tuple[exp.Column, exp.Expression]] = {}
    needs: list[list[int]] = []
    for p in original.expressions:
        mine: list[int] = []
        for agg in p.find_all(*_STAT_AGGS):
            c, t = agg.this, owner(agg.this) if isinstance(agg.this, exp.Column) else None
            key = person_keys.get(t.name.lower()) if t is not None else None
            if key is None:
                mine.append(-1)      # can't tell whose money it is: never released
                continue
            who = whose(t, key)
            totals.setdefault(c.sql(), (c, who))
            mine.append(list(totals).index(c.sql()))
        needs.append(mine)
    if not totals:
        return keys, needs, None

    parts = []
    for c, who in totals.values():
        inner = original.copy()
        for arg in ("order", "limit", "offset", "having", "distinct", "windows", "group"):
            inner.set(arg, None)
        inner.set("expressions", [exp.alias_(k.copy(), f"g{i}") for i, k in enumerate(keys)]
                  + [exp.alias_(exp.Sum(this=exp.Abs(this=c.copy())), "held")])
        inner.set("group", exp.Group(expressions=[k.copy() for k in keys] + [who.copy()]))
        g = [exp.column(f"g{i}", table="p") for i in range(len(keys))]
        outer = exp.select(*g, exp.Literal.number(len(parts)).as_("total_no"),
                           "COUNT(CASE WHEN p.held > 0 THEN 1 END) AS people", "MAX(p.held) AS top",
                           "SUM(p.held) AS everybody").from_(inner.subquery("p"))
        parts.append(outer.group_by(*g) if g else outer)
    query = parts[0]
    for part in parts[1:]:
        query = exp.union(query, part, distinct=False)
    return keys, needs, query


def analyze(sql: str, dialect: str, schema: dict[str, list[tuple[str, str]]],
            person_keys: dict[str, PersonKey] | None = None,
            hides: Callable[[str, str], bool] | None = None) -> Analysis:
    """person_keys maps a table to the column that says whose row it is (customer, else account). hides says which
    columns this person may not see: nothing computed from them is sent to the database."""
    _budget.left = MAX_STEPS
    d = SQLGLOT_DIALECT[dialect]
    text = sql.strip().rstrip(";").strip()
    if not text:
        raise QueryRejected("EMPTY", "Write a query first.")
    t0 = time.perf_counter()
    try:
        statements = [s for s in sqlglot.parse(text, read=d) if s is not None]
    except SqlglotError as e:          # an unfinished quote fails in the tokenizer, before the parser
        raise QueryRejected("PARSE_ERROR", str(e).splitlines()[0] if str(e) else "The query couldn't be read.") from e
    if len(statements) != 1:
        raise QueryRejected("MULTI_STATEMENT", "Send one statement at a time.")
    original = statements[0]
    parse_ms = (time.perf_counter() - t0) * 1000
    _validate(original)

    known = {t.lower() if dialect != "postgres" else t for t in schema}
    cte_names = [c.alias_or_name.lower() for c in original.find_all(exp.CTE)]
    ctes = set(cte_names)
    if len(ctes) != len(cte_names) or ctes & {k.lower() for k in known}:
        raise QueryRejected("SHADOWED_TABLE", "Give each WITH query its own name, different from the bank tables: "
                                              "a reused name can mean two things at once.")
    tables = []
    for t in original.find_all(exp.Table):
        name = t.name if dialect == "postgres" and t.this and t.this.quoted else t.name.lower()
        if name.lower() in ctes and not t.args.get("db"):
            continue
        if t.args.get("db") or t.args.get("catalog"):
            db = t.args["db"].name.lower() if t.args.get("db") else ""
            if db not in ("", "public", "main", "saffron_bank"):
                raise QueryRejected("UNKNOWN_TABLE", f"Table {t.sql(dialect=d)} is outside the bank schema.")
        if name not in known:
            raise QueryRejected("UNKNOWN_TABLE", f"Unknown table '{t.name}'. Allowed: {', '.join(sorted(known))}.")
        tables.append(name)

    t1 = time.perf_counter()
    try:
        analysed = qualify(_normalise(original.copy(), dialect), schema=_schema_for(schema, dialect), dialect=d,
                           quote_identifiers=False, validate_qualify_columns=True)
        root = build_scope(analysed)
    except (SqlglotError, ValueError, KeyError) as e:
        raise QueryRejected("LINEAGE_ERROR", f"Could not resolve columns: {str(e).splitlines()[0]}") from e
    if root is None:
        raise QueryRejected("LINEAGE_ERROR", "Could not build query scope.")

    fold = (lambda x: x.lower()) if dialect in ("sqlite", "mysql") else (lambda x: x)
    columns = {fold(t): {fold(c) for c, _ in cols} for t, cols in schema.items()}
    left = _leftmost(root)
    simple_root = isinstance(original, exp.Select) and not root.set_operation_scopes
    outputs = []
    for i, proj in enumerate(left.expression.expressions):
        if isinstance(proj, exp.Star) or isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star):
            raise QueryRejected("LINEAGE_ERROR", "Could not expand '*' against the schema.")
        ctx = Ctx(root=simple_root)
        srcs = _lineage_at(root, i, None, True, ctx)
        if ctx.seen.get("nested") and srcs is not None:
            srcs = [s if s.agg == "count" else Source(s.table, s.column, None, False) for s in srcs]
        outputs.append(Output(i, proj.alias_or_name, srcs, bool(ctx.seen.get("aggregate")),
                              ctx.seen.get("inner_count", ""), steps=ctx.seen["steps"][:6]))

    counted = check = None
    keys: list[exp.Expression] = []
    counts: list[exp.Expression] = []
    starred = any(isinstance(p, exp.Star) or isinstance(p, exp.Column) and isinstance(p.this, exp.Star)
                  for sel in original.find_all(exp.Select) for p in sel.expressions)
    # with a *, databases and the analysis may order columns differently: run the expanded query that was analysed
    ran = analysed if starred else original
    if hides:
        ran = _blank(ran, analysed, root, hides, d)
    if simple_root and any(o.aggregate for o in outputs):
        # same query plus hidden columns: what each group is, how many rows, how many people in each table it reads
        counts = [exp.Count(this=exp.Star())]
        for t in ran.find_all(exp.Table):
            key = (person_keys or {}).get(t.name.lower())
            if key and t.parent_select is ran and t.name.lower() not in ctes:
                counts.append(exp.Count(this=exp.Distinct(expressions=[whose(t, key)])))
        keys, needs, check_tree = _check_query(ran, schema, person_keys or {})
        for o, need in zip(outputs, needs):
            o.stats = need
        tree = ran.copy()
        for i, c in enumerate([*keys, *counts]):
            tree = tree.select(exp.alias_(c.copy(), f"kavach_hidden_{i}"), copy=False)
        counted = tree.sql(dialect=d, comments=False)
        check = check_tree.sql(dialect=d, comments=False) if check_tree is not None else None
    # comments are dropped: MySQL executes /*! ... */ and the analysis never saw what is inside
    return Analysis(sql=ran.sql(dialect=d, comments=False),
                    qualified_sql=analysed.sql(dialect=d, pretty=True, comments=False), outputs=outputs,
                    uses=_column_uses(root, columns), tables=sorted(set(tables)), counted_sql=counted,
                    hidden_keys=len(keys), hidden_counts=len(counts), check_sql=check,
                    parse_ms=round(parse_ms, 2), trace_ms=round((time.perf_counter() - t1) * 1000, 2))
