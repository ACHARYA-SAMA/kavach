"""Tellers and branch Managers: their own branch and nothing else, and who may approve whom. Synthetic data throughout."""
import pytest
from test_kavach import ADMIN, client, run, token, view

from kavach import auth, connectors

HERE, THERE = "943712", "587648"
LIVE = [k for k, b in connectors.backends().items() if b.status()["online"]]


@pytest.fixture(autouse=True)
def branch_staff():
    for name, role, branch in [("teller_a", "Teller", HERE), ("teller_b", "Teller", THERE), ("manager_a", "Manager", HERE),
                               ("teller_lost", "Teller", "")]:
        auth.users()[name] = {"username": name, "display_name": name, "role": role, "email": "", "branch": branch}
    yield
    for name in ("teller_a", "teller_b", "manager_a", "teller_lost"):
        del auth.users()[name]


def total(sql: str, backend: str) -> int:
    return int(view(run(ADMIN, sql, backend))["rows"][0][0])


@pytest.mark.parametrize("backend", LIVE)
@pytest.mark.parametrize("who", ["teller_a", "manager_a"])
def test_branch_staff_reach_only_their_own_branch(who, backend):
    me = token(who)
    for mine, whole in [("SELECT COUNT(*) FROM customers", f"SELECT COUNT(*) FROM customers WHERE home_branch = '{HERE}'"),
                        ("SELECT COUNT(*) FROM accounts", "SELECT COUNT(*) FROM accounts a JOIN customers c ON "
                         f"c.customer_id = a.customer_id WHERE c.home_branch = '{HERE}'")]:
        assert int(view(run(me, mine, backend))["rows"][0][0]) == total(whole, backend) > 0
    for sql in [f"SELECT customer_id FROM customers WHERE home_branch = '{THERE}'",
                f"SELECT x.customer_id FROM (SELECT * FROM customers) x WHERE x.home_branch <> '{HERE}'",
                f"SELECT customer_id FROM customers WHERE home_branch = '{HERE}' INTERSECT "
                f"SELECT customer_id FROM customers WHERE home_branch = '{THERE}'"]:
        assert view(run(me, sql, backend))["rows"] == [], sql


def test_a_teller_with_no_branch_sees_nobody():
    assert view(run(token("teller_lost"), "SELECT customer_id FROM customers"))["rows"] == []


def test_teller_sees_parts_and_manager_sees_names_but_never_whole_identifiers():
    sql = "SELECT c.cust_nm, k.pan_no, c.mob_no FROM customers c JOIN kyc_records k ON k.customer_id = c.customer_id " \
          f"WHERE c.home_branch = '{HERE}' AND k.pan_no IS NOT NULL ORDER BY c.customer_id"
    raw, t, m = (view(run(h, sql))["rows"][0] for h in (ADMIN, token("teller_a"), token("manager_a")))
    assert "•" in t[0] and t[1] == "XXXXXX" + raw[1][-4:] and "X" in t[2]
    assert m[0] == raw[0] and m[2] == raw[2] and m[1] == t[1]


def test_teller_reads_no_free_text():
    v = view(run(token("teller_a"), "SELECT ticket_text FROM support_tickets"))
    assert v["columns"][0]["strategy"] == "REDACT"


def ask(who: str) -> int:
    key = view(run(token(who), "SELECT kyc_id FROM kyc_records WHERE pan_no IS NOT NULL"))["rows"][0][0]
    r = client.post("/api/breakglass", headers=token(who), json={
        "table": "kyc_records", "column": "pan_no", "key_column": "kyc_id", "key_value": key,
        "reason": "Customer is at the counter and wants this checked."})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def decide(who: str, id: int) -> int:
    return client.post(f"/api/breakglass/{id}/decision", headers=token(who), json={"approve": True}).status_code


def test_a_manager_approves_only_their_own_tellers():
    id = ask("teller_a")
    assert [decide(w, id) for w in ("teller_a", "teller_b", "support_ravi", "analyst_kavya")] == [403] * 4
    seen = client.get("/api/breakglass", headers=token("manager_a")).json()["requests"]
    assert next(g for g in seen if g["id"] == id)["can_decide"]
    assert decide("manager_a", id) == 200
    assert client.post(f"/api/breakglass/{id}/reveal", headers=token("teller_a")).status_code == 200
    assert client.post(f"/api/breakglass/{id}/reveal", headers=token("manager_a")).status_code == 403

    other = ask("teller_b")
    assert other not in {g["id"] for g in client.get("/api/breakglass", headers=token("manager_a")).json()["requests"]}
    assert decide("manager_a", other) == 403 and decide("admin_anita", other) == 200


def test_a_manager_cannot_approve_themselves():
    id = ask("manager_a")
    assert decide("manager_a", id) == 403


def test_branch_staff_cannot_use_admin_doors():
    for who in ("teller_a", "manager_a"):
        assert client.post("/api/passwords", headers=token(who), json={"username": "teller_a"}).status_code == 403
        assert client.put("/api/policy", headers=token(who), json={"tag": "PII_HIGH", "role": who, "strategy": "CLEAR"}).status_code == 403
        assert client.post("/api/query/compare", headers=token(who), json={"sql": "SELECT 1"}).status_code == 403
