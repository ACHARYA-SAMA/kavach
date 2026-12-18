"""Writes the Postman collection the Proof page offers: frontend/public/kavach.postman_collection.json.

    python scripts/make_postman.py

Run the folders top to bottom. The first signs everyone in: Arman with his authenticator code, the desks with the
temporary passwords Arman makes there and the codes on his 'Kavach approvals' entry, typed into the collection
variables just before sending.
scripts/run_postman.mjs skips that folder and makes sessions with the server's secret instead."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "kavach.postman_collection.json"
CARDS = "SELECT CARD_REF, CARD_NO, NAME_ON_CARD FROM cards ORDER BY CARD_REF LIMIT 3"
ANSWER = "const v = Object.values(pm.response.json().views)[0];"


def item(name, method, path, as_=None, body=None, tests=(), note=""):
    r = {"method": method, "header": [], "url": "{{base}}" + path, "description": note}
    if as_:
        r["header"].append({"key": "Authorization", "value": "Bearer {{" + as_ + "}}"})
    if body is not None:
        r["header"].append({"key": "Content-Type", "value": "application/json"})
        r["body"] = {"mode": "raw", "raw": json.dumps(body, indent=2), "options": {"raw": {"language": "json"}}}
    return {"name": name, "request": r, "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": list(tests)}}]}


def status(code=200):
    return f"pm.test('answers {code}', () => pm.response.to.have.status({code}));"


def check(text, code):
    return f"pm.test({json.dumps(text)}, () => {{ {code} }});"


def signed_in(var, role):
    return [status(), f"pm.collectionVariables.set('{var}', pm.response.json().token);",
            check("the server decides the role", f"pm.expect(pm.response.json().user.role).to.eql('{role}');")]


def temp_password(user):
    return item(f"Arman makes a temporary password for {user}", "POST", "/api/passwords", "admin", {"username": user}, [
        status(), f"pm.collectionVariables.set('{user}_password', pm.response.json().password);",
        check("it lasts 12 hours", "pm.expect(pm.response.json().expires_at - Date.now() / 1000).to.be.above(11 * 3600);")])


def staff_login(user, role, code_var):
    return item(f"{role} signs in, approved by Arman", "POST", "/api/login",
                body={"username": user, "password": "{{" + user + "_password}}", "approval": "{{" + code_var + "}}"},
                tests=signed_in(user, role), note=f"Set {code_var} to the six digits on Arman's 'Kavach approvals' entry just before sending.")


def ask(sql, purpose=None, backend="{{database}}"):
    return {"backend": backend, "sql": sql, "limit": 5, **({"purpose": purpose} if purpose else {})}


FOLDERS = [
    ("1. Sign in (by hand)", [
        item("Arman signs in with his authenticator", "POST", "/api/login", body={"username": "arman", "code": "{{arman_code}}"},
             tests=signed_in("admin", "Admin"), note="Set arman_code to the six digits on Arman's authenticator just before sending."),
        temp_password("support"), temp_password("analyst"),
        staff_login("support", "Support", "approval_code"), staff_login("analyst", "Analyst", "approval_code_2"),
        item("A username alone gets nobody in", "POST", "/api/login", body={"username": "support"}, tests=[status(401)]),
    ]),
    ("2. Support's customers", [
        item("Arman gives Support every open case", "POST", "/api/assignments/open-cases", "admin", {"username": "support"}, [
            status(), check("open cases exist", "pm.expect(pm.response.json().open_cases).to.be.above(0);")],
             note="Support sees only assigned customers. Each case stops counting by itself when it closes."),
    ]),
    ("2. Scanner", [
        item("See what it tagged", "GET", "/api/catalog?backend={{database}}", "admin", tests=[
            status(), "const c = pm.response.json();",
            check("the PAN behind col_7 is PII_HIGH", "pm.expect(c.find(x => x.column === 'col_7').tag).to.eql('PII_HIGH');"),
            check("balances are FINANCIAL_CONFIDENTIAL", "pm.expect(c.find(x => x.column === 'curr_bal').tag).to.eql('FINANCIAL_CONFIDENTIAL');")]),
    ]),
    ("3. One query, three badges", [
        item("Admin sees cards in full", "POST", "/api/query", "admin", ask(CARDS), [
            status(), ANSWER, check("nothing is hidden", "pm.expect(v.columns[1].strategy).to.eql('CLEAR');")]),
        item("Support sees 4111-XXXX-XXXX-1111", "POST", "/api/query", "support", ask(CARDS), [
            status(), ANSWER, check("only the ends of the card show", "pm.expect(v.rows[0][1]).to.match(/^\\d{4}-XXXX-XXXX-\\d{4}$/);")]),
        item("Analyst sees a token", "POST", "/api/query", "analyst", ask(CARDS), [
            status(), ANSWER, check("the card is a token", "pm.expect(v.rows[0][1]).to.match(/^tok_[0-9a-f]{12}$/);"),
            check("the name is redacted", "pm.expect(v.rows[0][2]).to.eql('[PERSON_NAME]');")]),
        item("All three side by side", "POST", "/api/query/compare", "admin", ask(CARDS), [
            status(), check("three views of one fetch", "pm.expect(Object.keys(pm.response.json().views)).to.have.members(['Admin', 'Support', 'Analyst']);")]),
        item("A purpose takes away what it doesn't need", "POST", "/api/query", "support",
             ask("SELECT cust_nm, curr_bal FROM customers JOIN accounts ON accounts.customer_id = customers.customer_id LIMIT 3", "kyc_verification"), [
                 status(), ANSWER, check("no balances for KYC", "pm.expect(v.columns[1].strategy).to.eql('REDACT');")]),
        item("Every database gives the same answer", "POST", "/api/parity", "analyst", ask(CARDS), [
            status(), check("same masking everywhere", "const r = pm.response.json(); pm.expect(r.compared < 2 || r.rules_match).to.eql(true);")]),
    ]),
    ("4. What gets refused", [
        item("Writing", "POST", "/api/query", "support", ask("UPDATE accounts SET curr_bal = 0"), [
            status(), check("refused", "pm.expect(pm.response.json().error.code).to.eql('NOT_A_READ');")]),
        item("Searching inside phone numbers", "POST", "/api/query", "analyst", ask("SELECT customer_id FROM customers WHERE mob_no LIKE '99999%'"), [
            status(), check("blocked", "pm.expect(pm.response.json().error.code).to.eql('INFERENCE_GUARD');")]),
        item("Support changing a rule", "PUT", "/api/policy", "support", {"tag": "PII_HIGH", "role": "Support", "strategy": "CLEAR"}, [status(403)]),
        item("No badge at all", "GET", "/api/catalog", tests=[status(401)]),
    ]),
    ("5. Break-glass", [
        item("Find a customer", "POST", "/api/query", "support", ask("SELECT customer_id, mob_no FROM customers ORDER BY customer_id DESC LIMIT 1"), [
            status(), ANSWER, "pm.collectionVariables.set('customer', v.rows[0][0]);"]),
        item("Support asks to see one phone number", "POST", "/api/breakglass", "support", {
            "backend": "{{database}}", "table": "customers", "column": "mob_no", "key_column": "customer_id", "key_value": "{{customer}}",
            "reason": "Caller lost their phone, need the old number blocked"}, [
                check("asked, or already waiting", "pm.expect(pm.response.code).to.be.oneOf([200, 409]);"),
                "if (pm.response.code === 200) pm.collectionVariables.set('request', pm.response.json().id);"]),
        item("Not yet", "POST", "/api/breakglass/{{request}}/reveal", "support", {}, [status(403)]),
        item("An Admin allows it", "POST", "/api/breakglass/{{request}}/decision", "admin", {"approve": True, "note": "Verified by callback"}, [status()]),
        item("Support sees that one field", "POST", "/api/breakglass/{{request}}/reveal", "support", {}, [
            status(), check("one value, with an end time", "const r = pm.response.json(); pm.expect(r.value).to.be.a('string'); pm.expect(r.expires_at).to.be.above(0);")]),
        item("The Admin takes it back", "POST", "/api/breakglass/{{request}}/revoke", "admin", {}, [status()]),
    ]),
    ("6. Proof", [
        item("No stored row has changed", "GET", "/api/integrity?backend={{database}}", "support", tests=[
            status(), check("all 129,260 rows match", "const r = pm.response.json(); pm.expect(r.intact).to.eql(true); pm.expect(r.rows).to.eql(129260);")]),
        item("It's all in the diary", "GET", "/api/audit?limit=20", "admin", tests=[
            status(), check("entries are there", "pm.expect(pm.response.json().length).to.be.above(0);")]),
        item("Who is behaving oddly", "GET", "/api/risk/users", "admin", tests=[status()]),
        item("Compliance report", "GET", "/api/report?backend={{database}}", "admin", tests=[
            status(), check("maps to DPDP", "pm.expect(pm.response.text()).to.include('DPDP Act 2023');")]),
        item("A badge in the address is refused", "GET", "/api/report?backend={{database}}&token={{admin}}", tests=[
            status(400), check("says to use the header", "pm.expect(pm.response.json().detail).to.include('Authorization header');")],
             note="Addresses land in server logs and browser history, so tokens travel in the Authorization header only."),
    ]),
]

collection = {
    "info": {"name": "Kavach: smart data masking (BFSI-01)",
             "description": "Run the folders in order. In folder 1, type the six digits on Arman's authenticator into arman_code, and those on his 'Kavach approvals' entry (Access page) into approval_code and approval_code_2, just before each request. `database` can be sqlite, postgres or mysql (cards columns need quotes in PostgreSQL).",
             "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable": [{"key": "base", "value": "http://127.0.0.1:8765"}, {"key": "database", "value": "sqlite"}]
    + [{"key": k, "value": ""} for k in ("arman_code", "approval_code", "approval_code_2", "support_password",
                                        "analyst_password", "admin", "support", "analyst", "customer", "request")],
    "item": [{"name": f"{i + 1}. {n.split('. ', 1)[1]}", "item": items} for i, (n, items) in enumerate(FOLDERS)],
}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(collection, indent=2) + "\n", encoding="utf-8")
print(f"{sum(len(i) for _, i in FOLDERS)} requests in {len(FOLDERS)} folders -> {OUT}")
