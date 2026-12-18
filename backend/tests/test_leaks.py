"""Answers that leak without being shown: an empty cell, an error, a row that appears. A right guess and a wrong guess about
a hidden value must look exactly the same."""
import os
import stat
import subprocess
import sys

import pytest
from test_kavach import ADMIN, ANALYST, SUPPORT, client, run, view

from kavach import api, auth, connectors, settings

LIVE = [k for k, b in connectors.backends().items() if b.status()["online"]]
FAILS = {"sqlite": "abs(-9223372036854775807 - 1)", "postgres": "1 / (length(pan_no) - length(pan_no))",
         "mysql": "exp(length(pan_no) * 1000)"}
GUESSES = [
    "SELECT CASE WHEN pan_no LIKE '{g}%' THEN 1 END AS x FROM kyc_records WHERE customer_id = '{who}'",
    "SELECT NULLIF(substr(pan_no, 1, 1), '{g}') AS x FROM kyc_records WHERE customer_id = '{who}'",
    "SELECT CASE WHEN pan_no LIKE '{g}%' THEN {fails} END AS x FROM kyc_records WHERE customer_id = '{who}'",
    "SELECT MAX(CASE WHEN pan_no LIKE '{g}%' THEN 1 END) AS x FROM kyc_records WHERE customer_id = '{who}'",
    "SELECT s.customer_id FROM (SELECT customer_id, CASE WHEN pan_no LIKE '{g}%' THEN {fails} END AS x FROM kyc_records "
    "WHERE customer_id = '{who}' LIMIT 5) s",
    "WITH s AS (SELECT customer_id, CASE WHEN pan_no LIKE '{g}%' THEN 1 END AS x FROM kyc_records WHERE customer_id = '{who}') "
    "SELECT * FROM s",
    "SELECT c.customer_id, (SELECT CASE WHEN k.pan_no LIKE '{g}%' THEN 1 END FROM kyc_records k WHERE "
    "k.customer_id = c.customer_id) AS x FROM customers c WHERE c.customer_id = '{who}'",
]


@pytest.mark.parametrize("backend", LIVE)
@pytest.mark.parametrize("sql", GUESSES)
def test_a_right_guess_looks_like_a_wrong_one(sql, backend):
    who, pan = view(run(ADMIN, "SELECT customer_id, MAX(pan_no) FROM kyc_records WHERE pan_no IS NOT NULL GROUP BY customer_id "
                               "HAVING COUNT(*) = 1 ORDER BY customer_id LIMIT 1", backend))["rows"][0]
    right, wrong = (view(run(SUPPORT, sql.format(g=g, who=who, fails=FAILS[backend]), backend))["rows"] for g in (pan[0], "#"))
    assert right == wrong and len(right) == 1
    assert None not in right[0]


@pytest.mark.parametrize("backend", LIVE)
def test_an_analyst_cannot_search_everyone_through_empty_cells_or_errors(backend):
    for then in ("1", FAILS[backend]):
        rows = [view(run(ANALYST, f"SELECT CASE WHEN pan_no LIKE '{g}%' THEN {then} END AS x FROM kyc_records", backend))["rows"]
                for g in ("O", "#")]
        assert rows[0] == rows[1] and all(r[0] == "[PAN]" for r in rows[0])


def test_an_analyst_cannot_split_groups_by_one_customer():
    r = run(ANALYST, "SELECT gender, COUNT(*) FROM customers GROUP BY CASE WHEN customer_id = 'CIF-007IS5OP' THEN 1 ELSE 0 END, gender")
    assert r["error"]["code"] == "INFERENCE_GUARD"


def test_sqlite_does_not_say_whose_value_is_largest():
    assert view(run(SUPPORT, "SELECT customer_id, MAX(pan_no) FROM kyc_records"))["rows"][0][0] != \
        view(run(ADMIN, "SELECT customer_id, MAX(pan_no) FROM kyc_records"))["rows"][0][0]


def test_admins_still_compute_and_useful_totals_still_come_out():
    assert view(run(ADMIN, "SELECT substr(pan_no, 1, 1) FROM kyc_records WHERE pan_no IS NOT NULL LIMIT 1"))["rows"][0][0].isalpha()
    rows = view(run(ANALYST, "SELECT c.segment, COUNT(*), AVG(a.curr_bal), MAX(c.cust_nm) FROM customers c JOIN accounts a "
                             "ON a.customer_id = c.customer_id GROUP BY c.segment"))["rows"]
    assert len(rows) > 1 and all(r[1] > 5 and r[2] > 0 and r[3] == "[PERSON_NAME]" for r in rows)


def test_a_query_name_cannot_hide_a_system_table():
    for h in (ADMIN, ANALYST):
        assert run(h, "WITH sqlite_master AS (SELECT 1 AS a) SELECT COUNT(*) FROM main.sqlite_master")["error"]["code"] == "UNKNOWN_TABLE"


def test_catalog_examples_are_for_admins():
    def examples(h):
        return [e for e in client.get("/api/catalog", headers=h).json() if e["evidence"].get("examples")]
    assert examples(ADMIN) and not examples(SUPPORT) and not examples(ANALYST)


@pytest.mark.parametrize("secret", ["change-me-to-a-long-random-string", "short"])
def test_a_secret_anyone_could_know_is_refused(secret, tmp_path):
    r = subprocess.run([sys.executable, "-c", "import kavach.settings"], capture_output=True, text=True,
                       env={**os.environ, "KAVACH_SECRET": secret, "KAVACH_STATE_DIR": str(tmp_path)})
    assert r.returncode and "KAVACH_SECRET must be" in r.stderr


def test_the_state_file_is_private():
    assert stat.S_IMODE((settings.STATE_DIR / "kavach_state.db").stat().st_mode) == 0o600


def test_pages_cannot_be_framed_and_answers_are_not_cached():
    r = client.get("/api/me", headers=ADMIN)
    assert r.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"


def test_made_up_usernames_do_not_pile_up(monkeypatch):
    monkeypatch.setattr(auth, "_misses", type(auth._misses)(auth.deque))
    for i in range(6000):
        auth.locked(f"nobody{i}", "x")
    assert not auth._misses
    monkeypatch.setattr(auth.time, "time", lambda: 1000.0)
    for i in range(5001):
        auth.missed(f"nobody{i}", "x")
    monkeypatch.setattr(auth.time, "time", lambda: 2000.0)
    auth.missed("one more", "x")
    assert len(auth._misses) == 1


def test_only_admins_see_why_a_database_is_down(monkeypatch):
    down = {"key": "sqlite", "label": "SQLite", "online": False, "error": "password failed for user saffron at 10.0.0.1"}
    monkeypatch.setattr(api.connectors.Backend, "status", lambda self: dict(down))
    assert "saffron" in client.get("/api/backends", headers=ADMIN).text
    assert "saffron" not in client.get("/api/backends", headers=SUPPORT).text
