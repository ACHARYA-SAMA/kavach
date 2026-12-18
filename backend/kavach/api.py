"""HTTP API and static file host for the Kavach console."""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from typing import Any

import segno
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, breakglass, connectors, parity, purposes, report, risk, scanner, scope, settings, views
from .detectors import TAGS
from .engine import MaskingEngine
from .masking import STRATEGIES, Masker
from .store import ROLES, Store

store = Store()
engine = MaskingEngine(store, Masker(settings.SECRET))
app = FastAPI(title="Kavach — Smart Data Masking", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def no_tokens_in_addresses(request: Request, call_next):
    """Addresses end up in server logs, browser history and Referer headers, so a session token in one is refused,
    not used. The console sends it in the Authorization header everywhere, the report and scan stream included."""
    if request.url.path.startswith("/api/") and "token" in request.query_params:
        return JSONResponse({"detail": "Send the session token in the Authorization header, never in the address."},
                            status_code=400)
    return await call_next(request)

_scan_locks: dict[str, threading.Lock] = {}
_baselines: dict[str, dict[str, Any]] = {}


def _warm_up() -> None:
    """Scan and fingerprint every reachable backend at startup, so no request pays for it."""
    for key, b in connectors.backends().items():
        if not b.status()["online"]:
            continue
        try:
            _ensure_scanned(key)
            _baselines.setdefault(key, {"taken_at": time.time(),
                                        "tables": {t: b.fingerprint(t) for t in b.schema()}})
            index = store.catalog_index(key)
            engine.known_names(b, index)
            engine.exit.load(b, index)
        except Exception:  # noqa: BLE001 - a backend failing here is reported by /api/backends
            pass


@app.on_event("startup")
def _start_warm_up() -> None:
    threading.Thread(target=_warm_up, name="kavach-warm-up", daemon=True).start()


# ---------------------------------------------------------------- auth helpers
def current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None
    user = auth.verify(token)
    if not user:
        raise HTTPException(401, "Sign in first.")
    return user


def admin_user(user: dict = Depends(current_user)) -> dict[str, Any]:
    if user["role"] != "Admin":
        raise HTTPException(403, "Only Admins can do this.")
    return user


def _backend(key: str) -> connectors.Backend:
    try:
        return connectors.get(key)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


def _ensure_scanned(key: str) -> None:
    if store.has_catalog(key):
        return
    lock = _scan_locks.setdefault(key, threading.Lock())
    with lock:
        if not store.has_catalog(key):
            for ev in scanner.scan(_backend(key)):
                if ev["type"] == "column":
                    store.save_finding(key, ev["finding"])


# ---------------------------------------------------------------- models
class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    code: str | None = Field(default=None, max_length=12)


class SetupIn(BaseModel):
    username: str = Field(max_length=64)
    setup_code: str | None = Field(default=None, max_length=32)


class ConfirmIn(SetupIn):
    code: str = Field(max_length=12)


class InviteIn(BaseModel):
    username: str = Field(max_length=64)


class AssignIn(BaseModel):
    username: str = Field(max_length=64)
    customer_id: str | None = Field(default=None, max_length=40)
    ticket_id: str | None = Field(default=None, max_length=40)


class QueryIn(BaseModel):
    backend: str = "sqlite"
    sql: str = Field(max_length=20_000)
    limit: int = 200
    purpose: str | None = None


class PolicyIn(BaseModel):
    tag: str
    role: str
    strategy: str


class OverrideIn(BaseModel):
    tag: str
    detector: str | None = None


# ---------------------------------------------------------------- routes
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "version": app.version}


def maybe_user(authorization: str | None = Header(default=None)) -> dict[str, Any] | None:
    token = authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None
    return auth.verify(token)


@app.get("/api/users")
def list_users(user: dict | None = Depends(maybe_user)) -> list[dict[str, str]]:
    """The badge list is the demo's front door. Outside demo mode it is for signed-in staff only."""
    if not settings.DEMO and not user:
        raise HTTPException(401, "Sign in first.")
    return list(auth.users().values())


_WRONG = "That username and code don't match. Codes change every 30 seconds: use the one showing now."


def _code_for(username: str, code: str, sealed: bytes | None, via: str | None) -> int:
    """The time step of a correct, unused code from this user's authenticator, or an HTTP error."""
    if auth.locked(username):
        raise HTTPException(429, "Too many wrong codes. Wait five minutes and try again.")
    secret = auth.unseal(sealed)
    usable = secret and (via == "invite" or settings.DEMO and via == "demo")
    step = auth.matching_step(secret, code) if usable else None
    if step is None:
        auth.missed(username)
        raise HTTPException(401, _WRONG)
    return step


@app.post("/api/login")
def login(body: LoginIn) -> dict[str, Any]:
    """With a code: authenticator sign-in, the only way in outside demo mode. Without one: a demo badge."""
    user = auth.users().get(body.username)
    if body.code:
        row = store.totp(body.username) if user else None
        step = _code_for(body.username, body.code, row and row["secret"], row and row["via"])
        if not store.totp_step(body.username, step):
            raise HTTPException(401, "That code was already used. Wait for the next one.")
        auth.forgive(body.username)
        # an authenticator set up in demo mode, without a setup code, only ever gives a demo badge
        return {"token": auth.issue(user["username"], "totp" if row["via"] == "invite" else "demo"), "user": user}
    if not settings.DEMO:
        raise HTTPException(401, "Enter the six-digit code from your authenticator app.")
    if not user:
        raise HTTPException(404, "Unknown user.")
    return {"token": auth.issue(user["username"], "demo"), "user": user}


def _setup_allowed(body: SetupIn, use: bool = False) -> dict[str, str]:
    """Setting up an authenticator needs a one-time setup code from an operator, except in demo mode."""
    user = auth.users().get(body.username)
    if auth.locked(body.username):
        raise HTTPException(429, "Too many wrong tries. Wait five minutes and try again.")
    if settings.DEMO and not body.setup_code and user:
        return user
    if not (user and body.setup_code and store.setup_code_ok(auth.setup_digest(body.setup_code), body.username, use)):
        auth.missed(body.username)
        raise HTTPException(403, "That setup code isn't valid for this username. Setup codes work once, for "
                                 f"{auth.SETUP_MINUTES} minutes: ask an Admin for a new one.")
    return user


@app.post("/api/totp/setup")
def totp_setup(body: SetupIn) -> dict[str, Any]:
    """A new secret for this person's authenticator app, as a QR code. It works only after a code from it is sent
    back to /api/totp/confirm, so a scan that went wrong never locks anyone out."""
    user = _setup_allowed(body)
    secret = auth.new_secret()
    store.totp_pending(user["username"], auth.seal(secret), "demo" if settings.DEMO and not body.setup_code else "invite")
    link = auth.link(user["username"], secret)
    qr = segno.make(link, error="m", micro=False)
    return {"username": user["username"], "secret": secret, "link": link,
            "qr": ["".join("1" if c & 1 else "0" for c in row) for row in qr.matrix]}


@app.post("/api/totp/confirm")
def totp_confirm(body: ConfirmIn) -> dict[str, Any]:
    _setup_allowed(body)
    row = store.totp(body.username)
    if not row or not row["pending"]:
        raise HTTPException(409, "Start the setup first: scan the QR code, then send a code from the app.")
    step = _code_for(body.username, body.code, row["pending"], row["pending_via"])
    _setup_allowed(body, use=True)
    store.totp_activate(body.username, step)
    auth.forgive(body.username)
    user = auth.users()[body.username]
    return {"token": auth.issue(user["username"], "totp" if row["pending_via"] == "invite" else "demo"), "user": user}


@app.get("/api/me")
def me(user: dict = Depends(current_user)) -> dict[str, Any]:
    return user


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {"demo": settings.DEMO, "anyone_enrolled": settings.DEMO or store.enrolled() > 0,
            "tags": TAGS, "roles": ROLES, "strategies": STRATEGIES, "max_rows": settings.MAX_ROWS,
            "purposes": [{"key": p.key, "label": p.label, "why": p.why, "roles": list(p.roles),
                          "needs": [t for t in TAGS if t in p.needs]} for p in purposes.PURPOSES.values()],
            "default_purpose": purposes.DEFAULT}


@app.get("/api/backends")
def list_backends(_: dict = Depends(current_user)) -> list[dict[str, Any]]:
    out = []
    for b in connectors.backends().values():
        st = b.status()
        if st["online"]:
            schema = b.schema()
            st.update(tables=len(schema), columns=sum(len(c) for c in schema.values()),
                      scanned=store.has_catalog(b.key))
        out.append(st)
    return out


@app.get("/api/schema")
def schema(backend: str = "sqlite", _: dict = Depends(current_user)) -> dict[str, Any]:
    b = _backend(backend)
    _ensure_scanned(backend)
    cat = store.catalog_index(backend)
    tables = []
    for t, cols in b.schema().items():
        tables.append({"name": t, "columns": [
            {"name": c, "type": ty, **{k: (cat.get((t.lower(), c.lower())) or {}).get(k) for k in
                                       ("tag", "status", "detector", "confidence")}} for c, ty in cols]})
    return {"backend": backend, "tables": tables}


@app.get("/api/catalog")
def catalog(backend: str = "sqlite", user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    _backend(backend)
    _ensure_scanned(backend)
    entries = store.catalog(backend)
    if user["role"] == "Analyst":
        for e in entries:      # the examples are partial values, which is more than an Analyst may see
            e["evidence"]["examples"] = []
    return entries


@app.patch("/api/catalog/{backend}/{table}/{column}")
def override(backend: str, table: str, column: str, body: OverrideIn, _: dict = Depends(admin_user)) -> dict:
    try:
        store.override(backend, table, column, body.tag, body.detector)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/api/scan/stream")
def scan_stream(backend: str = "sqlite", _: dict = Depends(admin_user)) -> StreamingResponse:
    """Server-sent events, read with fetch() so the badge travels in the Authorization header."""
    b = _backend(backend)
    lock = _scan_locks.setdefault(backend, threading.Lock())

    def events():
        if not lock.acquire(blocking=False):
            yield "data: " + json.dumps({"type": "busy"}) + "\n\n"
            return
        try:
            for ev in scanner.scan(b):
                if ev["type"] == "column":
                    store.save_finding(backend, ev["finding"])
                yield "data: " + json.dumps(ev, default=str) + "\n\n"
        except Exception as e:  # noqa: BLE001
            yield "data: " + json.dumps({"type": "error", "message": str(e)[:300]}) + "\n\n"
        finally:
            lock.release()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/policy")
def get_policy(_: dict = Depends(current_user)) -> dict[str, Any]:
    return {"policy": store.policy(), "tags": TAGS, "roles": ROLES, "strategies": STRATEGIES}


@app.put("/api/policy")
def put_policy(body: PolicyIn, _: dict = Depends(admin_user)) -> dict[str, Any]:
    try:
        store.set_policy(body.tag, body.role, body.strategy)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"policy": store.policy()}


PREVIEW_SAMPLES = {
    "PII_HIGH": ("4111 1111 2079 2521", "CARD_NUMBER"),
    "PII_MEDIUM": ("+91 99999 62618", "PHONE"),
    "FINANCIAL_CONFIDENTIAL": ("67514.25", "MONEY"),
    "QUASI_IDENTIFIER": ("122017", "PINCODE"),
    "FREE_TEXT_PII": ("Called cust on 9000052135. Verified DOB 04 Dec 1965, card 4012 8888 7449 6777 blocked.", None),
    "PSEUDONYMOUS_ID": ("CIF-E6U7GZX0", "CUSTOMER_ID"),
}


@app.get("/api/policy/preview")
def policy_preview(_: dict = Depends(current_user)) -> dict[str, Any]:
    """What one sample value looks like to every role under the current policy."""
    pol = store.policy()
    out: dict[str, Any] = {}
    for tag, (sample, kind) in PREVIEW_SAMPLES.items():
        out[tag] = {"sample": sample, "kind": kind, "roles": {}}
        for role in ROLES:
            strat = pol.get(tag, {}).get(role, "REDACT")
            text_policy = {t: pol.get(t, {}).get(role, "REDACT") for t in TAGS}
            value, spans = engine.masker.apply(sample, strat, kind, text_policy=text_policy)
            out[tag]["roles"][role] = {"strategy": strat, "value": value, "spans": spans}
    return out


@app.post("/api/policy/reset")
def reset_policy(_: dict = Depends(admin_user)) -> dict[str, Any]:
    store.reset_policy()
    return {"policy": store.policy()}


@app.post("/api/query")
def query(body: QueryIn, user: dict = Depends(current_user)) -> dict[str, Any]:
    _backend(body.backend)
    _ensure_scanned(body.backend)
    return engine.run(user, body.backend, body.sql, body.limit, purpose=body.purpose)


@app.post("/api/query/compare")
def compare(body: QueryIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    _backend(body.backend)
    _ensure_scanned(body.backend)
    return engine.run(user, body.backend, body.sql, body.limit, roles=list(ROLES), purpose=body.purpose)


@app.post("/api/parity")
def parity_check(body: QueryIn, user: dict = Depends(current_user)) -> dict[str, Any]:
    """Ask every database the same question under the caller's badge and compare the masked answers."""
    _backend(body.backend)
    for key, b in connectors.backends().items():
        if b.status()["online"]:
            _ensure_scanned(key)
    return parity.check(engine, user, body.backend, body.sql, min(body.limit, 100), body.purpose)


class GlassIn(BaseModel):
    backend: str = "sqlite"
    table: str
    column: str
    key_column: str
    key_value: str = Field(max_length=200)
    reason: str = Field(max_length=500)
    purpose: str | None = None


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


@app.post("/api/totp/invite")
def totp_invite(body: InviteIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    """A one-time setup code an Admin hands to a colleague, to set up their authenticator once."""
    if body.username not in auth.users():
        raise HTTPException(404, "Unknown user.")
    code = auth.new_setup_code()
    store.setup_code_add(auth.setup_digest(code), body.username, time.time() + auth.SETUP_MINUTES * 60, user["username"])
    return {"username": body.username, "setup_code": code, "minutes": auth.SETUP_MINUTES}


@app.get("/api/assignments")
def list_assignments(user: dict = Depends(current_user)) -> dict[str, Any]:
    """Which customers each Support user may see outside demo mode."""
    return {"enforced": not settings.DEMO, "roles": sorted(scope.ROLES),
            "assignments": store.assignments(None if user["role"] == "Admin" else user["username"])}


@app.post("/api/assignments")
def add_assignment(body: AssignIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    who = auth.users().get(body.username)
    if not who or who["role"] not in scope.ROLES:
        raise HTTPException(400, f"Only {', '.join(sorted(scope.ROLES))} staff are limited to assigned customers.")
    if bool(body.customer_id) == bool(body.ticket_id):
        raise HTTPException(400, "Give either a customer ID or a case (ticket) ID.")
    b = next((x for x in connectors.backends().values() if x.status()["online"]), None)
    if b is None:
        raise HTTPException(503, "No database is running to check that ID against.")
    found = (b.lookup("customers", "customer_id", "customer_id", body.customer_id) if body.customer_id else
             b.lookup(scope.CASES, scope.CASE_CUSTOMER, scope.CASE_ID, body.ticket_id))
    if len(found) != 1:
        raise HTTPException(404, "No customer has that ID." if body.customer_id else "No case has that ID.")
    id = store.assign(body.username, body.customer_id, body.ticket_id, user["username"])
    return next(a for a in store.assignments() if a["id"] == id)


@app.delete("/api/assignments/{id}")
def remove_assignment(id: int, _: dict = Depends(admin_user)) -> dict[str, Any]:
    if not store.unassign(id):
        raise HTTPException(404, "No such assignment.")
    return {"ok": True}


@app.get("/api/breakglass")
def glass_list(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"minutes": breakglass.MINUTES,
            "requests": store.glass(None if user["role"] == "Admin" else user["username"])}


def _glass(fn, *args: Any) -> dict[str, Any]:
    try:
        return fn(*args)
    except breakglass.Refused as e:
        raise HTTPException(e.status, str(e)) from e


@app.post("/api/breakglass")
def glass_request(body: GlassIn, user: dict = Depends(current_user)) -> dict[str, Any]:
    _ensure_scanned(_backend(body.backend).key)
    return _glass(breakglass.request, engine, user, body.model_dump())


@app.post("/api/breakglass/{id}/decision")
def glass_decision(id: int, body: DecisionIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    return _glass(breakglass.decide, engine, user, id, body.approve, body.note)


@app.post("/api/breakglass/{id}/revoke")
def glass_revoke(id: int, user: dict = Depends(admin_user)) -> dict[str, Any]:
    return _glass(breakglass.revoke, engine, user, id)


@app.post("/api/breakglass/{id}/reveal")
def glass_reveal(id: int, user: dict = Depends(current_user)) -> dict[str, Any]:
    return _glass(breakglass.reveal, engine, user, id)


@app.get("/api/risk/users")
def users_at_risk(user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    scores = risk.user_risk(store.audit(2000), list(auth.users().values()), time.time())
    return scores if user["role"] == "Admin" else [s for s in scores if s["username"] == user["username"]]


@app.get("/api/performance")
def performance(_: dict = Depends(current_user)) -> dict[str, Any]:
    return {"live": store.timings(), "load_test": report.load_test()}


@app.get("/api/report", response_class=HTMLResponse)
def compliance_report(backend: str = "sqlite", user: dict = Depends(admin_user)) -> str:
    """The console fetches it with the Authorization header and opens it from memory, so no token is in an address."""
    b = _backend(backend)
    _ensure_scanned(backend)
    return report.html(user, b, store, integrity(backend, user))


@app.post("/api/demo/reset")
def reset_demo(user: dict = Depends(admin_user)) -> dict[str, Any]:
    if not settings.DEMO:
        raise HTTPException(403, "Resetting clears the audit trail, so it only works in demo mode.")
    store.reset_demo()
    for key, b in connectors.backends().items():
        if b.status()["online"]:
            with _scan_locks.setdefault(key, threading.Lock()):
                for ev in scanner.scan(b):
                    if ev["type"] == "column":
                        store.save_finding(key, ev["finding"])
    store.log(username=user["username"], role=user["role"], backend="sqlite", event="(demo reset)", outcome="RESET")
    return {"ok": True}


@app.get("/api/audit")
def audit(limit: int = 200, user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    return store.audit(min(limit, 1000), None if user["role"] == "Admin" else user["username"])


@app.get("/api/integrity")
def integrity(backend: str = "sqlite", _: dict = Depends(current_user)) -> dict[str, Any]:
    """Fingerprint every table. The first call is the baseline; later calls must match it exactly."""
    b = _backend(backend)
    t0 = time.perf_counter()
    prints = {t: b.fingerprint(t) for t in b.schema()}
    base = _baselines.setdefault(backend, {"taken_at": time.time(), "tables": prints})
    tables = [{**p, "baseline": base["tables"][t]["digest"],
               "intact": p["digest"] == base["tables"][t]["digest"] and p["rows"] == base["tables"][t]["rows"]}
              for t, p in prints.items()]
    return {"backend": backend, "baseline_at": base["taken_at"], "checked_at": time.time(),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000), "intact": all(t["intact"] for t in tables),
            "rows": sum(t["rows"] for t in tables), "tables": tables}


@app.get("/api/views", response_class=PlainTextResponse)
def masking_views(backend: str = "postgres", role: str = "Support", _: dict = Depends(admin_user)) -> str:
    if role not in ROLES:
        raise HTTPException(400, "Unknown role.")
    b = _backend(backend)
    _ensure_scanned(backend)
    return views.generate(b.dialect, role, b.schema(), store.catalog_index(backend), store.policy())


@app.get("/api/stats")
def stats(backend: str = "sqlite", _: dict = Depends(current_user)) -> dict[str, Any]:
    _backend(backend)
    _ensure_scanned(backend)
    cat = store.catalog(backend)
    by_tag = Counter(c["tag"] for c in cat if c["status"] == "TAGGED")
    by_table: dict[str, Counter] = {}
    for c in cat:
        by_table.setdefault(c["table"], Counter())[c["tag"] if c["status"] == "TAGGED" else "CLEAR"] += 1
    entities: Counter = Counter()
    for c in cat:
        entities.update(c["evidence"].get("entities", {}))
    return {"columns": len(cat), "tagged": sum(by_tag.values()), "review": sum(c["status"] == "REVIEW" for c in cat),
            "by_tag": dict(by_tag), "by_table": {t: dict(v) for t, v in by_table.items()},
            "free_text_entities": dict(entities.most_common()), "audit": store.audit_stats()}


# ---------------------------------------------------------------- static console
if settings.STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=settings.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = settings.STATIC_DIR / path
        if path and f.is_file() and settings.STATIC_DIR in f.resolve().parents:
            return FileResponse(f)
        # the page names the hashed files it needs, so an old copy would keep showing the old console
        return FileResponse(settings.STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
