"""Load test: many people asking the demo questions at once, on every database that is running.

    backend/.venv/Scripts/python.exe scripts/load_test.py --users 20 --seconds 120

Writes data/performance.json, which the Proof page shows. Every answer is checked: an error or an unmasked card counts
as a failure."""
from __future__ import annotations

import argparse
import sys
import datetime as dt
import json
import random
import re
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = [   # (sqlite and mysql, postgres)
    ("SELECT c.customer_id, c.cust_nm, c.mob_no, c.emailid, c.dob_dt, c.pincode, k.pan_no, k.aadhaar_no FROM customers c "
     "JOIN kyc_records k ON k.customer_id = c.customer_id ORDER BY c.customer_id LIMIT 200", None),
    ("SELECT CARD_NO, NAME_ON_CARD, EXP_MM, EXP_YYYY, CREDIT_LIMIT FROM cards ORDER BY CARD_REF LIMIT 200",
     'SELECT "CARD_NO", "NAME_ON_CARD", "EXP_MM", "EXP_YYYY", "CREDIT_LIMIT" FROM cards ORDER BY "CARD_REF" LIMIT 200'),
    ("SELECT ticket_id, category, ticket_text, notes FROM support_tickets ORDER BY ticket_id LIMIT 200", None),
    ("SELECT txn_id, channel, amount_inr, ref_no, narration FROM transactions ORDER BY txn_id LIMIT 200", None),
    ("SELECT acct_type, COUNT(*) AS n, SUM(curr_bal) AS total, AVG(curr_bal) AS mean FROM accounts GROUP BY acct_type ORDER BY acct_type", None),
    ("SELECT loan_type, decision, COUNT(*) AS n, AVG(credit_score) AS score FROM loan_applications GROUP BY loan_type, decision "
     "ORDER BY loan_type, decision", None),
    ("SELECT customer_id FROM customers WHERE mob_no LIKE '99999%'", None),
]
CARD = re.compile(r"(?<!\d)(?:4111|5555|4012|5105)[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--pause", type=float, default=0.5, help="average seconds each person thinks between questions")
    args = ap.parse_args()

    client = httpx.Client(base_url=args.url, timeout=30, limits=httpx.Limits(max_connections=args.users + 5))
    # sessions made with the server's own secret (this script runs where the server runs); Support gets the open cases
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    from kavach import auth as sessions
    tokens = [sessions.issue(u, "totp") for u in ("support", "analyst")]
    client.post("/api/assignments/open-cases", headers={"Authorization": f"Bearer {sessions.issue('arman', 'totp')}"},
                json={"username": "support"})
    auth = {"Authorization": f"Bearer {tokens[0]}"}
    live = [b["key"] for b in client.get("/api/backends", headers=auth).json() if b["online"]]
    for b in live:      # the first question per database loads its known names; don't time that
        client.post("/api/query", headers=auth, json={"backend": b, "sql": "SELECT notes FROM support_tickets LIMIT 1"})
    took: dict[str, list[float]] = {b: [] for b in live}
    errors: list[str] = []
    lock = threading.Lock()
    end = time.time() + args.seconds

    def person(n: int) -> None:
        rnd = random.Random(n)
        headers = {"Authorization": f"Bearer {tokens[n % 2]}"}
        while time.time() < end:
            time.sleep(rnd.uniform(0, 2 * args.pause))
            backend = rnd.choice(live)
            plain, pg = rnd.choice(QUESTIONS)
            t0 = time.perf_counter()
            try:
                r = client.post("/api/query", headers=headers, json={"backend": backend, "limit": 200, "sql": pg if pg and backend == "postgres" else plain})
                ms = (time.perf_counter() - t0) * 1000
                body = r.json()
                bad = (f"HTTP {r.status_code}" if r.status_code != 200 else "unmasked card" if CARD.search(r.text) else
                       body["error"]["code"] if not body["ok"] and body["error"]["code"] != "INFERENCE_GUARD" else None)
            except Exception as e:  # noqa: BLE001 - every failure counts
                ms, bad = 0, type(e).__name__
            with lock:
                took[backend].append(ms)
                if bad:
                    errors.append(f"{backend}: {bad}")

    people = [threading.Thread(target=person, args=(n,)) for n in range(args.users)]
    for p in people:
        p.start()
    for p in people:
        p.join()

    def at(xs: list[float], q: float) -> float:
        return round(sorted(xs)[min(len(xs) - 1, int(len(xs) * q))], 1)

    total = sum(map(len, took.values()))
    result = {"when": dt.date.today().strftime("%d %B %Y"), "users": args.users, "seconds": args.seconds, "requests": total,
              "errors": len(errors), "rps": round(total / args.seconds, 1),
              "backends": {b: {"queries": len(v), "p50": at(v, 0.5), "p95": at(v, 0.95)} for b, v in took.items() if v}}
    (ROOT / "data" / "performance.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if errors:
        print("Errors:", {e: errors.count(e) for e in set(errors)})


if __name__ == "__main__":
    main()
