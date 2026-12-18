"""What the audit trail and its exports may keep: who, when, what kind of question, the purpose and the outcome.

Never the values inside a question, a database's own error text, or a record key after its grant has ended. Rows
written before this rule (scrubbed = 0) go through `older()` on every read, so they can't be shown again as they were;
`kavach audit-clean` rewrites them in place when an operator decides to (docs/audit-retention.md)."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import sqlglot
from sqlglot import exp

from . import connectors, purposes, settings

WITHHELD = "[query text not kept: it was refused before it could be read safely]"
GLASS_EVENT = "break-glass: one field of one record"

# Flags whose messages Kavach writes from fixed wording and schema names only. Every other code is kept as its code
# plus the fixed sentence below, because its message can carry what someone typed or what a database said.
SAFE_CODES = {"UNTRACED_FILTER", "SEARCH_ORACLE", "PII_LOOKUP", "INFERENCE_FILTER", "AGGREGATE_HELD",
              "AGGREGATE_UNCOUNTED", "SMALL_GROUP", "EXIT_CHECK", "FAIL_CLOSED", "INFERENCE_GUARD", "OUT_OF_SCOPE",
              "ASSIGNED_ONLY"}
FIXED = {
    "EMPTY": "No query was written.",
    "PARSE_ERROR": "The query could not be read.",
    "MULTI_STATEMENT": "More than one statement was sent.",
    "NOT_A_READ": "Only SELECT queries are allowed.",
    "VARIABLE": "Variables and placeholders are not allowed.",
    "LIMIT_EXPRESSION": "LIMIT and OFFSET must be plain numbers.",
    "FORBIDDEN_FUNCTION": "A blocked function was used.",
    "SHADOWED_TABLE": "A WITH query reused a bank table's name.",
    "UNKNOWN_TABLE": "A table outside the bank schema was named.",
    "LINEAGE_ERROR": "A column could not be traced to where it is stored.",
    "TOO_COMPLEX": "The query was too deeply nested to check.",
    "LOOKUP_LIMIT": "Too many lookups by a personal value in a short time.",
    "PURPOSE": "The purpose given isn't open to this role.",
    "DB_ERROR": "The database refused the query. Its own error text can quote stored values, so it isn't kept.",
    "GLASS_ASKED": "Asked to see one masked field of one record.",
    "GLASS_APPROVED": "Approved for 15 minutes.",
    "GLASS_DENIED": "Denied.",
    "GLASS_REVOKED": "Taken back before it ran out.",
    "GLASS_UNMASKED": "The one field was shown.",
}
_LITERALS = (exp.Literal, exp.HexString, exp.BitString, exp.ByteString, exp.National, exp.RawString)


def statement(sql: str | None, dialect: str) -> str:
    """The query with every value replaced by ?, names the user made up by a1, a2, and comments dropped. If it doesn't
    parse cleanly into exactly one statement, a fixed note instead: never the raw text."""
    if not sql:
        return WITHHELD
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
        if len(trees) != 1:
            return WITHHELD
        tree = trees[0]
        for node in list(tree.find_all(*_LITERALS)):
            if not isinstance(node.parent, (exp.Limit, exp.Offset)):   # a row count is not data
                node.replace(exp.var("?"))
        bank = {n.lower() for t, cols in connectors.get(dialect).schema().items() for n in (t, *(c for c, _ in cols))}
        made_up: dict[str, str] = {}
        for node in list(tree.find_all(exp.Identifier)):
            if (name := node.name.lower()) not in bank:
                node.replace(exp.to_identifier(made_up.setdefault(name, f"a{len(made_up) + 1}")))
        for node in tree.find_all(exp.Anonymous):
            node.set("this", "unknown_function")
        return tree.sql(dialect=dialect, comments=False)
    except Exception:  # noqa: BLE001 - anything sqlglot can't handle is withheld, not stored
        return WITHHELD


def flags(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"level": f.get("level", "info"), "code": f.get("code", ""),
             "message": f.get("message", "") if f.get("code") in SAFE_CODES
             else FIXED.get(f.get("code", ""), "Details are not kept.")} for f in items]


def digest(value: Any) -> str:
    """A record key as a short keyed fingerprint: the same key always gives the same text, nobody can turn it back."""
    return "key#" + hmac.new(settings.SECRET, f"glass|{value}".encode(), hashlib.sha256).hexdigest()[:10]


def older(e: dict[str, Any]) -> dict[str, Any]:
    """An audit entry written before scrubbing existed, made safe to show or export."""
    if e.get("mode") == "break-glass":
        sql = GLASS_EVENT
    elif e.get("outcome") in ("OK", "BLOCKED", "DB_ERROR"):     # these were parsed, so their values can be found
        sql = statement(e.get("sql"), e.get("backend") or "sqlite")
    elif e.get("outcome") == "RESET":
        sql = "(demo reset)"
    else:
        sql = WITHHELD
    purpose = e.get("purpose") if e.get("purpose") in purposes.PURPOSES else None
    return {**e, "sql": sql, "flags": flags(e.get("flags") or []), "purpose": purpose}
