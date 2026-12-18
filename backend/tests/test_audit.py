"""Findings of the 19 December audit, each pinned by what the role is shown or what the server does."""
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from collections import deque

import pytest
from test_kavach import ADMIN, ANALYST, SUPPORT, client, run, view

from kavach import api, auth, connectors, detectors, parity, views
from kavach.detectors import TAGS
from kavach.engine import _person_keys
from kavach.lineage import analyze

LIVE = [k for k, b in connectors.backends().items() if b.status()["online"]]


def ask(h: dict, sql: str, purpose: str, backend: str = "sqlite") -> dict:
    return client.post("/api/query", headers=h,
                       json={"backend": backend, "sql": sql, "limit": 50, "purpose": purpose}).json()


# ---------------------------------------------------------------- odd input is refused, never a crash
@pytest.mark.parametrize("backend", LIVE)
@pytest.mark.parametrize("sql", ["SELECT 'unfinished", 'SELECT "unfinished FROM customers'])
def test_an_unfinished_quote_is_refused_not_a_server_error(backend, sql):
    r = client.post("/api/query", headers=ANALYST, json={"backend": backend, "sql": sql})
    assert r.status_code == 200 and r.json()["error"]["code"] == "PARSE_ERROR"


def test_a_code_in_other_digits_is_a_wrong_code_not_a_server_error():
    assert auth.matching_step(auth.new_secret(), "１２３４５６") is None
    try:
        r = client.post("/api/login", json={"username": "admin_anita", "code": "１２３４５６"})
        assert r.status_code == 401
    finally:
        auth.forgive("admin_anita")


def test_parity_with_no_database_online_says_so(monkeypatch):
    class Offline:
        label = "Offline"

        def status(self):
            return {"online": False}

    monkeypatch.setattr(connectors, "backends", lambda: {"postgres": Offline(), "mysql": Offline()})
    out = parity.check(api.engine, {}, "postgres", "SELECT 1", 5, None)
    assert out["compared"] == 0 and not out["match"] and out["note"]


def test_a_dropped_table_breaks_the_seal(monkeypatch):
    b = connectors.get("sqlite")
    prints = {t: b.fingerprint(t) for t in b.schema()}
    monkeypatch.setitem(api._baselines, "sqlite", {"taken_at": 0, "tables": {**prints, "ghost": {"rows": 1, "digest": "x"}}})
    r = client.get("/api/integrity?backend=sqlite", headers=ADMIN).json()
    assert r["intact"] is False and r["missing"] == ["ghost"]


def test_an_empty_key_file_stops_the_server_instead_of_signing_with_nothing(tmp_path):
    (tmp_path / "secret.key").write_text("")
    env = {k: v for k, v in os.environ.items() if k != "KAVACH_SECRET"}
    r = subprocess.run([sys.executable, "-c", "import kavach.settings"], capture_output=True, text=True,
                       env={**env, "KAVACH_STATE_DIR": str(tmp_path)})
    assert r.returncode and "empty or too short" in r.stderr


def test_a_new_key_file_is_written_whole(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "KAVACH_SECRET"}
    r = subprocess.run([sys.executable, "-c", "import kavach.settings"], capture_output=True, text=True,
                       env={**env, "KAVACH_STATE_DIR": str(tmp_path)})
    assert r.returncode == 0 and len((tmp_path / "secret.key").read_text()) == 64
    assert not (tmp_path / "secret.part").exists()


def test_wrong_tries_are_all_counted_when_they_arrive_together(monkeypatch):
    monkeypatch.setattr(auth, "_misses", type(auth._misses)(deque))
    errors = []

    def guess():
        try:
            for _ in range(200):
                auth.missed("crowd", "1.2.3.4")
                auth.locked("crowd", "1.2.3.4")
        except Exception as e:  # noqa: BLE001 - any error here is the failure being tested
            errors.append(e)

    threads = [threading.Thread(target=guess) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(auth._misses["crowd"]) == 1600


# ---------------------------------------------------------------- the purpose binds free text and totals too
def test_a_purpose_that_needs_no_names_hides_names_inside_free_text():
    shown = {p: view(ask(SUPPORT, "SELECT ticket_text FROM support_tickets LIMIT 50", p))["spans"]
             for p in ("support_call", "fraud_investigation")}
    kinds = {p: {(s[2], s[3]) for spans in v.values() for s in spans} for p, v in shown.items()}
    assert ("PERSON_NAME", "PARTIAL") in kinds["support_call"] and ("PHONE", "PARTIAL") in kinds["support_call"]
    # fraud investigation doesn't need names or contact details: not even part of one inside a ticket
    assert {k for k, s in kinds["fraud_investigation"] if s != "REDACT"}.isdisjoint({"PERSON_NAME", "PHONE", "EMAIL", "UPI_ID"})
    assert ("CARD_NUMBER", "PARTIAL") in kinds["fraud_investigation"]


@pytest.mark.parametrize("backend", LIVE)
def test_a_purpose_that_needs_no_money_gets_no_money_totals(backend):
    sql = ("SELECT c.segment, AVG(a.curr_bal) AS avg_balance FROM customers c JOIN accounts a "
           "ON a.customer_id = c.customer_id GROUP BY c.segment")
    kyc = view(ask(SUPPORT, sql, "kyc_verification", backend))
    call = view(ask(SUPPORT, sql, "support_call", backend))
    assert kyc["columns"][1]["strategy"] == "REDACT" and all(r[1] == "[MONEY]" for r in kyc["rows"])
    assert call["columns"][1]["strategy"] == "CLEAR" and all(isinstance(r[1], (int, float)) for r in call["rows"])


def test_a_birth_date_written_year_first_is_found():
    text = "Customer confirmed DOB 1982-09-25 during verification"
    assert any(e.kind == "DOB" and "1982-09-25" in e.text for e in detectors.find_entities(text))
    assert "1982-09-25" not in api.engine.clean(text, connectors.get("sqlite"))


# ---------------------------------------------------------------- one person is one person
@pytest.mark.parametrize("backend", LIVE)
def test_five_accounts_of_one_customer_count_as_one_person(backend):
    b = connectors.get(backend)
    api._ensure_scanned(backend)
    _, rows, _ = b.run("SELECT a.customer_id FROM accounts a JOIN transactions t ON t.account_no = a.account_no "
                       "GROUP BY a.customer_id HAVING COUNT(DISTINCT a.account_no) >= 5 ORDER BY a.customer_id", 1)
    _, accounts, _ = b.run(f"SELECT DISTINCT a.account_no FROM accounts a JOIN transactions t ON t.account_no = a.account_no "
                           f"WHERE a.customer_id = '{rows[0][0]}' ORDER BY a.account_no", 10)
    listed = ", ".join(f"'{a[0]}'" for a in accounts)
    a = analyze(f"SELECT SUM(t.amount_inr) AS total FROM transactions t WHERE t.account_no IN ({listed})",
                b.dialect, b.schema(), _person_keys(api.store.catalog_index(backend)))
    names, shares, _ = b.run(a.check_sql, 5)
    people = shares[0][[n.lower() for n in names].index("people")]
    assert len(accounts) >= 5 and people == 1      # the five accounts used to count as five people


# ---------------------------------------------------------------- exported views follow the engine
def test_views_protect_columns_under_review_and_never_scanned():
    schema = {"t": [("c", "TEXT"), ("u", "TEXT")]}
    catalog = {("t", "c"): {"status": "REVIEW", "tag": "", "detector": "PAN", "overridden": 0,
                            "evidence": {"suggested_tag": "PII_HIGH"}}}
    analyst = views.generate("sqlite", "Analyst", schema, catalog, api.store.policy())
    admin = views.generate("sqlite", "Admin", schema, catalog, api.store.policy())
    assert '  "c" AS "c"' not in analyst and '  "u" AS "u"' not in analyst
    assert '  "c" AS "c"' in admin and '  "u" AS "u"' in admin


def test_sqlite_views_round_money_to_the_thousand():
    sql, _ = views.expr("sqlite", "bal", "PARTIAL", "MONEY")
    db = sqlite3.connect(":memory:")
    assert db.execute(f"SELECT {sql} FROM (SELECT 67514.25 AS bal)").fetchone()[0] == 68000


# ---------------------------------------------------------------- a scan cut short is finished, not trusted
def test_a_scan_cut_short_is_completed_before_anyone_queries():
    api._ensure_scanned("sqlite")
    whole = set(api.store.catalog_index("sqlite"))
    with api.store._lock:
        api.store._db.execute("DELETE FROM catalog WHERE backend='sqlite' AND tbl='support_tickets' AND overridden=0")
        api.store._db.commit()
    assert not api._scanned("sqlite")
    run(ANALYST, "SELECT COUNT(*) FROM branches")
    assert set(api.store.catalog_index("sqlite")) == whole


def test_a_pan_typed_in_lower_case_is_still_a_pan():
    assert any(e.kind == "PAN" for e in detectors.find_entities("pan abcpe1234f daal diya"))
    shown = view(ask(SUPPORT, "SELECT ticket_text FROM support_tickets WHERE ticket_text LIKE '%pan %' LIMIT 50", "support_call"))
    assert shown["rows"]


# ---------------------------------------------------------------- hidden columns matched with visible ones
@pytest.mark.parametrize("backend", LIVE)
@pytest.mark.parametrize("sql", [
    "SELECT d.customer_since FROM customers c JOIN customers d ON d.customer_since = c.dob_dt",
    "SELECT opened_on FROM branches WHERE opened_on IN (SELECT dob_dt FROM customers)",
    "SELECT b.opened_on FROM branches b WHERE EXISTS (SELECT 1 FROM customers c WHERE c.dob_dt = b.opened_on)",
    "SELECT b.opened_on FROM branches b JOIN (SELECT dob_dt AS x FROM customers) s ON s.x = b.opened_on",
    "SELECT who, COUNT(*) OVER (PARTITION BY d) FROM (SELECT branch_code AS who, opened_on AS d FROM branches "
    "UNION ALL SELECT segment, dob_dt FROM customers) s",
    "SELECT COUNT(*) FROM (SELECT opened_on AS d FROM branches UNION SELECT dob_dt FROM customers) s"])
@pytest.mark.parametrize("h", [SUPPORT, ANALYST])
def test_a_hidden_date_cannot_be_matched_with_a_visible_one(h, sql, backend):
    assert run(h, sql, backend)["error"]["code"] == "INFERENCE_GUARD"


@pytest.mark.parametrize("h", [SUPPORT, ANALYST])
def test_ordinary_links_between_tables_still_work(h):
    for sql in ("SELECT c.segment, t.channel FROM customers c JOIN accounts a ON a.customer_id = c.customer_id "
                "JOIN transactions t ON t.account_no = a.account_no",
                "SELECT k.kyc_status FROM kyc_records k JOIN loan_applications l ON l.col_7 = k.pan_no",
                "SELECT b.region FROM accounts a JOIN branches b ON b.branch_code = a.branch_code"):
        assert run(h, sql)["ok"], sql


@pytest.mark.parametrize("text", ["DpB 15-08-2005 for ref", "tried dobbb 12-06-1977 format", "DB 11 Jul 1942 for ref"])
def test_a_birth_date_is_hidden_when_dob_is_mistyped(text):
    assert re.search(r"\d\d(?:\d\d)?", text).group() not in api.engine.masker.scrub(text, dict.fromkeys(TAGS, "REDACT"))[0]


def test_recent_dates_in_notes_stay_readable():
    text = "Card blocked on 12-03-2026, refund by 01 Apr 2026"
    assert api.engine.masker.scrub(text, dict.fromkeys(TAGS, "REDACT"))[0] == text


# ---------------------------------------------------------------- sessions, limits and what the Admin changes
def last(outcome: str) -> dict:
    return next(e for e in client.get("/api/audit", headers=ADMIN).json() if e["outcome"] == outcome)


def test_signing_out_ends_the_session_on_the_server():
    me = {"Authorization": "Bearer " + auth.issue("admin_anita", "totp", time.time() + 999)}
    assert client.get("/api/me", headers=me).status_code == 200
    assert client.post("/api/logout", headers=me).status_code == 200
    assert client.get("/api/me", headers=me).status_code == 401
    assert client.get("/api/me", headers=ADMIN).status_code == 200      # other sessions carry on


def test_what_an_admin_changes_is_in_the_audit_trail():
    body = {"tag": "PII_MEDIUM", "role": "Analyst", "strategy": "CLEAR"}
    assert client.put("/api/policy", headers=ADMIN, json=body).status_code == 200
    assert last("RULE_CHANGED")["sql"] == "changed PII_MEDIUM for Analyst from REDACT to CLEAR"
    client.post("/api/policy/reset", headers=ADMIN)
    assert last("RULE_CHANGED")["sql"] == "put every rule back to the default"
    before = next(c for c in client.get("/api/catalog", headers=ADMIN).json() if c["column"] == "city")
    client.patch("/api/catalog/sqlite/customers/CITY", headers=ADMIN, json={"tag": "PII_MEDIUM"})
    assert last("TAG_CHANGED")["sql"] == "tagged customers.city PII_MEDIUM"
    r = client.patch("/api/catalog/sqlite/customers/city", headers=ADMIN, json={"tag": "", "detector": "Sukhwinder Gill"})
    assert r.status_code == 400
    api.store.start_over()
    api._ensure_scanned("sqlite")
    assert before["tag"] == next(c for c in client.get("/api/catalog", headers=ADMIN).json() if c["column"] == "city")["tag"]


def test_failed_sign_ins_are_recorded_and_made_up_names_share_one_counter(monkeypatch):
    monkeypatch.setattr(auth, "_misses", type(auth._misses)(auth.deque))
    assert client.post("/api/login", json={"username": "support_ravi", "password": "x", "approval": "1"}).status_code == 401
    assert last("SIGNIN_FAILED")["username"] == "support_ravi"
    codes = [client.post("/api/login", json={"username": f"nobody{i}", "password": "x"}).status_code for i in range(7)]
    assert codes == [401] * 5 + [429] * 2 and len(auth._misses) == 2
    assert "nobody" not in client.get("/api/audit", headers=ADMIN).text


def test_huge_requests_are_refused_before_they_are_read():
    assert client.post("/api/login", content=b"x" * 300_000, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.post("/api/login", content=iter([b"{}"])).status_code == 413


def test_a_limit_below_one_does_not_lift_the_cap():
    assert len(client.get("/api/audit?limit=-1", headers=ADMIN).json()) == 1


def test_a_break_glass_reason_does_not_keep_the_record_key():
    key = view(run(SUPPORT, "SELECT kyc_id FROM kyc_records WHERE pan_no IS NOT NULL"))["rows"][0][0]
    g = client.post("/api/breakglass", headers=SUPPORT, json={
        "table": "kyc_records", "column": "pan_no", "key_column": "kyc_id", "key_value": key,
        "reason": f"Customer at the counter, record {key.lower()}, needs it corrected"}).json()
    assert "[record]" in g["reason"] and key.lower() not in g["reason"].lower()
    done = client.post(f"/api/breakglass/{g['id']}/decision", headers=ADMIN, json={"approve": False, "note": f"not for {key}"}).json()
    assert done["note"] == "not for [record]"
