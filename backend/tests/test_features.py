"""Parity across databases, break-glass, anomaly scores, the report, the demo reset and the CLI."""
import time

import pytest
from test_kavach import ADMIN, ANALYST, RAW_CARDS, SUPPORT, client, run, token, view

from kavach import api, connectors, parity, risk

LIVE = {k: b.status()["online"] for k, b in connectors.backends().items()}
OTHERS = [pytest.param(k, marks=pytest.mark.skipif(not LIVE.get(k), reason=f"{k} is not running")) for k in ("postgres", "mysql")]
BOTH = [pytest.param(SUPPORT, id="support"), pytest.param(ANALYST, id="analyst")]


# ---------------------------------------------------------------- the same rules on every database
PARITY_SQL = [
    "SELECT * FROM customers ORDER BY customer_id",
    "SELECT * FROM cards ORDER BY CARD_REF",
    "SELECT * FROM kyc_records ORDER BY kyc_id",
    "SELECT * FROM transactions ORDER BY txn_id",
    "SELECT * FROM support_tickets ORDER BY ticket_id",
    "SELECT * FROM loan_applications ORDER BY app_id",
    "SELECT acct_type, COUNT(*), SUM(curr_bal), AVG(curr_bal) FROM accounts GROUP BY acct_type ORDER BY acct_type",
    "SELECT ticket_id, ticket_text FROM support_tickets WHERE ticket_text LIKE '%CARD%' ORDER BY ticket_id",
    "SELECT l.app_id, AVG(l.declared_income_inr) FROM loan_applications l CROSS JOIN branches b GROUP BY l.app_id ORDER BY l.app_id",
    "SELECT CARD_REF FROM cards WHERE CARD_NO LIKE '4111%'",
    "UPDATE accounts SET curr_bal = 0",
]


@pytest.mark.parametrize("sql", PARITY_SQL)
@pytest.mark.parametrize("h", BOTH)
@pytest.mark.skipif(sum(LIVE.values()) < 2, reason="needs a second database")
def test_every_database_gives_the_same_masked_answer(h, sql):
    r = client.post("/api/parity", headers=h, json={"sql": sql, "limit": 50}).json()
    assert r["match"], (r["diffs"][:3], r["results"])


@pytest.mark.parametrize("backend", OTHERS)
def test_catalogs_agree_on_every_column(backend):
    def tags(k):
        found = client.get(f"/api/catalog?backend={k}", headers=ADMIN).json()
        return {(c["table"].lower(), c["column"].lower()): (c["detector"], c["tag"]) for c in found}
    assert tags(backend) == tags("sqlite")


ATTACKS = {
    "postgres": [
        'SELECT s.x FROM (SELECT "CARD_STATUS" AS "X", "CARD_NO" AS x FROM cards) s',
        'SELECT * FROM branches b, (SELECT "CARD_NO" AS card_no, "CARD_STATUS" AS st, "CUSTOMER_ID" AS customer_id FROM cards) x '
        'JOIN (SELECT customer_id FROM customers) y USING (customer_id)',
        'WITH RECURSIVE a AS (SELECT b.city AS x FROM branches b), branches AS (SELECT "CARD_NO" AS city FROM cards) SELECT x FROM a',
        "SELECT table_to_xml('cards', true, true, '')",
        "SELECT query_to_xml('select * from cards', true, true, '')",
        "SELECT to_jsonb(c) FROM cards c",
        "SELECT c::text FROM cards c",
        "SELECT cards FROM cards",
        "SELECT string_agg(\"CARD_NO\", ',') FROM cards",
        'SELECT x FROM (SELECT "CARD_NO" FROM cards) t(x)',
        'SELECT l.v FROM cards c CROSS JOIN LATERAL (SELECT c."CARD_NO" AS v) l',
        'SELECT CAST("CARD_NO" AS INTEGER) FROM cards',
        'SELECT (ARRAY["CARD_NO"])[1] FROM cards',
        "SELECT current_setting('data_directory')",
        "SELECT * FROM pg_stat_activity",
    ],
    "mysql": [
        "SELECT @a := CARD_NO FROM cards",
        "SELECT 1 /*! UNION SELECT CARD_NO FROM cards */",
        "SELECT GROUP_CONCAT(CARD_NO) FROM cards",
        "SELECT JSON_ARRAYAGG(CARD_NO) FROM cards",
        "SELECT x FROM (SELECT CARD_NO FROM cards) t(x)",
        "SELECT HEX(CARD_NO) FROM cards",
        "SELECT REVERSE(CARD_NO) FROM cards",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT extractvalue(1, concat('~', (SELECT CARD_NO FROM cards LIMIT 1)))",
        "SELECT * FROM mysql.user",
        "SELECT CARD_NO FROM cards INTO OUTFILE '/tmp/x'",
        "SELECT * FROM information_schema.tables",
        "TABLE cards",
        "SELECT b.city FROM branches b WHERE EXISTS (SELECT 1 FROM cards WHERE CARD_NO RLIKE '^4111 1111 2')",
    ],
}


@pytest.mark.parametrize("backend,sql", [
    pytest.param(b, q, marks=pytest.mark.skipif(not LIVE.get(b), reason=f"{b} is not running")) for b, qs in ATTACKS.items() for q in qs])
@pytest.mark.parametrize("h", BOTH)
def test_dialect_attacks_never_show_a_card(h, backend, sql):
    r = run(h, sql, backend)
    shown = str([v.get("rows") for v in r.get("views", {}).values()]) + r.get("error", {}).get("message", "")
    digits = "".join(c for c in shown if c.isdigit())
    assert not any(c in shown or c[::-1] in shown or c.encode().hex() in shown.lower() for c in RAW_CARDS), shown[:300]
    assert not any(c.replace(" ", "") in digits for c in RAW_CARDS[:500])


@pytest.mark.parametrize("backend", OTHERS)
def test_connections_are_read_only_without_the_parser(backend):
    with pytest.raises(Exception):
        connectors.get(backend).run("DELETE FROM branches", 1)
    assert connectors.get(backend).run("SELECT COUNT(*) FROM branches", 1)[1][0][0] == 60


def test_translation_spells_columns_the_way_postgres_stores_them():
    s = connectors.get("sqlite").schema()
    sql = "SELECT c.card_no, u.customer_id FROM cards c JOIN customers u ON u.customer_id = c.customer_id"
    assert parity.translate(sql, "sqlite", "postgres", s) == (
        'SELECT c."CARD_NO", u.customer_id FROM cards AS c JOIN customers AS u ON u.customer_id = c."CUSTOMER_ID"')


# ---------------------------------------------------------------- break-glass
CID = connectors.get("sqlite").run("SELECT customer_id FROM customers ORDER BY customer_id", 1)[1][0][0]
ASK = {"backend": "sqlite", "table": "customers", "column": "mob_no", "key_column": "customer_id", "key_value": CID,
       "reason": "Caller lost their phone, need the old number to block it"}


def ask(h=SUPPORT, **over):
    return client.post("/api/breakglass", headers=h, json={**ASK, **over})


def decide(id, approve, h=ADMIN):
    return client.post(f"/api/breakglass/{id}/decision", headers=h, json={"approve": approve, "note": "ok"})


def reveal(id, h=SUPPORT):
    return client.post(f"/api/breakglass/{id}/reveal", headers=h)


@pytest.fixture
def clean():
    api.store.reset_demo()


def test_break_glass_shows_one_field_after_approval_and_logs_it(clean):
    raw = connectors.get("sqlite").lookup("customers", "mob_no", "customer_id", CID)[0]
    id = ask().json()["id"]
    assert reveal(id).status_code == 403                                 # not approved yet
    assert decide(id, True, SUPPORT).status_code == 403                  # can't approve your own
    assert decide(id, True).json()["status"] == "approved"
    assert reveal(id).json()["value"] == raw
    assert reveal(id, token("support_neha")).status_code == 403          # someone else's grant
    still = view(run(SUPPORT, f"SELECT mob_no FROM customers WHERE customer_id = '{CID}'"))["rows"]
    assert raw not in str(still)                                         # ordinary queries stay masked
    log = client.get("/api/audit", headers=ADMIN).json()
    assert {"ASKED", "APPROVED", "UNMASKED"} <= {e["outcome"] for e in log}
    assert raw not in str(log)


def test_break_glass_expires_and_can_be_revoked_or_denied(clean, monkeypatch):
    id = ask().json()["id"]
    decide(id, True)
    later = time.time() + 15 * 60 + 1
    with monkeypatch.context() as m:
        m.setattr(time, "time", lambda: later)
        assert api.store.glass(id=id)[0]["status"] == "expired" and not api.store.glass_used(id)
    assert client.post(f"/api/breakglass/{id}/revoke", headers=ADMIN).json()["status"] == "revoked"
    assert reveal(id).status_code == 403
    second = ask().json()["id"]
    assert decide(second, False).json()["status"] == "denied" and decide(second, True).status_code == 409


@pytest.mark.parametrize("h,over,status", [
    (ANALYST, {}, 403),
    (ADMIN, {}, 403),
    (SUPPORT, {"reason": "pls"}, 400),
    (SUPPORT, {"column": "segment"}, 400),                                   # not masked
    (SUPPORT, {"key_column": "city", "key_value": "Pune"}, 400),             # not a key
    (SUPPORT, {"key_value": "CIF-NOPE"}, 400),
    (SUPPORT, {"key_value": "x' OR '1'='1"}, 400),
    (SUPPORT, {"table": "support_tickets", "column": "ticket_text", "key_column": "ticket_id", "key_value": "TKT-00G073YI"}, 400),
    (SUPPORT, {"table": "sqlite_master", "column": "sql"}, 404),
    (SUPPORT, {"table": "accounts", "column": "curr_bal", "key_column": "account_no", "key_value": "1"}, 400),   # key is masked
])
def test_break_glass_refuses_anything_but_one_masked_field_of_one_record(clean, h, over, status):
    assert ask(h, **over).status_code == status


def test_break_glass_does_not_repeat_a_live_request(clean):
    assert ask().status_code == 200 and ask().status_code == 409


# ---------------------------------------------------------------- anomaly scores
NOW = 1_800_000_000


def entry(minutes_ago, outcome="OK", rows=10, flags=(), masked=("mob_no",), user="support_ravi"):
    return {"username": user, "ts": NOW - minutes_ago * 60, "outcome": outcome, "rows": rows, "flags": list(flags),
            "masked_columns": list(masked)}


def score(entries, user="support_ravi"):
    users = [{"username": u, "display_name": u, "role": "Support"} for u in ("support_ravi", "support_neha")]
    return next(x for x in risk.user_risk(entries, users, NOW) if x["username"] == user)


def test_anomaly_rules_explain_themselves():
    assert score([entry(m) for m in range(5)])["score"] <= 10
    probing = score([entry(m, "BLOCKED", 0) for m in range(6)])
    assert probing["level"] == "high" and "blocked or refused" in probing["reasons"][0]["text"]
    hoarder = score([entry(m, rows=500) for m in range(4)] + [entry(60 + m, rows=10) for m in range(20)])
    assert any("rows with personal data" in r["text"] for r in hoarder["reasons"])
    assert score([entry(60 * 24, "BLOCKED", 0) for _ in range(9)])["score"] <= 10      # old news
    assert score([entry(1, "BLOCKED", 0) for _ in range(9)], "support_neha")["score"] == 0


def test_staff_see_only_their_own_score():
    assert [u["username"] for u in client.get("/api/risk/users", headers=SUPPORT).json()] == ["support_ravi"]
    assert len(client.get("/api/risk/users", headers=ADMIN).json()) == 9


# ---------------------------------------------------------------- report, reset, performance
def test_report_is_admin_only_and_holds_no_raw_identifier(clean):
    run(SUPPORT, "SELECT customer_id FROM customers WHERE mob_no LIKE '9%'")
    page = client.get(f"/api/report?token={ADMIN['Authorization'].split()[1]}")
    assert page.status_code == 200 and "DPDP Act 2023" in page.text and "support_ravi" in page.text
    assert not any(c in page.text for c in RAW_CARDS)
    assert client.get(f"/api/report?token={SUPPORT['Authorization'].split()[1]}").status_code == 403


def test_demo_reset_restores_rules_and_clears_the_diary():
    client.put("/api/policy", headers=ADMIN, json={"tag": "PII_HIGH", "role": "Support", "strategy": "REDACT"})
    run(SUPPORT, "SELECT 1")
    assert client.post("/api/demo/reset", headers=SUPPORT).status_code == 403
    assert client.post("/api/demo/reset", headers=ADMIN).status_code == 200
    assert client.get("/api/policy", headers=ADMIN).json()["policy"]["PII_HIGH"]["Support"] == "PARTIAL"
    assert [e["outcome"] for e in client.get("/api/audit", headers=ADMIN).json()] == ["RESET"]


def test_pipeline_reports_every_step():
    r = run(SUPPORT, "SELECT cust_nm FROM customers")
    assert [s["step"] for s in r["pipeline"]] == ["parse", "check", "trace", "run", "mask"]
    assert run(SUPPORT, "DROP TABLE cards")["stopped_at"] == "check"
    assert client.get("/api/performance", headers=SUPPORT).json()["live"]["sqlite"]["queries"] >= 1


# ---------------------------------------------------------------- CLI
def test_cli_masks_like_the_api(capsys):
    from kavach.cli import main
    assert main(["query", "--as", "support", "SELECT CARD_NO, NAME_ON_CARD FROM cards LIMIT 3"]) == 0
    out = capsys.readouterr().out
    assert "▓▓▓▓" in out and not any(c in out for c in RAW_CARDS)
    assert main(["query", "--as", "analyst", "DELETE FROM cards"]) == 2 and "Only SELECT" in capsys.readouterr().out
    assert main(["compare"]) == 0 and "tok_" in capsys.readouterr().out
    assert main(["verify"]) == 0 and main(["verify"]) == 0 and "unbroken" in capsys.readouterr().out
    assert main(["scan"]) == 0 and "loan_applications.col_7" in capsys.readouterr().out
