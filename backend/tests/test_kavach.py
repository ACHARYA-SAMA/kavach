import re

import pytest
from fastapi.testclient import TestClient

from kavach import auth, connectors
from kavach.api import app
from kavach.detectors import DETECTORS, find_entities, luhn_ok, name_hint, verhoeff_ok
from kavach.lineage import QueryRejected, analyze
from kavach.masking import Masker, generalize, partial
from kavach.scanner import classify

client = TestClient(app)


def token(user: str) -> dict:
    """A session for a sample person, made directly: these tests are about masking. test_hardening.py signs in for real."""
    return {"Authorization": "Bearer " + auth.issue(user, "totp")}


ADMIN, SUPPORT, ANALYST = token("admin_anita"), token("support_ravi"), token("analyst_kavya")


def run(h: dict, sql: str, backend: str = "sqlite") -> dict:
    return client.post("/api/query", headers=h, json={"backend": backend, "sql": sql, "limit": 5}).json()


def view(r: dict) -> dict:
    assert r["ok"], r
    return next(iter(r["views"].values()))


# ---------------------------------------------------------------- detectors
def test_checksums():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")
    assert verhoeff_ok("234123412346") and not verhoeff_ok("234123412345")


@pytest.mark.parametrize("key,value", [
    ("CARD_NUMBER", "4111 1111 2079 2521"), ("PAN", "QNDPM0000A"), ("SSN", "905-13-2828"), ("SSN", "960 46 5982"),
    ("AADHAAR", "3927 2102 1541"), ("AADHAAR", "xxxx-xxxx-7281"), ("PHONE", "+91-90000-31718"),
    ("PHONE", "09000018705"), ("EMAIL", "zoya_781@inbox.example"), ("UPI_ID", "mandeep.kaur35@pragatiupi"),
])
def test_value_detectors(key, value):
    assert DETECTORS[key].match(value)


def test_name_hints_handle_legacy_headers():
    assert name_hint("pita_nm") == "PERSON_NAME"
    assert name_hint("CARD_NO") == "CARD_NUMBER"
    assert name_hint("rrn") == "REFERENCE"
    assert name_hint("residency_status") == "IMMIGRATION"
    assert name_hint("col_7") is None


def test_free_text_entities():
    text = "Called cust on +91 99999 52803. Verified DOB 14 Nov 1962. card 4012 8888 7449 6777 a/c 21832754536561"
    kinds = {e.kind for e in find_entities(text)}
    assert {"PHONE", "DOB", "CARD_NUMBER", "ACCOUNT_NUMBER"} <= kinds


def test_scanner_finds_pan_behind_meaningless_header():
    f = classify("loan_applications", "col_7", "VARCHAR(12)", ["QWNPS0000H", "EAKPM0000N", "EVMPS0000N"] * 20, 0.9)
    assert f["detector"] == "PAN" and f["tag"] == "PII_HIGH"


def test_scanner_ignores_categorical_columns():
    f = classify("customers", "city", "VARCHAR(40)", ["Mumbai", "Pune", "Delhi"] * 40, 0)
    assert f["status"] == "CLEAR"


# ---------------------------------------------------------------- masking
def test_partial_formats():
    assert partial("4111 1111 2079 2521", "CARD_NUMBER") == "4111-XXXX-XXXX-2521"
    assert partial("3927 2102 1541", "AADHAAR") == "XXXX XXXX 1541"
    assert partial("905-13-2828", "SSN") == "XXX-XX-2828"
    assert partial("+91 99999 62618", "PHONE") == "+91 XXXXX X2618"
    assert generalize("1987-05-31", "DOB") == "1980s"
    assert generalize(67514.25, "MONEY") == "₹50K–1L"


def test_tokens_are_deterministic_and_format_insensitive():
    m = Masker(b"k")
    assert m.token("+91 99999 62618", "PHONE") == m.token("9999962618", "PHONE")
    assert m.token("9999962618", "PHONE") != Masker(b"other").token("9999962618", "PHONE")


# ---------------------------------------------------------------- lineage / interception
SCHEMA = None


def schema():
    global SCHEMA
    SCHEMA = SCHEMA or connectors.get("sqlite").schema()
    return SCHEMA


@pytest.mark.parametrize("sql", [
    "DELETE FROM cards", "UPDATE cards SET card_no = '1'", "DROP TABLE cards", "SELECT 1; DROP TABLE cards",
    "CREATE TABLE x AS SELECT * FROM cards", "SELECT * FROM sqlite_master", "SELECT load_extension('x')",
    "ATTACH DATABASE 'x.db' AS x", "PRAGMA writable_schema = 1",
])
def test_rejects_anything_but_reads(sql):
    with pytest.raises(QueryRejected):
        analyze(sql, "sqlite", schema())


@pytest.mark.parametrize("sql", [
    "SELECT substr(card_no, 1, 19) FROM cards",
    "WITH t AS (SELECT card_no AS c FROM cards) SELECT c || '' FROM t",
    "SELECT x FROM (SELECT CARD_NO AS x FROM cards) s",
    "SELECT 'a' UNION SELECT card_no FROM cards",
    "SELECT (SELECT MAX(card_no) FROM cards)",
    "SELECT lower(Card_No) FROM CARDS",
])
def test_bypass_attempts_are_traced_to_card_no(sql):
    a = analyze(sql, "sqlite", schema())
    assert ("cards", "card_no") in {(s.table, s.column.lower()) for s in a.outputs[0].sources}


def test_support_sees_partial_analyst_sees_tokens():
    sql = "SELECT CARD_NO, NAME_ON_CARD FROM cards LIMIT 3"
    admin, support, analyst = view(run(ADMIN, sql)), view(run(SUPPORT, sql)), view(run(ANALYST, sql))
    raw = admin["rows"][0][0]
    assert "XXXX" in support["rows"][0][0] and support["rows"][0][0][-4:] == raw.replace(" ", "")[-4:]
    assert analyst["rows"][0][0].startswith("tok_")
    assert analyst["rows"][0][1] == "[PERSON_NAME]"


def test_free_text_is_scrubbed_for_support():
    v = view(run(SUPPORT, "SELECT notes FROM support_tickets WHERE notes LIKE 'Called cust%' LIMIT 1"))
    assert v["columns"][0]["strategy"] == "SCRUB"
    assert v["spans"], "masked spans should be reported"


def test_safe_aggregates_released_but_max_masked():
    v = view(run(ANALYST, "SELECT COUNT(*), SUM(curr_bal), MAX(curr_bal) FROM accounts"))
    strategies = [c["strategy"] for c in v["columns"]]
    assert strategies[:2] == ["CLEAR", "CLEAR"] and strategies[2] != "CLEAR"


def test_per_person_aggregates_are_held():
    v = view(run(SUPPORT, "SELECT customer_id, SUM(curr_bal) FROM accounts GROUP BY customer_id LIMIT 2"))
    assert v["columns"][1]["strategy"] != "CLEAR"


def test_analyst_cannot_enumerate_by_pii():
    r = run(ANALYST, "SELECT customer_id FROM customers WHERE mob_no LIKE '9999%'")
    assert not r["ok"] and r["error"]["code"] == "INFERENCE_GUARD"


def test_compare_is_admin_only():
    assert client.post("/api/query/compare", headers=SUPPORT, json={"sql": "SELECT 1"}).status_code == 403
    r = client.post("/api/query/compare", headers=ADMIN, json={"sql": "SELECT pan_no FROM kyc_records LIMIT 1"}).json()
    assert set(r["views"]) == {"Admin", "Support", "Analyst"}


def test_database_stays_intact():
    before = client.get("/api/integrity", headers=ADMIN).json()
    run(ADMIN, "UPDATE accounts SET curr_bal = 0")
    after = client.get("/api/integrity", headers=ADMIN).json()
    assert after["intact"] and before["rows"] == after["rows"] == 129260


def test_connection_is_read_only_even_without_the_parser():
    b = connectors.get("sqlite")
    with pytest.raises(Exception, match=r"(?i)read.?only"):      # refused by the database itself
        b.run("DELETE FROM branches", 1)


def test_every_query_is_audited():
    run(SUPPORT, "SELECT 1")
    log = client.get("/api/audit", headers=SUPPORT).json()
    assert log and all(e["username"] == "support_ravi" for e in log)


# ---------------------------------------------------------------- leak paths closed after self red-team
def strategies(h, sql):
    return [c["strategy"] for c in view(run(h, sql))["columns"]]


def test_literal_union_cannot_mint_tokens_for_guesses():
    v = view(run(ANALYST, "SELECT '9999962618' AS m UNION ALL SELECT mob_no FROM customers LIMIT 3"))
    assert v["columns"][0]["strategy"] == "REDACT"
    assert not any(str(r[0]).startswith("tok_") for r in v["rows"])


def test_computed_values_are_redacted_not_partially_shown():
    assert strategies(SUPPORT, "SELECT substr(card_no, 5, 5) FROM cards LIMIT 2") == ["REDACT"]
    assert strategies(ANALYST, "SELECT curr_bal * 1000 FROM accounts LIMIT 2") == ["REDACT"]
    assert strategies(ANALYST, "SELECT CASE WHEN substr(card_no,6,1) = '1' THEN 'a' ELSE 'b' END FROM cards LIMIT 2") == ["REDACT"]


def test_whole_row_functions_fail_closed():
    schema = {"cards": [("CARD_REF", "t"), ("CARD_NO", "t")]}
    a = analyze('SELECT row_to_json(c.*) FROM cards c', "postgres", schema)
    assert a.outputs[0].sources is None


def test_support_lookup_by_exact_value_but_no_pattern_search():
    ok = run(SUPPORT, "SELECT customer_id FROM customers WHERE mob_no = '9999962618'")
    assert ok["ok"] and any(f["code"] == "PII_LOOKUP" for f in view(ok)["flags"])
    for sql in ["SELECT CARD_REF FROM cards WHERE CARD_NO LIKE '4111 1111 2%'",
                "SELECT CARD_REF FROM cards WHERE substr(CARD_NO, 6, 1) = '1'",
                "SELECT customer_id FROM customers WHERE dob_dt BETWEEN '1980-01-01' AND '1980-01-31'"]:
        r = run(SUPPORT, sql)
        assert not r["ok"] and r["error"]["code"] == "INFERENCE_GUARD", sql


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM cards c WHERE EXISTS (SELECT 1 WHERE c.CARD_NO = '4111111199541924')",
    "SELECT c.CARD_REF FROM cards c JOIN (SELECT '4111111199541924' AS g) l ON c.CARD_NO = l.g",
    "SELECT COUNT(*) FROM accounts WHERE customer_id = 'CIF-007IS5OP' AND curr_bal > 600000",
])
def test_analyst_oracles_through_joins_and_correlation_are_blocked(sql):
    r = run(ANALYST, sql)
    assert not r["ok"] and r["error"]["code"] == "INFERENCE_GUARD"


def test_small_groups_are_suppressed_for_non_admins():
    sql = "SELECT open_dt, COUNT(*) AS n, SUM(curr_bal) AS total FROM accounts GROUP BY open_dt ORDER BY open_dt LIMIT 40"
    admin, analyst = view(run(ADMIN, sql)), view(run(ANALYST, sql))
    for a_row, x_row in zip(admin["rows"], analyst["rows"]):
        if a_row[1] < 5:
            assert x_row[1] == "<5 rows" and x_row[2] == "<5 rows"
        else:
            assert x_row[1] == a_row[1]


def test_nested_aggregates_are_masked_for_non_admins():
    v = view(run(ANALYST, "SELECT t FROM (SELECT SUM(curr_bal) AS t FROM accounts WHERE open_dt = '2010-04-03') s"))
    assert v["columns"][0]["strategy"] != "CLEAR"


# ---------------------------------------------------------------- fixes from the EGM design review
def test_prefix_counting_is_not_released():
    assert strategies(ANALYST, "SELECT COUNT(CASE WHEN card_no LIKE '4111 1111 2%' THEN 1 END) FROM cards") == ["REDACT"]
    assert strategies(ANALYST, "SELECT COUNT(DISTINCT card_no), COUNT(*) FROM cards") == ["CLEAR", "CLEAR"]


def test_sums_over_identifiers_are_not_released():
    assert strategies(ANALYST, "SELECT SUM(CAST(substr(replace(card_no, ' ', ''), 13, 4) AS INTEGER)) FROM cards") == ["REDACT"]


def test_grouping_by_pieces_of_pii_is_blocked():
    r = run(SUPPORT, "SELECT substr(card_no, 1, 6), COUNT(*) FROM cards GROUP BY substr(card_no, 1, 6)")
    assert not r["ok"] and r["error"]["code"] == "INFERENCE_GUARD"


def test_database_errors_hide_their_text_from_non_admins():
    sql = "SELECT abs(-9223372036854775807 - 1) FROM cards"
    assert "integer overflow" in run(ADMIN, sql)["error"]["message"].lower()
    msg = run(SUPPORT, sql)["error"]["message"]
    assert "overflow" not in msg.lower() and "isn't shown" in msg
    kept = client.get("/api/audit?limit=2", headers=ADMIN).json()
    assert kept[0]["outcome"] == "DB_ERROR" and "overflow" not in str(kept[0]["flags"])


def test_analyst_free_text_is_redacted_by_default():
    assert strategies(ANALYST, "SELECT notes FROM support_tickets WHERE notes IS NOT NULL LIMIT 2") == ["REDACT"]


def test_runaway_sqlite_queries_time_out():
    import time
    t0 = time.time()
    r = run(ADMIN, "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT COUNT(*) FROM r")
    assert not r["ok"] and r["error"]["code"] == "DB_ERROR" and time.time() - t0 < 5


# ---------------------------------------------------------------- fixes from the red-team run
@pytest.mark.parametrize("sql", ["SELECT to_jsonb(c) FROM cards c", "SELECT array_agg(c) FROM cards c",
                                 "SELECT row_to_json(cards) FROM cards"])
def test_whole_row_records_fail_closed(sql):
    schema = {"cards": [("CARD_REF", "t"), ("CARD_NO", "t")]}
    assert analyze(sql, "postgres", schema).outputs[0].sources is None


def test_released_totals_are_coarsened_against_differencing():
    sql = "SELECT SUM(amount_inr) FROM transactions"
    exact = float(view(run(ADMIN, sql))["rows"][0][0])
    shown = view(run(ANALYST, sql))["rows"][0][0]
    assert shown != exact and abs(shown - exact) / exact < 0.01
    assert len(str(int(shown)).rstrip("0")) <= 3


def test_names_in_signatures_and_json_are_found():
    kinds = [(e.kind, e.text) for e in find_entities("Pls block.\nRegards,\nMelwyn Fernandes")]
    assert ("PERSON_NAME", "Melwyn Fernandes") in kinds
    kinds = [(e.kind, e.text) for e in find_entities('{"father_name": "Kuldeep Gill", "maker": "E1"}')]
    assert ("PERSON_NAME", "Kuldeep Gill") in kinds


# ---------------------------------------------------------------- fixes from the second audit (Windows handoff)
PADDED = "SELECT 0 UNION ALL SELECT 0 UNION ALL SELECT 0 UNION ALL SELECT 0 UNION ALL SELECT 0"


@pytest.mark.parametrize("sql", [
    "SELECT CARD_REF FROM cards WHERE instr(CARD_NO, '4111 1111 2')",
    "SELECT CARD_REF FROM cards WHERE unicode(substr(CARD_NO, 1, 1)) - 52",
    "SELECT CARD_REF FROM cards WHERE substr(CARD_NO, 6, 1) = substr(ISSUED_ON, 1, 1)",
    "SELECT c.CARD_REF FROM cards c JOIN (SELECT '4111111199541924' AS g UNION ALL SELECT city FROM branches) l ON substr(c.CARD_NO, 1) = l.g",
    "SELECT CARD_REF FROM cards ORDER BY CARD_NO LIKE '4111 1111 2%' DESC",
    "SELECT 'db' AS src, mob_no FROM customers UNION ALL SELECT 'guess', '9000000500' ORDER BY 2",
    "SELECT CARD_REF, COUNT(*) OVER (PARTITION BY CARD_NO LIKE '4111 1111 2%') FROM cards",
    "SELECT CARD_REF, ROW_NUMBER() OVER (ORDER BY CARD_NO) FROM cards",
    "SELECT DISTINCT CARD_NO LIKE '4111 1111 2%' FROM cards",
    "SELECT mob_no FROM customers INTERSECT SELECT '9999962618'",
    "SELECT COUNT(*) FROM transactions WHERE narration LIKE '%4111 1111%'",
    "SELECT COUNT(*) FROM transactions WHERE substr(narration, 5, 1) = 'a'",
])
@pytest.mark.parametrize("who", ["support", "analyst"])
def test_hidden_values_cannot_steer_a_result(sql, who):
    r = run(SUPPORT if who == "support" else ANALYST, sql)
    assert not r["ok"] and r["error"]["code"] == "INFERENCE_GUARD", r


@pytest.mark.parametrize("sql", [
    "SELECT l.app_id, AVG(l.declared_income_inr) AS v FROM loan_applications l CROSS JOIN branches b GROUP BY l.app_id",
    "SELECT SUM(CASE WHEN app_id = (SELECT MIN(app_id) FROM loan_applications) THEN amt_requested_inr ELSE 0 END) AS v FROM loan_applications",
    "SELECT SUM(amt_requested_inr) FILTER (WHERE app_id = (SELECT MIN(app_id) FROM loan_applications)) AS v FROM loan_applications",
    f"SELECT AVG(v) AS v FROM (SELECT * FROM (SELECT amt_requested_inr AS v FROM loan_applications LIMIT 1) UNION ALL {PADDED})",
    "SELECT SUM(t.amount_inr) AS v FROM transactions t JOIN accounts a ON a.account_no = t.account_no "
    "JOIN (SELECT customer_id FROM accounts LIMIT 1) one ON one.customer_id = a.customer_id",
])
@pytest.mark.parametrize("who", ["support", "analyst"])
def test_totals_about_one_person_are_never_released(sql, who):
    v = view(run(SUPPORT if who == "support" else ANALYST, sql))
    i = [c["name"] for c in v["columns"]].index("v")
    assert v["rows"] and all(r[i] in ("<5 people", "<5 rows", "[MONEY]", None) for r in v["rows"]), v["rows"]


def test_row_count_cannot_carry_a_value():
    for h in (ADMIN, SUPPORT, ANALYST):
        assert run(h, "SELECT txn_id FROM transactions LIMIT (SELECT EXP_MM FROM cards LIMIT 1)")["error"]["code"] == "LIMIT_EXPRESSION"


@pytest.mark.parametrize("sql", ["SELECT table_to_xml('cards', true, true, '')", "SELECT lower(made_up_fn('cards')::text)"])
def test_unknown_functions_are_not_trusted(sql):
    assert analyze(sql, "postgres", schema()).outputs[0].sources is None


def test_table_functions_and_mysql_variables_are_refused():
    for sql, dialect in [("SELECT * FROM ts_stat('select card_no from cards')", "postgres"),
                         ("SELECT value FROM kyc_records, json_each(kyc_meta)", "sqlite"),
                         ("SELECT @a := CARD_NO FROM cards", "mysql"), ("SELECT @a", "mysql")]:
        with pytest.raises(QueryRejected):
            analyze(sql, dialect, schema())


def test_mysql_executable_comments_never_reach_the_database():
    assert "cards" not in analyze("SELECT 1 /*! UNION SELECT CARD_NO FROM cards */", "mysql", schema()).sql


def test_analysts_do_not_get_partial_values_from_the_catalog():
    entries = client.get("/api/catalog?backend=sqlite", headers=ANALYST).json()
    assert entries and not any(e["evidence"].get("examples") for e in entries)


@pytest.mark.parametrize("who,sql", [
    ("analyst", "SELECT * FROM customers LIMIT 5"),
    ("analyst", "SELECT city, COUNT(*) FROM customers GROUP BY city HAVING COUNT(*) > 10 ORDER BY 2 DESC"),
    ("analyst", "SELECT DISTINCT segment FROM customers ORDER BY segment"),
    ("analyst", "SELECT strftime('%Y-%m', txn_ts) AS month, SUM(amount_inr) FROM transactions GROUP BY month ORDER BY month"),
    ("analyst", "SELECT b.region, AVG(a.curr_bal) FROM accounts a JOIN branches b ON b.branch_code = a.branch_code GROUP BY b.region"),
    ("analyst", "SELECT channel, SUM(amount_inr) FROM transactions WHERE txn_ts >= '2026-01-01' AND dr_cr = 'DR' GROUP BY channel"),
    ("analyst", "SELECT customer_id, curr_bal FROM accounts WHERE curr_bal > 100000 ORDER BY curr_bal DESC"),
    ("analyst", "SELECT COUNT(*) FROM customers WHERE emailid IS NULL"),
    ("analyst", "SELECT COUNT(*) FROM support_tickets WHERE LOWER(ticket_text) LIKE '%card%'"),
    ("support", "SELECT cust_nm, mob_no FROM customers WHERE city = 'Pune' ORDER BY cust_nm"),
    ("support", "SELECT c.cust_nm, a.curr_bal FROM customers c JOIN accounts a ON a.customer_id = c.customer_id WHERE c.mob_no = '9999962618'"),
    ("support", "SELECT * FROM support_tickets WHERE ticket_text LIKE '%refund%' ORDER BY created_ts DESC"),
])
def test_everyday_queries_still_work(who, sql):
    r = run(SUPPORT if who == "support" else ANALYST, sql)
    assert r["ok"], r
    assert not any(c["reason"].startswith("lineage") for c in view(r)["columns"])


def test_totals_over_many_people_are_released():
    v = view(run(ANALYST, "SELECT acct_type, SUM(curr_bal), AVG(curr_bal) FROM accounts GROUP BY acct_type"))
    assert all(isinstance(x, (int, float)) for r in v["rows"] for x in r[1:]), v["rows"]


# ---------------------------------------------------------------- names the bank already knows, inside free text
@pytest.mark.parametrize("text,name", [
    ("UPI/CR/528016298347/LALIT YADAV/9999971074@tulsiupi/rent", "LALIT YADAV"),
    ("NEFT/SAFFN53013883498/MANI S/NEELGIRI GRAMIN BANK", "MANI S"),
    ("UPI/CR/528016298347/AGNES D'SOUZA/9999971074@tulsiupi/rent", "AGNES D'SOUZA"),
    ("pls block it asap\n- Krupa", "Krupa"),
    ("account kholna hai, mummy ka naam lalit yadav daal do", "lalit yadav"),
    # red team, live server: a sign-off name with punctuation or emoji after it, and a double space inside a name
    ("pls reverse\n- Krupa!!!", "Krupa"),
    ("koi dusra number do\nKrupa 😡", "Krupa"),
    ("name Lalit  Yadav", "Lalit  Yadav"),
])
def test_known_names_are_found_in_any_case(text, name):
    from kavach.detectors import name_words
    names = name_words(["Lalit Yadav", "Krupa Shah", "Mani S", "Agnes D'Souza"])
    assert ("PERSON_NAME", name) in [(e.kind, e.text) for e in find_entities(text, names)]
    assert not [e for e in find_entities("SALARY CREDIT A BLOCK KESAR STORES", names) if e.kind == "PERSON_NAME"]


def test_spaced_ssn_in_text_is_masked():
    assert [e.kind for e in find_entities("MY SSN IS 916 32 7809. PLEASE CONFIRM")] == ["SSN"]


def test_support_never_sees_a_stored_customer_name_in_narrations():
    import sqlite3

    from kavach import settings
    db = sqlite3.connect(f"file:{settings.SQLITE_PATH}?mode=ro", uri=True)
    stored = {n.lower() for (n,) in db.execute("SELECT cust_nm FROM customers") if " " in n}
    h = {"backend": "sqlite", "sql": "SELECT narration, counterparty FROM transactions WHERE channel IN ('UPI', 'IMPS', 'NEFT')", "limit": 500}
    rows = view(client.post("/api/query", headers=SUPPORT, json=h).json())["rows"]
    parts = {p.strip().lower() for r in rows for v in r if v for p in v.split("/")}
    assert len(rows) == 500 and not parts & stored


# ---------------------------------------------------------------- card numbers behind a "reference" header
def test_cards_in_a_reference_column_are_found_and_masked():
    for h in (SUPPORT, ANALYST):
        body = {"backend": "sqlite", "sql": "SELECT ref_no FROM transactions WHERE channel = 'POS'", "limit": 500}
        shown = [str(r[0]) for r in view(client.post("/api/query", headers=h, json=body).json())["rows"]]
        assert shown and not any(luhn_ok(re.sub(r"\D", "", v)) for v in shown)


def test_random_references_are_not_mistaken_for_cards():
    import random
    rnd = random.Random(7)
    f = classify("transactions", "txn_id", "VARCHAR(16)", [str(rnd.randrange(10**15 * 4, 10**15 * 6)) for _ in range(600)], 0)
    assert f["status"] == "CLEAR"


def test_support_can_still_look_up_a_payment_by_reference():
    sql = "SELECT txn_id FROM transactions WHERE ref_no = '528016298347'"
    assert run(SUPPORT, sql)["ok"]
    assert run(ANALYST, sql)["error"]["code"] == "INFERENCE_GUARD"


# ---------------------------------------------------------------- fixes from the third review (read-only design critic)
DIGITS = " UNION ALL ".join(f"SELECT '{i}' AS d" for i in range(10))


def outcome(h: dict, sql: str) -> str:
    """'stopped', or every distinct value the role was shown, joined."""
    r = run(h, sql)
    return "|".join(sorted({str(v) for row in view(r)["rows"] for v in row})) if r["ok"] else "stopped"


RAW_CARDS = [r[0] for r in connectors.get("sqlite").run("SELECT CARD_NO FROM cards", 10_000)[1]]


@pytest.mark.parametrize("sql", [
    # a CTE named after a bank table, referenced before it is defined
    "WITH a AS (SELECT b.city AS x FROM branches b), branches AS (SELECT CARD_NO AS city FROM cards) SELECT x FROM a",
    # a recursive CTE shifts the card one column per step
    "WITH RECURSIVE r AS (SELECT 1 AS n, 'x' AS a, 'x' AS b, CARD_NO AS c FROM cards UNION ALL "
    "SELECT r.n + 1, r.b, r.c, r.c FROM r WHERE r.n < 3) SELECT r.a FROM r WHERE r.n = 3",
])
@pytest.mark.parametrize("who", ["support", "analyst"])
def test_ctes_cannot_launder_a_whole_column(sql, who):
    shown = outcome(SUPPORT if who == "support" else ANALYST, sql)
    assert not any(c in shown for c in RAW_CARDS), shown


@pytest.mark.parametrize("sql", [
    f"SELECT c.CARD_REF, g.d FROM (cards c JOIN ({DIGITS}) g ON substr(c.CARD_NO, 6, 1) = g.d)",
    f"SELECT c.CARD_REF, g.d FROM cards c CROSS JOIN ({DIGITS}) g WHERE (1, g.d) IN "
    "(SELECT 1, substr(k.CARD_NO, 6, 1) FROM cards k WHERE k.CARD_REF = c.CARD_REF)",
    "SELECT s.CARD_REF FROM (SELECT CARD_REF, CASE WHEN substr(CARD_NO, 6, 1) = '1' THEN 1 END AS f FROM cards) s WHERE s.f IS NOT NULL",
    "SELECT t.ticket_id, g.d FROM support_tickets t JOIN (SELECT '9999962618' AS d UNION ALL SELECT '9999952803') g "
    "ON t.notes LIKE '%' || g.d || '%'",
])
@pytest.mark.parametrize("who", ["support", "analyst"])
def test_hidden_conditions_are_inspected(sql, who):
    assert outcome(SUPPORT if who == "support" else ANALYST, sql) == "stopped"


def test_counting_a_computed_column_is_not_a_yes_no_oracle():
    sql = ("SELECT s.CARD_REF, COUNT(s.f) AS n FROM (SELECT CARD_REF, CASE WHEN CARD_NO LIKE '4111 1111 2%' THEN 1 END AS f "
           "FROM cards) s CROSS JOIN branches b GROUP BY s.CARD_REF")
    for h in (SUPPORT, ANALYST):
        v = view(run(h, sql))
        assert all(not isinstance(r[1], (int, float)) for r in v["rows"])


@pytest.mark.parametrize("where", ["CREDIT_LIMIT IS NULL OR CARD_REF = 'CRD-EN9RHCIG'",
                                   "OUTSTANDING_AMT = 0 OR CARD_REF = 'CRD-EN9RHCIG'"])
def test_padding_a_total_with_empty_rows_does_not_release_it(where):
    col = where.split()[0]
    for h in (SUPPORT, ANALYST):
        v = view(run(h, f"SELECT SUM({col}) AS v, AVG({col}) AS w FROM cards WHERE {where}"))
        assert v["rows"] == [["<5 people", "<5 people"]]


def test_one_dominant_amount_suppresses_the_total():
    sql = "SELECT SUM(amount_inr) AS v FROM transactions WHERE amount_inr < 12 OR txn_id = '1121291400836104'"
    for h in (SUPPORT, ANALYST):
        assert view(run(h, sql))["rows"] == [["1 person dominates"]]


def test_small_counts_inside_subqueries_are_masked():
    v = view(run(ANALYST, "SELECT s.n FROM (SELECT COUNT(*) AS n FROM accounts GROUP BY open_dt) s"))
    assert all(r[0] == "<5 rows" or r[0] >= 5 for r in v["rows"]) and ["<5 rows"] in v["rows"]


def test_postgres_case_sensitive_aliases_are_not_confused():
    a = analyze('SELECT s.x FROM (SELECT "CARD_STATUS" AS "X", "CARD_NO" AS x FROM cards) s', "postgres", schema())
    assert {s.column for s in a.outputs[0].sources} == {"CARD_NO"}


def test_postgres_distinct_on_is_inspected():
    a = analyze('SELECT DISTINCT ON ("CARD_NO" LIKE \'4111%\') "CARD_REF" FROM cards', "postgres", schema())
    assert ("CARD_NO", "group", False) in [(u.column, u.clause, u.bare) for u in a.uses]


def test_hex_patterns_do_not_pass_as_word_searches():
    a = analyze("SELECT txn_id FROM transactions WHERE narration LIKE 0x2534313131", "mysql", schema())
    assert not any(u.patterns or u.typed for u in a.uses if u.column == "narration")


@pytest.mark.parametrize("who,sql", [
    ("support", "SELECT cust_nm, city FROM customers ORDER BY LOWER(city)"),
    ("analyst", "SELECT city, COUNT(*) AS n FROM customers GROUP BY city ORDER BY n * 1.0 DESC"),
    ("analyst", "SELECT COUNT(*) FROM customers c WHERE EXISTS (SELECT * FROM accounts a WHERE a.customer_id = c.customer_id)"),
    ("analyst", "SELECT city, COUNT(*) FROM customers GROUP BY city HAVING COUNT(DISTINCT customer_id) > 10"),
    ("analyst", "SELECT COUNT(*) FROM accounts WHERE customer_id IN (SELECT customer_id FROM loan_applications)"),
    ("analyst", "SELECT t.channel, SUM(t.amount_inr) AS total FROM transactions t GROUP BY t.channel HAVING SUM(t.amount_inr) > 1000 ORDER BY total DESC"),
])
def test_more_everyday_queries_still_work(who, sql):
    r = run(SUPPORT if who == "support" else ANALYST, sql)
    assert r["ok"], r


# ---------------------------------------------------------------- exit check, purposes, re-identification
def test_exit_check_holds_a_result_when_lineage_is_fooled(monkeypatch):
    """Pretend the tracer missed CARD_NO completely: the second lock must still stop it."""
    from kavach import engine as eng
    real = eng.analyze

    def blind(*a, **k):
        r = real(*a, **k)
        for o in r.outputs:
            o.sources = []
        return r
    monkeypatch.setattr(eng, "analyze", blind)
    for h in (SUPPORT, ANALYST):
        for sql in ("SELECT CARD_NO FROM cards", "SELECT mob_no FROM customers", "SELECT pan_no FROM kyc_records WHERE pan_no IS NOT NULL"):
            r = run(h, sql)
            assert not r["ok"] and r["error"]["code"] == "EXIT_CHECK", sql
    assert run(ADMIN, "SELECT CARD_NO FROM cards")["ok"]


def ask(h: dict, sql: str, purpose: str | None, limit: int = 5) -> dict:
    return client.post("/api/query", headers=h, json={"backend": "sqlite", "sql": sql, "limit": limit, "purpose": purpose}).json()


def test_a_purpose_narrows_what_a_role_sees():
    sql = "SELECT c.cust_nm, a.curr_bal, k.pan_no FROM customers c JOIN accounts a ON a.customer_id = c.customer_id JOIN kyc_records k ON k.customer_id = c.customer_id"
    shown = {p: [c["strategy"] for c in view(ask(SUPPORT, sql, p))["columns"]] for p in ("support_call", "kyc_verification", "fraud_investigation")}
    assert shown["support_call"] == ["PARTIAL", "PARTIAL", "PARTIAL"]
    assert shown["kyc_verification"] == ["PARTIAL", "REDACT", "PARTIAL"]
    assert shown["fraud_investigation"] == ["REDACT", "PARTIAL", "PARTIAL"]
    assert [c["strategy"] for c in view(ask(ADMIN, sql, "kyc_verification"))["columns"]] == ["CLEAR"] * 3


def test_a_purpose_never_widens_and_must_fit_the_role():
    from kavach.masking import STRICTNESS
    sql = "SELECT * FROM customers"
    for h, role in ((SUPPORT, "Support"), (ANALYST, "Analyst")):
        base = [STRICTNESS[c["strategy"]] for c in view(ask(h, sql, None))["columns"]]
        for p in client.get("/api/meta").json()["purposes"]:
            r = ask(h, sql, p["key"])
            if role not in p["roles"]:
                assert r["error"]["code"] == "PURPOSE"
            else:
                assert all(n >= b for n, b in zip([STRICTNESS[c["strategy"]] for c in view(r)["columns"]], base))


def test_reidentification_meter_counts_the_whole_table_not_the_page():
    wide = view(ask(SUPPORT, "SELECT pincode, gender, dob_dt, city FROM customers ORDER BY customer_id", None))["risk"]
    narrow = view(ask(ANALYST, "SELECT gender FROM customers ORDER BY customer_id", None))["risk"]
    assert wide["population"] == narrow["population"] == 5000
    assert wide["k"] < 5 <= narrow["k"]
    assert view(ask(ANALYST, "SELECT acct_type, COUNT(*) FROM accounts GROUP BY acct_type", None))["risk"] is None


def test_star_columns_keep_their_order_and_names():
    v = view(run(ADMIN, "SELECT * FROM cards"))
    assert [c["name"] for c in v["columns"]] == [c for c, _ in schema()["cards"]]


# ---------------------------------------------------------------- addresses, unknown names, scrub confidence
@pytest.mark.parametrize("text,address", [
    ("pls update my address to Flat 601, Indira Residency, Mogra Heights Ahmedabad 380029 shifted last month a/c 19564041092700",
     "Flat 601, Indira Residency, Mogra Heights Ahmedabad 380029"),
    ("change it to H.No 12-8/8, Main Road 4, Shanti Township New Delhi 110016. shifted", "H.No 12-8/8, Main Road 4, Shanti Township New Delhi 110016"),
    ("US address: 2522 Maple Ave Apt 4A, Fremont, CA 94537. Contact", "2522 Maple Ave Apt 4A, Fremont, CA 94537"),
])
def test_postal_addresses_in_text_are_masked_whole(text, address):
    assert ("ADDRESS", address) in [(e.kind, e.text) for e in find_entities(text)]


@pytest.mark.parametrize("text", ["UPI/CR/528016298347/rent", "Refund of Rs 5000 credited, ref 602718", "Card ending 6215, txn of 2500 on 12 Oct 2025"])
def test_ordinary_numbers_are_not_addresses(text):
    assert "ADDRESS" not in [e.kind for e in find_entities(text)]


def test_stored_addresses_do_not_survive_in_tickets():
    lines = [a.lower() for (a,) in connectors.get("sqlite").run("SELECT addr_line1 FROM customers", 10_000)[1] if len(a) > 10]
    body = {"backend": "sqlite", "limit": 500, "sql": "SELECT ticket_text FROM support_tickets WHERE ticket_text LIKE '%address%'"}
    shown = " ".join(str(r[0]).lower() for r in view(client.post("/api/query", headers=SUPPORT, json=body).json())["rows"])
    assert not [a for a in lines if a in shown]


def test_names_the_bank_never_stored_are_still_found():
    from kavach.detectors import COMMON_NAMES
    assert ("PERSON_NAME", "zoya qureshi") in [(e.kind, e.text) for e in find_entities("pls speak to zoya qureshi today", COMMON_NAMES)]


def test_doubtful_scrubbing_says_so():
    from kavach.detectors import doubt
    assert doubt("pls block my card 4012-XXXX-XXXX-8679") is None
    score, why = doubt("ref 99887766 and my name is blorp")
    assert score == 0.6 and "long number" in why and "name cue" in why


def test_catalog_waits_for_a_running_scan_instead_of_returning_half():
    # CI caught /api/catalog answering while the startup scan was still saving column by column
    import threading
    import time

    from kavach import api
    client.get("/api/catalog?backend=sqlite", headers=ADMIN)      # catalog exists, as after the first saved column
    lock = api._scan_locks.setdefault("sqlite", threading.Lock())
    lock.acquire()
    threading.Timer(0.5, lock.release).start()
    t0 = time.monotonic()
    cat = client.get("/api/catalog?backend=sqlite", headers=ADMIN).json()
    assert time.monotonic() - t0 >= 0.4
    assert any(c["column"] == "col_7" and c["tag"] == "PII_HIGH" for c in cat)
