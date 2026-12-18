"""One-click compliance report: a self-contained HTML page that prints cleanly to PDF."""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from html import escape
from typing import Any

from . import purposes, settings
from .connectors import Backend
from .detectors import TAGS
from .risk import IST
from .store import ROLES, Store

# What each rule asks for, and the part of Kavach that helps with it. Deliberately not a claim of certification.
RULES = [
    ("DPDP Act 2023", "s.6: use personal data only for the stated purpose, and only what is needed",
     "Every query carries a purpose; data the purpose doesn't need is redacted."),
    ("DPDP Act 2023", "s.8(5): reasonable security safeguards against a breach",
     "Masking on every read, read-only connections, an exit check for known identifiers."),
    ("DPDP Rules 2025", "Rule 6: masking or virtual tokens, access control, logs that can be reviewed",
     "Partial masks and keyed tokens by role, and an audit trail of every question asked."),
    ("RBI IT Governance Directions 2023", "Access on a need-to-know basis, audit trails for critical systems",
     "Role and purpose decide what is shown; break-glass needs a reason and a second person."),
    ("PCI DSS v4.0.1", "Req. 3.4.1: show at most the BIN and last four digits of a card",
     "Support sees the first and last four digits, Analysts a token, and cards typed into other fields are found too."),
    ("PCI DSS v4.0.1", "Req. 7 and 10: restrict access by need to know; log access to card data",
     "The policy matrix below and the audit trail."),
    ("GDPR", "Art. 5(1)(b)-(c), 25, 32: purpose limitation, data minimisation, pseudonymisation",
     "Purpose binding, bands and partial masks, keyed tokens that can't be reversed without the secret."),
    ("HIPAA", "45 CFR 164.502(b), 164.312(b): minimum necessary, audit controls",
     "Same mechanisms; no health data is stored here, but the problem statement names the rule."),
]

_STYLE = """
body{font:15px/1.55 "Nunito Variable",Nunito,"Segoe UI",sans-serif;color:#1d2342;background:#fff;max-width:1040px;margin:0 auto;padding:40px 24px}
h1{font-size:30px;margin:0} h2{font-size:19px;margin:36px 0 8px} p{margin:4px 0 12px;max-width:72ch}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;vertical-align:top;padding:6px 10px 6px 0;border-bottom:1px solid #cfd4e2;overflow-wrap:anywhere}
th{border-bottom:2px solid #1d2342} .facts{list-style:none;padding:0;display:grid;gap:4px} .facts b{font-size:18px}
button{font:inherit;font-weight:700;padding:8px 16px;border:2px solid #1d2342;border-radius:8px;background:#fff;color:inherit;cursor:pointer}
@media print{button{display:none} body{padding:0} tr,h2{break-inside:avoid} h2{break-after:avoid}}
"""


def load_test() -> dict[str, Any] | None:
    path = settings.DATA_DIR / "performance.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _when(ts: float | None) -> str:
    return dt.datetime.fromtimestamp(ts, IST).strftime("%d %b %Y, %H:%M") if ts else ""


def _table(head: list[str], rows: list[list[Any]]) -> str:
    return ("<table><thead><tr>" + "".join(f"<th scope=col>{escape(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
            + "</tbody></table>")


def html(user: dict, backend: Backend, store: Store, seals: dict[str, Any]) -> str:
    catalog, policy, log = store.catalog(backend.key), store.policy(), store.audit(100_000)
    now = dt.datetime.now(IST)
    tagged = [c for c in catalog if c["tag"]]
    by_table: dict[str, Counter] = {}
    for c in catalog:
        row = by_table.setdefault(c["table"], Counter())
        row["all"] += 1
        if c["tag"]:
            row["tagged"] += 1
            for role in ("Support", "Analyst"):
                row[role] += policy[c["tag"]][role] != "CLEAR"
    outcomes = Counter(e["outcome"] for e in log)
    stopped = [e for e in log if e["outcome"] in ("BLOCKED", "REJECTED")][:25]
    glass = store.glass()
    facts = [
        (f"{len(tagged)} of {len(catalog)}", "columns hold personal or confidential data"),
        (f"{seals['rows']:,}", f"rows in {len(seals['tables'])} tables, "
                               f"{'unchanged' if seals['intact'] else 'CHANGED'} since the baseline"),
        (outcomes["OK"], "queries answered with masking"),
        (outcomes["BLOCKED"] + outcomes["REJECTED"], "queries blocked or refused"),
        (outcomes["UNMASKED"], "times a single field was shown under break-glass")]
    sections = [
        ("At a glance", "<ul class=facts>" + "".join(f"<li><b>{escape(str(v))}</b> {escape(t)}</li>" for v, t in facts) + "</ul>"),
        ("Who sees what", "<p>The active policy. It applies when a query runs; stored data is never altered.</p>"
         + _table(["Kind of data", *ROLES],
                  [[t.replace("_", " ").capitalize(), *(policy[t][r].lower() for r in ROLES)] for t in TAGS])),
        ("Purposes", "<p>A purpose can only narrow the policy above. Kinds of data it doesn't need are redacted.</p>"
         + _table(["Purpose", "Open to", "Redacts"], [[
             p.label, ", ".join(p.roles),
             ", ".join(t.replace("_", " ").lower() for t in TAGS if t not in p.needs) or "nothing extra"]
             for p in purposes.PURPOSES.values()])),
        ("Masking coverage by table",
         _table(["Table", "Columns", "Tagged", "Masked for Support", "Masked for Analyst"],
                [[t, c["all"], c["tagged"], c["Support"], c["Analyst"]] for t, c in by_table.items()])),
        ("What the scanner found", _table(["Column", "Kind", "Tag", "Confidence", "Why"], [[
            f"{c['table']}.{c['column']}", c["evidence"].get("label") or c["detector"], c["tag"].replace("_", " ").lower(),
            "set by a person" if c["overridden"] else f"{c['confidence']:.0%}", "; ".join(c["evidence"].get("notes", [])[:2])]
            for c in tagged])),
        ("Blocked and refused queries", "<p>Queries are shown with every value replaced by ?; refused ones that "
         "couldn't be read safely aren't shown at all.</p>" + _table(["When", "Who", "Query", "Why"], [[
            _when(e["ts"]), e["username"], " ".join(e["sql"].split())[:160], e["flags"][0]["message"] if e["flags"] else ""]
            for e in stopped]) if stopped else "<p>None so far.</p>"),
        ("Break-glass access", "<p>Records appear as keyed fingerprints and reasons with identifiers redacted: the "
         "report is safe to pass on.</p>" + _table(["Asked", "Who", "Field", "Reason", "Decision", "Times shown"], [[
            _when(g["requested_at"]), g["username"], f"{g['table']}.{g['column']} of record {g['key_digest']}",
            g["reason"], g["status"] + (f" by {g['decided_by']}" if g["decided_by"] else ""), g["reveals"]] for g in glass])
            if glass else "<p>Nobody has asked.</p>"),
        ("Integrity seals", _table(["Table", "Rows", "Fingerprint", "Matches baseline"], [
            [t["table"], f"{t['rows']:,}", t["digest"], "yes" if t["intact"] else "NO"] for t in seals["tables"]])),
        ("How this maps to the rules", "<p>Where Kavach helps. This is a working aid, not a certificate or legal advice.</p>"
         + _table(["Rule", "What it asks", "What Kavach does"], [list(r) for r in RULES])),
    ]
    body = "".join(f"<section><h2>{escape(t)}</h2>{b}</section>" for t, b in sections)
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>Kavach compliance report, {now:%d %B %Y}</title><style>{_STYLE}</style></head><body>"
            f"<h1>Kavach compliance report</h1><p>Saffron Bank (fictional, synthetic data), {escape(backend.label)} database. "
            f"Prepared {now:%d %B %Y, %H:%M} IST for {escape(user['display_name'])}.</p>"
            f"<button onclick='print()'>Print or save as PDF</button>{body}</body></html>")
