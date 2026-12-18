"""Export the active policy as per-role masking views for DBAs who want native enforcement too.

Views can't do everything the engine does (no free-text scrubbing, no keyed tokens in SQLite, no lineage
for ad-hoc SQL), and the generated script says so where it falls back."""
from __future__ import annotations

from .connectors import quote
from .engine import effective_tag
from .masking import CLEAR, GENERALIZE, HASH, NULLIFY, PARTIAL, REDACT, SCRUB


def _cat(d: str, *parts: str) -> str:
    return f"CONCAT({', '.join(parts)})" if d == "mysql" else " || ".join(parts)


def _txt(d: str, c: str) -> str:
    return f"CAST({c} AS CHAR)" if d == "mysql" else f"CAST({c} AS TEXT)"


def _right(d: str, c: str, n: int) -> str:
    return f"substr({c}, -{n})" if d == "sqlite" else f"RIGHT({c}, {n})"


def _strip(d: str, c: str) -> str:
    return f"REPLACE(REPLACE({_txt(d, c)}, ' ', ''), '-', '')"


def expr(d: str, col: str, strategy: str, kind: str | None) -> tuple[str, str | None]:
    """SQL expression for one column, plus an optional note about a fallback."""
    c = quote(d, col)
    if strategy == CLEAR:
        return c, None
    if strategy == NULLIFY:
        return "NULL", None
    if strategy in (REDACT, SCRUB):
        note = "free text cannot be scrubbed inside a view: whole value redacted" if strategy == SCRUB else None
        return f"'[{(kind or 'PII').replace('_NUMBER', '')}]'", note
    if strategy == HASH:
        # a view can't hold the engine's key, and an unkeyed digest of a card or PAN is reversed by trying them all
        return f"'[{kind or 'PII'}]'", "a view has no key for a keyed token: redacted instead"
    if strategy == PARTIAL:
        if kind == "CARD_NUMBER":
            s = _strip(d, c)
            return _cat(d, f"substr({s}, 1, 4)", "'-XXXX-XXXX-'", _right(d, s, 4)), None
        if kind == "AADHAAR":
            return _cat(d, "'XXXX XXXX '", _right(d, _strip(d, c), 4)), None
        if kind == "SSN":
            return _cat(d, "'XXX-XX-'", _right(d, _strip(d, c), 4)), None
        if kind in ("MONEY", "CREDIT_SCORE"):      # SQLite reads ROUND(x, -3) as ROUND(x, 0)
            return (f"ROUND({c} / 1000.0) * 1000" if d == "sqlite" else f"ROUND({c}, -3)"), "rounded to the nearest thousand"
        if kind == "EMAIL":
            at = "instr" if d == "sqlite" else "STRPOS" if d == "postgres" else "LOCATE"
            pos = f"{at}({c}, '@')" if d != "mysql" else f"LOCATE('@', {c})"
            return _cat(d, f"substr({c}, 1, 1)", "'•••'", f"substr({c}, {pos})"), None
        if kind == "DOB":
            return _cat(d, f"substr({_txt(d, c)}, 1, 4)", "'-XX-XX'"), None
        if kind == "PERSON_NAME":
            return _cat(d, f"substr({c}, 1, 1)", "'•••'"), None
        if kind in ("PAN", "PHONE", "PHONE_US", "ACCOUNT_NUMBER"):
            return _cat(d, "'XXXX'", _right(d, _txt(d, c), 4)), None
        # the last four letters of a short name, a street or a category give the whole away
        return f"'[{(kind or 'PII').replace('_NUMBER', '')}]'", None
    if strategy == GENERALIZE:
        if kind == "MONEY":
            return (f"CASE WHEN {c} IS NULL THEN NULL WHEN ABS({c}) < 10000 THEN '< ₹10K' "
                    f"WHEN ABS({c}) < 100000 THEN '₹10K–1L' WHEN ABS({c}) < 1000000 THEN '₹1L–10L' "
                    f"ELSE '₹10L+' END"), None
        if kind == "DOB":
            yr = f"CAST(substr({_txt(d, c)}, 1, 4) AS INTEGER)" if d != "mysql" else f"YEAR({c})"
            div = f"({yr} / 10) * 10" if d != "mysql" else f"FLOOR({yr} / 10) * 10"
            return _cat(d, _txt(d, div), "'s'"), None
        if kind == "PINCODE":
            return _cat(d, f"substr({_txt(d, c)}, 1, 3)", "'XXX'"), None
        if kind == "GENDER":
            return f"UPPER(substr({c}, 1, 1))", None
        if kind == "CREDIT_SCORE":
            return (f"CASE WHEN {c} < 650 THEN '< 650' WHEN {c} < 750 THEN '650–749' ELSE '750+' END"), None
        return f"'[{kind or 'GENERALIZED'}]'", None
    return f"'[{kind or 'PII'}]'", None


def generate(dialect: str, role: str, schema: dict, catalog: dict, policy: dict) -> str:
    lines = [f"-- Kavach masking views for role {role} ({dialect})",
             "-- Illustrative export of the live catalog and policy, NOT equivalent to the engine: views can't trace",
             "-- ad-hoc SQL, scrub free text, suppress small groups or use keyed tokens. Use them as a second layer.", ""]
    view_schema = f"masked_{role.lower()}"
    if dialect == "postgres":
        lines.append(f"CREATE SCHEMA IF NOT EXISTS {view_schema};")
    for table, cols in schema.items():
        items, notes = [], []
        for col, _ in cols:
            entry = catalog.get((table.lower(), col.lower()))
            tag = effective_tag(entry, role)     # the engine's rule: under review or never scanned is protected
            strat = policy.get(tag, {}).get(role, CLEAR if role == "Admin" else REDACT) if tag else CLEAR
            sql, note = expr(dialect, col, strat, entry["detector"] if entry else None)
            items.append(f"  {sql} AS {quote(dialect, col)}")
            if note:
                notes.append(f"--   {col}: {note}")
        vname = (f"{view_schema}.{quote(dialect, table)}" if dialect == "postgres"
                 else quote(dialect, f"{view_schema}_{table}"))
        lines += [f"\n-- {table}"] + notes + [f"CREATE {'OR REPLACE ' if dialect != 'sqlite' else ''}VIEW {vname} AS SELECT",
                                              ",\n".join(items), f"FROM {quote(dialect, table)};"]
    return "\n".join(lines) + "\n"
