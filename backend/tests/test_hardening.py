"""Sign-in outside demo mode, tokens kept out of addresses, an audit trail without values, and Support limited to the
customers assigned to them. Every value here is synthetic."""
import base64
import json
import time

import pytest
from test_kavach import ADMIN, SUPPORT, client, run, view

from kavach import api, auth, connectors, settings, trail
from kavach.lineage import QueryRejected
from kavach.scope import Scope

LIVE = {k: b.status()["online"] for k, b in connectors.backends().items()}
EVERY_DB = [pytest.param(k, marks=pytest.mark.skipif(not LIVE.get(k), reason=f"{k} is not running"))
            for k in ("sqlite", "postgres", "mysql")]
TYPED = "9123498765"            # a synthetic phone number someone types into a query or a reason
SQLITE = connectors.get("sqlite")


def pick(sql: str) -> list[tuple]:
    return SQLITE.run(sql, 20)[1]


def setup_code(username: str) -> str:
    code = auth.new_setup_code()        # what `kavach enroll` does
    api.store.setup_code_add(auth.setup_digest(code), username, time.time() + 600, "test")
    return code


def enrol(username: str) -> tuple[dict, str]:
    code = setup_code(username)
    s = client.post("/api/totp/setup", json={"username": username, "setup_code": code}).json()
    now = auth.code_at(s["secret"], int(time.time() // auth.STEP_S))
    r = client.post("/api/totp/confirm", json={"username": username, "setup_code": code, "code": now})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}, s["secret"]


def login(username: str, code: str):
    return client.post("/api/login", json={"username": username, "code": code})


(ANITA, _), (RAVI, _) = enrol("admin_anita"), enrol("support_ravi")


@pytest.fixture
def real(monkeypatch):
    """Demo mode off, nothing assigned, an empty audit trail."""
    monkeypatch.setattr(settings, "DEMO", False)
    api.store.reset_demo()
    for a in api.store.assignments():
        api.store.unassign(a["id"])


@pytest.fixture
def clean():
    api.store.reset_demo()


# ---------------------------------------------------------------- one-time codes
def test_codes_match_the_rfc_6238_test_vectors():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert [auth.code_at(secret, t // 30) for t in (59, 1111111109, 1234567890)] == ["287082", "081804", "005924"]
    assert auth.matching_step(secret, "287082", now=59) == 1 and auth.matching_step(secret, "287083", now=59) is None


def test_the_qr_code_holds_an_authenticator_link():
    s = client.post("/api/totp/setup", json={"username": "analyst_kavya"}).json()     # demo mode: no setup code
    assert s["link"].startswith("otpauth://totp/Kavach:analyst_kavya?secret=" + s["secret"])
    assert len(s["qr"]) == len(s["qr"][0]) >= 21 and set("".join(s["qr"])) == {"0", "1"}
    assert auth.unseal(api.store.totp("analyst_kavya")["pending"]) == s["secret"]
    assert s["secret"].encode() not in api.store.totp("analyst_kavya")["pending"]      # stored encrypted


# ---------------------------------------------------------------- demo mode and real sign-in
def test_outside_demo_mode_a_username_is_not_enough(real):
    assert client.post("/api/login", json={"username": "admin_anita"}).status_code == 401
    assert client.get("/api/me", headers=ADMIN).status_code == 401           # a demo badge stops working at once
    assert client.get("/api/users").status_code == 401
    assert client.get("/api/users", headers=ANITA).status_code == 200
    assert client.get("/api/meta").json()["demo"] is False


def test_demo_mode_still_hands_out_badges_by_name():
    assert client.post("/api/login", json={"username": "support_neha"}).status_code == 200
    assert client.get("/api/meta").json()["demo"] is True and len(client.get("/api/users").json()) == 9


def test_an_authenticator_signs_in_once_per_code_and_the_server_decides_the_role(real):
    h, secret = enrol("admin_farhan")
    assert client.get("/api/me", headers=h).json()["role"] == "Admin"
    step = int(time.time() // auth.STEP_S)
    assert login("admin_farhan", auth.code_at(secret, step)).status_code == 401           # used to confirm: spent
    r = client.post("/api/login", json={"username": "admin_farhan", "code": auth.code_at(secret, step + 1), "role": "Support"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "Admin"
    assert login("admin_farhan", auth.code_at(secret, step + 1)).status_code == 401       # no replay
    assert login("admin_meera", "123456").status_code == 401                              # never enrolled: no way in


def test_setting_up_needs_a_one_time_code_for_that_person(real):
    assert client.post("/api/totp/setup", json={"username": "support_joseph"}).status_code == 403
    assert client.post("/api/totp/setup", json={"username": "support_joseph", "setup_code": "AAAA-BBBB-CCCC"}).status_code == 403
    code = setup_code("support_joseph")
    assert client.post("/api/totp/setup", json={"username": "support_neha", "setup_code": code}).status_code == 403
    s = client.post("/api/totp/setup", json={"username": "support_joseph", "setup_code": code}).json()
    now = auth.code_at(s["secret"], int(time.time() // auth.STEP_S))
    assert client.post("/api/totp/confirm", json={"username": "support_joseph", "setup_code": code, "code": now}).status_code == 200
    assert client.post("/api/totp/setup", json={"username": "support_joseph", "setup_code": code}).status_code == 403  # used up
    auth.forgive("support_joseph")


def test_wrong_codes_lock_the_username_for_a_while(real):
    for _ in range(auth.TRIES):
        assert login("analyst_hetal", "000000").status_code == 401
    assert login("analyst_hetal", "000000").status_code == 429
    auth.forgive("analyst_hetal")


def test_an_authenticator_set_up_in_demo_mode_is_useless_outside_it(monkeypatch):
    s = client.post("/api/totp/setup", json={"username": "analyst_arnab"}).json()
    step = int(time.time() // auth.STEP_S)
    r = client.post("/api/totp/confirm", json={"username": "analyst_arnab", "code": auth.code_at(s["secret"], step)})
    demo_badge = {"Authorization": "Bearer " + r.json()["token"]}
    monkeypatch.setattr(settings, "DEMO", False)
    assert client.get("/api/me", headers=demo_badge).status_code == 401
    assert login("analyst_arnab", auth.code_at(s["secret"], step + 1)).status_code == 401
    auth.forgive("analyst_arnab")


def test_resetting_the_audit_trail_is_demo_only(real):
    assert client.post("/api/demo/reset", headers=ANITA).status_code == 403


# ---------------------------------------------------------------- no tokens in addresses
def test_report_and_scan_stream_take_the_badge_in_the_header_only():
    t = ADMIN["Authorization"].split()[1]
    page = client.get("/api/report", headers=ADMIN)
    assert page.status_code == 200 and "Kavach compliance report" in page.text
    assert client.get(f"/api/report?token={t}").status_code == 400
    assert client.get(f"/api/report?backend=sqlite&token={t}", headers=ADMIN).status_code == 400
    assert client.get("/api/report").status_code == 401
    assert client.get("/api/report", headers=SUPPORT).status_code == 403
    r = client.get("/api/scan/stream?backend=sqlite", headers=ADMIN)       # read to the end: the scan finishes
    events = [json.loads(line[len("data: "):]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert r.headers["content-type"].startswith("text/event-stream") and events[0]["type"] == "start"
    assert events[-1]["type"] == "done"
    assert client.get(f"/api/scan/stream?backend=sqlite&token={t}").status_code == 400
    assert client.get("/api/scan/stream?backend=sqlite", headers=SUPPORT).status_code == 403
    assert client.get(f"/api/audit?token={t}").status_code == 400        # refused on every endpoint


# ---------------------------------------------------------------- the audit trail and the report
def trail_and_report() -> str:
    return json.dumps(client.get("/api/audit?limit=100", headers=ADMIN).json()) + client.get("/api/report", headers=ADMIN).text


def test_the_audit_trail_keeps_the_shape_of_a_question_never_its_values(clean):
    run(SUPPORT, f"SELECT customer_id FROM customers WHERE mob_no = '{TYPED}'")             # answered, noted
    run(SUPPORT, f"SELECT customer_id FROM customers WHERE mob_no LIKE '%{TYPED}%'")       # blocked
    run(SUPPORT, f"SELEC customer_id FROM customers WHERE mob_no = '{TYPED}'")             # can't be read
    run(SUPPORT, f"SELECT customer_id FROM no_table_{TYPED}")                              # refused
    client.post("/api/query", headers=SUPPORT, json={"sql": "SELECT 1", "purpose": f"call {TYPED}"})
    log = {e["outcome"]: e for e in reversed(client.get("/api/audit", headers=ADMIN).json())}      # newest wins
    assert log["OK"]["sql"] == "SELECT customer_id FROM customers WHERE mob_no = ?"
    assert log["OK"]["flags"][0]["code"] == "PII_LOOKUP" and log["OK"]["purpose"] == "support_call"
    assert log["BLOCKED"]["sql"] == "SELECT customer_id FROM customers WHERE mob_no LIKE ?"
    assert log["REJECTED"]["sql"] == trail.WITHHELD and log["REJECTED"]["flags"][0]["code"] == "PURPOSE"
    assert log["REJECTED"]["purpose"] is None                                 # not the text that was sent
    assert TYPED not in trail_and_report()


@pytest.mark.skipif(not LIVE.get("postgres"), reason="postgres is not running")
def test_a_database_error_that_quotes_a_value_is_not_kept(clean):
    r = run(ADMIN, f"SELECT CAST('{TYPED}x' AS INTEGER)", "postgres")
    assert TYPED in r["error"]["message"]                                     # the Admin sees it, once
    assert TYPED not in trail_and_report()


def test_break_glass_keeps_no_record_key_and_no_identifier_from_the_reason(clean):
    cid = pick("SELECT customer_id FROM customers ORDER BY customer_id")[1][0]
    reason = f"Caller rang from +91 {TYPED[:5]} {TYPED[5:]} about card 4111 1111 1111 1111, needs the old number"
    g = client.post("/api/breakglass", headers=SUPPORT, json={
        "backend": "sqlite", "table": "customers", "column": "mob_no", "key_column": "customer_id", "key_value": cid,
        "reason": reason}).json()
    assert TYPED[5:] not in g["reason"] and "4111 1111" not in g["reason"] and "old number" in g["reason"]
    assert g["key_value"] == cid                                              # still needed while it's pending
    client.post(f"/api/breakglass/{g['id']}/decision", headers=ADMIN, json={"approve": False, "note": f"ring {TYPED}"})
    done = client.get("/api/breakglass", headers=ADMIN).json()["requests"][0]
    assert done["key_value"] is None and done["key_digest"].startswith("key#") and TYPED not in done["note"]
    text = trail_and_report()
    assert cid not in json.dumps(client.get("/api/audit", headers=ADMIN).json()) and done["key_digest"] in text
    assert TYPED not in text and TYPED[5:] not in text


def test_older_entries_are_withheld_and_only_rewritten_when_an_operator_says_so(clean, capsys):
    from kavach.cli import main
    db, cid = api.store._db, pick("SELECT customer_id FROM customers ORDER BY customer_id")[2][0]
    rows = [("sqlite", f"SELECT cust_nm FROM customers WHERE mob_no = '{TYPED}'", "OK", []),
            ("sqlite", f"SELEC {TYPED}", "REJECTED", [{"code": "PARSE_ERROR", "message": f"Invalid near {TYPED}"}]),
            ("postgres", "SELECT 1", "DB_ERROR", [{"code": "DB_ERROR", "message": f'invalid input: "{TYPED}x"'}])]
    for backend, sql, outcome, flags in rows:
        db.execute("INSERT INTO audit (ts, username, role, backend, sql, outcome, rows, masked_columns, flags, elapsed_ms, "
                   "mode, purpose, scrubbed) VALUES (?,?,?,?,?,?,0,'[]',?,1,'query',?,0)",
                   (time.time(), "support_ravi", "Support", backend, sql, outcome, json.dumps(flags), f"call {TYPED}"))
    db.execute("INSERT INTO breakglass (username, backend, tbl, col, key_col, key_value, reason, purpose, status, "
               "requested_at, scrubbed) VALUES ('support_ravi','sqlite','customers','mob_no','customer_id',?,?,"
               "'service','denied',?,0)", (cid, f"customer said {TYPED}", time.time()))
    db.commit()
    shown = trail_and_report() + client.get("/api/breakglass", headers=ADMIN).text
    assert TYPED not in shown and cid not in shown
    assert main(["audit-clean"]) == 0 and "3 audit entries and 1 break-glass" in capsys.readouterr().out
    assert api.store.older_rows() == {"audit": 3, "breakglass": 1}           # a dry run changes nothing
    assert main(["audit-clean", "--apply"]) == 0
    assert api.store.older_rows() == {"audit": 0, "breakglass": 0}
    stored = json.dumps([dict(r) for r in db.execute("SELECT * FROM audit")] + [dict(r) for r in db.execute("SELECT * FROM breakglass")])
    assert TYPED not in stored and cid not in stored and len(client.get("/api/audit", headers=ADMIN).json()) == 3


# ---------------------------------------------------------------- Support sees assigned customers only
SIX = [r[0] for r in pick("SELECT DISTINCT a.customer_id FROM accounts a JOIN transactions t ON t.account_no = a.account_no "
                          "ORDER BY a.customer_id LIMIT 6")]


def assign(customer: str | None = None, ticket: str | None = None) -> None:
    r = client.post("/api/assignments", headers=ANITA, json={"username": "support_ravi", "customer_id": customer, "ticket_id": ticket})
    assert r.status_code == 200, r.text


def seen(sql: str, backend: str, col: int = 0, h: dict = RAVI) -> set:
    r = client.post("/api/query", headers=h, json={"backend": backend, "sql": sql, "limit": 500}).json()
    return {row[col] for row in view(r)["rows"]}


@pytest.mark.parametrize("backend", EVERY_DB)
def test_support_sees_only_assigned_customers_through_joins_subqueries_and_ctes(real, backend):
    me = SIX[0]
    assign(me)
    payments = {r[0] for r in SQLITE.run(f"SELECT t.txn_id FROM transactions t JOIN accounts a ON a.account_no = "
                                         f"t.account_no WHERE a.customer_id = '{me}'", 500)[1]}
    assert seen("SELECT customer_id FROM customers", backend) == {me}
    assert seen("SELECT * FROM cards", backend, col=1) <= {me}                       # CUSTOMER_ID, upper case in PostgreSQL
    assert seen("SELECT a.customer_id FROM accounts a JOIN customers c ON c.customer_id = a.customer_id", backend) == {me}
    assert seen("WITH x AS (SELECT * FROM customers) SELECT customer_id FROM x", backend) == {me}
    assert seen("SELECT customer_id FROM customers WHERE customer_id IN (SELECT customer_id FROM kyc_records)", backend) == {me}
    assert seen("SELECT customer_id FROM customers UNION SELECT customer_id FROM loan_applications", backend) <= {me}
    assert seen("SELECT txn_id FROM transactions", backend) == payments
    r = client.post("/api/query", headers=RAVI, json={"backend": backend, "sql": "SELECT mob_no FROM customers"}).json()
    assert view(r)["columns"][0]["strategy"] == "PARTIAL"                         # still masked inside the scope
    assert any(f["code"] == "ASSIGNED_ONLY" for f in view(r)["flags"])


@pytest.mark.parametrize("backend", EVERY_DB)
def test_support_totals_count_assigned_customers_only(real, backend):
    for c in SIX:
        assign(c)
    count = lambda h: view(client.post("/api/query", headers=h, json={"backend": backend, "sql": "SELECT COUNT(*) FROM customers"}).json())["rows"]
    assert count(RAVI) == [[6]] and count(ANITA) == [[5000]]


@pytest.mark.parametrize("backend", EVERY_DB)
def test_an_open_case_shows_its_customer_and_a_closed_one_does_not(real, backend):
    open_case, open_customer = pick("SELECT ticket_id, customer_id FROM support_tickets WHERE status = 'OPEN' ORDER BY ticket_id")[0]
    closed_case, _ = pick("SELECT ticket_id, customer_id FROM support_tickets WHERE status = 'CLOSED' AND customer_id NOT IN "
                          "(SELECT customer_id FROM support_tickets WHERE status IN ('OPEN', 'IN PROGRESS') AND customer_id IS NOT NULL) "
                          "ORDER BY ticket_id")[0]
    assign(ticket=open_case)
    assign(ticket=closed_case)
    assert seen("SELECT customer_id FROM customers", backend) == {open_customer}


def test_nothing_assigned_means_nothing_shown(real):
    assert seen("SELECT customer_id FROM customers", "sqlite") == set()
    assert client.get("/api/assignments", headers=RAVI).json() == {"enforced": True, "roles": ["Support"], "assignments": []}


def test_demo_mode_keeps_whole_tables_for_the_three_badge_demo():
    assert len(seen("SELECT customer_id FROM customers", "sqlite", h=SUPPORT)) == 500


def test_break_glass_is_limited_to_assigned_customers_at_asking_and_at_showing(real):
    mine, theirs = SIX[0], SIX[1]
    assign(mine)
    ask = lambda cid: client.post("/api/breakglass", headers=RAVI, json={
        "backend": "sqlite", "table": "customers", "column": "mob_no", "key_column": "customer_id", "key_value": cid,
        "reason": "Customer asked us to confirm the number on file"})
    assert ask(theirs).status_code == 403
    g = ask(mine).json()
    assert client.post(f"/api/breakglass/{g['id']}/decision", headers=ANITA, json={"approve": True}).status_code == 200
    for a in api.store.assignments():
        api.store.unassign(a["id"])
    assert client.post(f"/api/breakglass/{g['id']}/reveal", headers=RAVI).status_code == 403


def test_a_table_that_cannot_be_tied_to_a_customer_is_refused_not_shown_whole():
    catalog = {("notes", "body"): {"table": "notes", "column": "body", "detector": "FREE_TEXT", "tag": "FREE_TEXT_PII", "status": "TAGGED"},
               ("branches", "city"): {"table": "branches", "column": "city", "detector": None, "tag": "", "status": "CLEAR"}}
    s = Scope("sqlite", catalog, lambda t: [], ["CIF-1"], [])
    assert s.restrict("SELECT city FROM branches") == "SELECT city FROM branches"
    with pytest.raises(QueryRejected) as e:
        s.restrict("SELECT body FROM notes")
    assert e.value.code == "OUT_OF_SCOPE"


def test_only_support_can_be_assigned_and_only_to_real_customers(real):
    post = lambda **b: client.post("/api/assignments", headers=ANITA, json=b).status_code
    assert post(username="analyst_kavya", customer_id=SIX[0]) == 400
    assert post(username="support_ravi", customer_id="CIF-NOBODY") == 404
    assert post(username="support_ravi") == 400
    assert client.post("/api/assignments", headers=RAVI, json={"username": "support_ravi", "customer_id": SIX[0]}).status_code == 403
