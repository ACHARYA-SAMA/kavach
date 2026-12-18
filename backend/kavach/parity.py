"""Parity: the same question, asked of every database under the same badge, must get the same masked answer."""
from __future__ import annotations

import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from . import connectors
from .engine import MaskingEngine
from .lineage import SQLGLOT_DIALECT


def translate(sql: str, source: str, target: str, schema: dict[str, list[tuple[str, str]]]) -> str:
    """Rewrite a query for another database: its syntax, its spelling of column names, its meaning of LIKE."""
    if source == target:
        return sql
    try:
        trees = [t for t in sqlglot.parse(sql.strip().rstrip(";"), read=SQLGLOT_DIALECT[source]) if t]
    except SqlglotError:
        return sql
    if len(trees) != 1:
        return sql
    tree = trees[0]
    real = {c.lower(): c for cols in schema.values() for c, _ in cols}
    shouting = {t.lower() for t, cols in schema.items() if all(c.isupper() for c, _ in cols)}
    uses_shouting = any(t.name.lower() in shouting for t in tree.find_all(exp.Table))
    upper_owner = {(t.alias_or_name or t.name).lower() for t in tree.find_all(exp.Table) if t.name.lower() in shouting}
    lower_names = {c.lower() for t, cols in schema.items() if t.lower() not in shouting for c, _ in cols}
    only_shouting = uses_shouting and all(t.name.lower() in shouting for t in tree.find_all(exp.Table))
    for col in tree.find_all(exp.Column):
        name = col.name.lower()
        if name not in real:
            continue
        ident = col.this
        if target != "postgres":
            ident.set("quoted", False)
            continue
        loud = col.table.lower() in upper_owner if col.table else uses_shouting and (only_shouting or name not in lower_names)
        ident.set("this", name.upper() if loud else name)
        ident.set("quoted", loud)
    if target == "postgres":
        for like in list(tree.find_all(exp.Like)):      # SQLite and MySQL ignore case here, PostgreSQL doesn't
            like.replace(exp.ILike(this=like.this, expression=like.expression))
    return tree.sql(dialect=SQLGLOT_DIALECT[target])


def _canon(v: Any) -> str:
    """One spelling per value: 13652.30 = 13652.3, '2026-01-01 10:00' = '2026-01-01T10:00', JSON key order ignored."""
    if v is None:
        return "∅"
    s = str(v)
    if re.fullmatch(r"-?\d+(\.\d+)?", s) and len(s) < 16:
        try:
            return format(Decimal(s).normalize(), "f")
        except InvalidOperation:
            return s
    if s[:1] in "{[":
        try:
            return json.dumps(json.loads(s), sort_keys=True, ensure_ascii=False)
        except ValueError:
            pass
    return re.sub(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:)", r"\1T\2", s)


def check(engine: MaskingEngine, user: dict, source: str, sql: str, limit: int, purpose: str | None) -> dict[str, Any]:
    results = []
    for key, b in connectors.backends().items():
        if not b.status()["online"]:
            results.append({"backend": key, "label": b.label, "state": "offline"})
            continue
        text = translate(sql, source, key, b.schema())
        r = engine.run(user, key, text, limit, purpose=purpose)
        view = next(iter(r["views"].values())) if r["ok"] else None
        results.append({"backend": key, "label": b.label, "state": "answered" if r["ok"] else "stopped", "sql": text,
                        "code": None if r["ok"] else r["error"]["code"], "elapsed_ms": r.get("elapsed_ms"),
                        "audit_id": r["audit_id"],
                        "rows": [[_canon(v) for v in row] for row in view["rows"]] if view else [],
                        "columns": [c["name"] for c in view["columns"]] if view else [],
                        "strategies": [c["strategy"] for c in view["columns"]] if view else []})
    live = [r for r in results if r["state"] != "offline"]
    if not live:
        return {"match": False, "rules_match": False, "compared": 0, "against": None, "results": results, "diffs": [],
                "note": "No database is online to compare."}
    base = live[0]
    diffs = []
    for r in live[1:]:
        if (r["state"], r["code"]) != (base["state"], base["code"]):
            diffs.append({"backend": r["backend"], "row": None, "column": None, "expected": base["code"] or base["state"],
                          "got": r["code"] or r["state"]})
            continue
        if Counter(map(tuple, r["rows"])) == Counter(map(tuple, base["rows"])):
            continue
        for i, (a, c) in enumerate(zip(base["rows"], r["rows"])):
            diffs += [{"backend": r["backend"], "row": i, "column": base["columns"][j], "expected": x, "got": y}
                      for j, (x, y) in enumerate(zip(a, c)) if x != y]
        if len(base["rows"]) != len(r["rows"]):
            diffs.append({"backend": r["backend"], "row": None, "column": None, "expected": f"{len(base['rows'])} rows",
                          "got": f"{len(r['rows'])} rows"})
    rules = all((r["state"], r["code"], r.get("strategies")) == (base["state"], base["code"], base.get("strategies")) for r in live)
    ordered = re.search(r"order\s+by", sql, re.I) is not None
    for r in results:
        r["row_count"] = len(r.pop("rows", []))
    return {"match": len(live) > 1 and not diffs, "rules_match": len(live) > 1 and rules, "compared": len(live), "against": base["backend"],
            "results": results, "diffs": diffs[:50],
            "note": None if not diffs or not rules else
            "Same masking everywhere, but tied or differently sorted rows came back in another order." if ordered else
            "Same masking everywhere. The query has no ORDER BY, so each database picked different rows."}
