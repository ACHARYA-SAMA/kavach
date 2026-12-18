"""kavach: the same engine, from a terminal.

  kavach scan                                 tag every column
  kavach query --as support "SELECT ..."      ask as a role, see it masked
  kavach compare "SELECT ..."                 one record, three clearances
  kavach parity --as analyst "SELECT ..."     same answer from every database?
  kavach verify                               prove no stored row changed
  kavach enroll arman                         one-time setup code for an Admin's authenticator app
  kavach audit-clean [--apply]                rewrite audit entries written before values were scrubbed
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from typing import Any

INK = {"Admin": "38;5;33", "Support": "38;5;172", "Analyst": "38;5;163", "Teller": "38;5;30", "Manager": "38;5;61", "bad": "38;5;160", "good": "38;5;35",
       "dim": "2", "b": "1"}
DEMO_SQL = ("SELECT c.customer_id, c.cust_nm, c.mob_no, c.dob_dt, k.pan_no, k.aadhaar_no FROM customers c "
            "JOIN kyc_records k ON k.customer_id = c.customer_id ORDER BY c.customer_id LIMIT 5")
ANSI = re.compile(r"\x1b\[[\d;]*m")


def ink(text: Any, *styles: str) -> str:
    if os.environ.get("NO_COLOR") or not (sys.stdout.isatty() or os.environ.get("FORCE_COLOR")):
        return str(text)
    return f"\x1b[{';'.join(INK[s] for s in styles)}m{text}\x1b[0m"


def width(s: str) -> int:
    return len(ANSI.sub("", s))


def table(head: list[str], rows: list[list[Any]]) -> None:
    """Aligned columns that fit the terminal; what doesn't fit is counted, not silently dropped."""
    room = shutil.get_terminal_size((140, 40)).columns
    cells = [[c if width(c) <= 46 else ANSI.sub("", c)[:45] + "…" for c in (str(x).replace("\n", " ") for x in r)]
             for r in [head, *rows]]
    sizes = [max(width(r[i]) for r in cells) for i in range(len(head))]
    shown = len(sizes)
    while shown > 1 and sum(sizes[:shown]) + 3 * shown > room:
        shown -= 1
    for n, r in enumerate(cells):
        print("  " + "   ".join(c + " " * (w - width(c)) for c, w in list(zip(r, sizes))[:shown]).rstrip())
        if n == 0:
            print("  " + ink("   ".join("─" * w for w in sizes[:shown]), "dim"))
    if shown < len(sizes):
        print(ink(f"  … {len(sizes) - shown} more columns: widen the terminal to see them", "dim"))


def masked(value: Any, strategy: str, role: str) -> str:
    text = "∅" if value is None else str(value)
    if strategy == "CLEAR":
        return text
    return ink(re.sub(r"X{2,}|•{2,}", lambda m: "▓" * len(m.group()), text), role)


def show(result: dict, role: str, who: str) -> int:
    if not result["ok"]:
        print(f"\n  {ink('Stopped', 'bad', 'b')} {result['error']['message']}")
        print(ink(f"  Audit entry #{result['audit_id']}", "dim"))
        return 2
    view = result["views"][role]
    print(f"\n  {ink(who, role, 'b')} {ink(f'({role})', role)} sees {result['row_count']} rows, "
          f"{view['masked_cells']} values masked, {result['elapsed_ms']} ms\n")
    table([c["name"] for c in view["columns"]],
          [[masked(v, c["strategy"], role) for v, c in zip(r, view["columns"])] for r in view["rows"]])
    if view["risk"]:
        r = view["risk"]
        k = ink(f"k = {r['k']}", "bad" if r["k"] < r["min_k"] else "good")
        print(f"\n  Re-identification: {k} on {', '.join(r['columns'])}; {r['below']} of {r['rows']} rows match fewer than "
              f"{r['min_k']} of {r['population']:,} people")
    for f in view["flags"]:
        print(ink("  ! ", "bad" if f["level"] == "block" else "dim") + f["message"])
    return 0


def _scan(db: str, backend: Any, api: Any, scanner: Any) -> int:
    rows = []
    for ev in scanner.scan(backend):
        if ev["type"] == "column":
            f = ev["finding"]
            api.store.save_finding(db, f)
            if f["tag"]:
                rows.append([f"{f['table']}.{f['column']}", f["tag"], f"{f['confidence']:.0%}", (f["evidence"]["notes"] or [""])[0]])
        elif ev["type"] == "done":
            table(["column", "tag", "sure", "why"], rows)
            print(f"\n  {ink(len(rows), 'b')} of {ev['columns']} columns hold personal or confidential data ({ev['elapsed_ms']} ms)")
    return 0


def _verify(db: str, backend: Any, state_dir: Any) -> int:
    path = state_dir / f"seals-{db}.json"
    now = {t: backend.fingerprint(t) for t in backend.schema()}
    first = not path.exists()
    if first:
        path.write_text(json.dumps(now), encoding="utf-8")
    base = json.loads(path.read_text(encoding="utf-8"))
    same = base.keys() == now.keys() and all(base.get(t) == p for t, p in now.items())
    table(["table", "rows", "fingerprint", "seal"],
          [[t, f"{p['rows']:,}", p["digest"], ink("unbroken", "good") if base.get(t) == p else ink("BROKEN", "bad")]
           for t, p in now.items()])
    print("\n  " + ("First seal taken. Run this again after your attacks." if first else
                    ink("Every seal is unbroken.", "good") if same else ink("Stored data changed.", "bad")))
    return 0 if same else 3


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kavach", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="sqlite", choices=["sqlite", "postgres", "mysql"], help="which database (default sqlite)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan", help="tag every column")
    for name, text in (("query", "ask as a role"), ("parity", "compare every database"), ("compare", "one record, three clearances")):
        p = sub.add_parser(name, help=text)
        p.add_argument("sql", nargs="?", default=DEMO_SQL)
        p.add_argument("--limit", type=int, default=10)
        p.add_argument("--purpose")
        if name == "compare":
            p.add_argument("--record", type=int, default=1, help="which row to lay side by side")
        else:
            p.add_argument("--as", dest="role", default="support", choices=["admin", "support", "analyst", "teller", "manager"])
    sub.add_parser("verify", help="prove no stored row changed")
    e = sub.add_parser("enroll", help="one-time setup code for an Admin's authenticator app")
    e.add_argument("username")
    c = sub.add_parser("audit-clean", help="rewrite audit entries written before values were scrubbed")
    c.add_argument("--apply", action="store_true", help="rewrite them (without it, only count them)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.cmd != "parity":
        os.environ.setdefault("KAVACH_BACKENDS", args.db)      # don't wait for databases that aren't needed
    from . import api, auth, connectors, parity, scanner, settings

    if args.cmd == "enroll":
        if auth.users().get(args.username, {}).get("role") != "Admin":
            print(f"No Admin called {args.username} in {settings.USERS_CSV}. Only Admins use an authenticator; "
                  f"everyone else gets a temporary password from an Admin.", file=sys.stderr)
            return 1
        code = auth.new_setup_code()
        api.store.setup_code_add(auth.setup_digest(code), args.username, time.time() + auth.SETUP_MINUTES * 60, "cli")
        print(f"\n  Setup code for {args.username}: {ink(code, 'b')}\n  It works once, for {auth.SETUP_MINUTES} minutes. "
              f"On the sign-in page choose \"Set up an authenticator\", type it in and scan the QR code.\n")
        return 0
    backend = connectors.get(args.db)
    state = backend.status()
    if not state["online"]:
        print(f"{backend.label} is offline: {state['error']}", file=sys.stderr)
        return 1
    if args.cmd == "scan":
        return _scan(args.db, backend, api, scanner)
    if args.cmd == "verify":
        return _verify(args.db, backend, settings.STATE_DIR)
    if args.cmd == "audit-clean":
        older = api.store.older_rows()
        print(f"  {older['audit']} audit entries and {older['breakglass']} break-glass requests were written before "
              f"values were scrubbed. They are already withheld when shown or exported.")
        if not args.apply:
            print("  Nothing changed. Run again with --apply to rewrite them in place; every entry stays.")
            return 0
        api._ensure_scanned(args.db)
        done = api.store.clean_older(lambda text: api.engine.clean(text, backend) if text else text)
        print(ink(f"  Rewrote {done['audit']} entries and {done['breakglass']} requests.", "good"))
        return 0
    for key, b in connectors.backends().items():
        if key == args.db or args.cmd == "parity" and b.status()["online"]:
            api._ensure_scanned(key)
    people = {u["role"].lower(): u for u in reversed(list(auth.users().values()))}
    if args.cmd == "query":
        u = people[args.role]
        return show(api.engine.run(u, args.db, args.sql, args.limit, purpose=args.purpose), u["role"], u["display_name"])
    if args.cmd == "parity":
        r = parity.check(api.engine, people[args.role], args.db, args.sql, args.limit, args.purpose)
        table(["database", "answer", "rows", "ms"],
              [[x["label"], x.get("code") or x["state"], x["row_count"], x.get("elapsed_ms") or ""] for x in r["results"]])
        print("\n  " + (ink("Same masked answer everywhere.", "good") if r["match"] else r["note"] if r["rules_match"] else
                        ink(f"{len(r['diffs'])} differences", "bad")))
        return 0 if r["rules_match"] else 3

    r = api.engine.run(people["admin"], args.db, args.sql, args.limit, roles=["Admin", "Support", "Analyst"], purpose=args.purpose)
    if not r["ok"]:
        return show(r, "Admin", people["admin"]["display_name"])
    if not r["row_count"]:
        print("  No rows matched.")
        return 0
    views, n = r["views"], max(1, min(args.record, r["row_count"])) - 1
    base = next(v for v in views.values() if not v["blocked"])
    print(f"\n  Record {n + 1} of {r['row_count']}, fetched once, masked three ways\n")
    table(["field", *(ink(x, x, "b") for x in views)], [
        [c["name"], *(ink("blocked", "bad") if v["blocked"] else masked(v["rows"][n][i], v["columns"][i]["strategy"], x)
                      for x, v in views.items())]
        for i, c in enumerate(base["columns"])])
    return 0


if __name__ == "__main__":
    sys.exit(main())
