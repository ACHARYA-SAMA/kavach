"""HTTP API and static file host for the Kavach console."""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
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
from .store import COMPARED, ROLES, Store

log = logging.getLogger("kavach")
store = Store()
engine = MaskingEngine(store, Masker(settings.SECRET))


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    threading.Thread(target=_warm_up, name="kavach-warm-up", daemon=True).start()
    yield


app = FastAPI(title="Kavach — Smart Data Masking", version="1.0.0", lifespan=_lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


# the hash allows the report's one inline handler, print(): it is opened from memory and inherits this policy
CSP = ("default-src 'self'; script-src 'self' 'unsafe-hashes' 'sha256-Ul1RMxNBbPGH9E+ofhdT7m0RVSwiCXU33cMrTtNPpo8='; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

MAX_BODY = 200_000      # the longest question allowed is 20,000 characters


@app.middleware("http")
async def no_tokens_in_addresses(request: Request, call_next):
    """Addresses end up in server logs, browser history and Referer headers, so a session token in one is refused,
    not used. The console sends it in the Authorization header everywhere, the report and scan stream included."""
    if request.url.path.startswith("/api/") and "token" in request.query_params:
        return JSONResponse({"detail": "Send the session token in the Authorization header, never in the address."},
                            status_code=400)
    if "transfer-encoding" in request.headers or int(request.headers.get("content-length") or 0) > MAX_BODY:
        # refused before a byte is read, signed in or not; every client of this API says how long its body is
        return JSONResponse({"detail": "That request is too large."}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"      # no other site may put the approve button under its own page
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.url.path not in ("/docs", "/redoc"):      # those two load their viewer from a CDN
        response.headers["Content-Security-Policy"] = CSP
    return response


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
            engine.common_words(b, index)
        except Exception as e:  # noqa: BLE001 - a backend failing here is reported by /api/backends
            log.warning("warming up %s failed: %s", key, type(e).__name__)    # the type only: a message may quote data


# ---------------------------------------------------------------- auth helpers
def _token(authorization: str | None = Header(default=None)) -> str | None:
    return authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None


def current_user(token: str | None = Depends(_token)) -> dict[str, Any]:
    user = auth.verify(token)
    if not user or store.session_ended(auth.fingerprint(token)) or user["via"].startswith("pw-") and not store.password_live(user["username"], int(user["via"][3:])):
        # a temporary password that ran out, was taken back or was replaced ends its sessions at once
        raise HTTPException(401, "Sign in first.")
    return user


def admin_user(user: dict = Depends(current_user)) -> dict[str, Any]:
    if user["role"] != "Admin":
        raise HTTPException(403, "Only Admins can do this.")
    return user


def _note(user: dict, outcome: str, event: str, backend: str = "-") -> None:
    """What an Admin changes goes into the audit trail too: fixed wording and names from the staff file and catalog."""
    store.log(username=user["username"], role=user["role"], backend=backend, event=event, outcome=outcome, mode="admin")


def _backend(key: str) -> connectors.Backend:
    try:
        return connectors.get(key)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


def _scanned(key: str) -> bool:
    """Every column in the database has a catalog entry. A scan cut short by a restart leaves some out."""
    known = store.catalog_index(key)
    return bool(known) and all((t.lower(), c.lower()) in known for t, cols in _backend(key).schema().items() for c, _ in cols)


def _ensure_scanned(key: str) -> None:
    lock = _scan_locks.setdefault(key, threading.Lock())
    if not lock.locked() and _scanned(key):
        return
    with lock:      # a scan saves column by column: wait for it rather than read half a catalog
        if not _scanned(key):
            for ev in scanner.scan(_backend(key)):
                if ev["type"] == "column":
                    store.save_finding(key, ev["finding"])


# ---------------------------------------------------------------- models
class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    code: str | None = Field(default=None, max_length=12)            # an Admin's own authenticator code
    password: str | None = Field(default=None, max_length=64)        # a temporary password, for everyone else
    approval: str | None = Field(default=None, max_length=12)        # and the code on an Admin's authenticator now


class SetupIn(BaseModel):
    username: str = Field(max_length=64)
    setup_code: str | None = Field(default=None, max_length=32)


class ConfirmIn(SetupIn):
    code: str = Field(max_length=12)


class StaffIn(BaseModel):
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


@app.get("/api/users")
def list_users(_: dict = Depends(current_user)) -> list[dict[str, str]]:
    return list(auth.users().values())


def _address(request: Request) -> str:
    return request.client.host if request.client else ""


def _signed_in(user: dict, where: str, how: str, event: str, until: float | None = None) -> dict[str, Any]:
    auth.forgive(user["username"], where)
    store.log(username=user["username"], role=user["role"], backend="-", event=event, outcome="SIGNED_IN", mode="sign-in")
    return {"token": auth.issue(user["username"], how, until), "user": user}


def _failed(user: dict | None, where: str) -> None:
    auth.missed(user["username"] if user else "?", where)
    if user:      # at most a hundred in five minutes, then the counter refuses first
        store.log(username=user["username"], role=user["role"], backend="-", event="a sign-in with this username failed",
                  outcome="SIGNIN_FAILED", mode="sign-in")


def _approved_by(code: str | None) -> str | None:
    """The Admin whose 'Kavach approvals' entry shows this code right now. Each code approves one sign-in. The Admin's
    sign-in code never approves anything: it is never read out to anyone."""
    for name, u in auth.users().items():
        row = store.totp(name) if code and u["role"] == "Admin" else None
        secret = auth.unseal(row["secret"]) if row and row["via"] == "invite" else None
        step = auth.matching_step(auth.approval_secret(secret), code) if secret else None
        if step is not None and store.approval_step(name, step):
            return name
    return None


@app.post("/api/login")
def login(body: LoginIn, where: str = Depends(_address)) -> dict[str, Any]:
    """Admins: username and the code on their authenticator. Everyone else: username, the temporary password an Admin
    made for them, and the code on that Admin's 'Kavach approvals' entry now, so every such sign-in is approved as it
    happens.
    A username alone never signs anyone in."""
    user = auth.users().get(body.username)
    name = body.username if user else "?"      # made-up names share one counter: they can't buy more tries, or more work
    if auth.locked(name, where):
        raise HTTPException(429, "Too many wrong tries for this username. Wait five minutes and try again.")
    if body.password is not None:
        row = store.password(name) if user and user["role"] != "Admin" else None
        digest = auth.password_digest(body.password, row["salt"] if row else b"nobody")      # same time either way
        if not row or not hmac.compare_digest(digest, row["digest"]):
            _failed(user, where)
            raise HTTPException(401, "That username and temporary password don't match, or the password has run out. "
                                     "Ask the Admin for a new one.")
        approver = _approved_by(body.approval)
        if not approver:
            _failed(user, where)
            raise HTTPException(401, "The approval code didn't work. Ask the Admin for the six digits showing on their "
                                     "'Kavach approvals' entry right now.")
        return _signed_in(user, where, f"pw-{row['gen']}", f"signed in with a temporary password, approved by {approver}",
                          until=row["expires_at"])
    if body.code:
        row = store.totp(name) if user and user["role"] == "Admin" else None
        secret = auth.unseal(row["secret"]) if row and row["via"] == "invite" else None
        step = auth.matching_step(secret, body.code) if secret else None
        if step is None:
            _failed(user, where)
            raise HTTPException(401, "That username and code don't match. Codes change every 30 seconds: use the one "
                                     "showing now.")
        if not store.totp_step(name, step):
            raise HTTPException(401, "That code was already used. Wait for the next one.")
        return _signed_in(user, where, "totp", "signed in with an authenticator")
    raise HTTPException(401, "Admins: your username and the six digits on your authenticator. Everyone else: your "
                             "temporary password and the Admin's approval code.")


def _setup_allowed(body: SetupIn, where: str, use: bool = False) -> dict[str, str]:
    """Only Admins use an authenticator, and setting one up needs a one-time code from `kavach enroll`."""
    user = auth.users().get(body.username)
    name = body.username if user else "?"
    if auth.locked(name, where):
        raise HTTPException(429, "Too many wrong tries. Wait five minutes and try again.")
    if not (user and user["role"] == "Admin" and body.setup_code
            and store.setup_code_ok(auth.setup_digest(body.setup_code), body.username, use)):
        auth.missed(name, where)
        raise HTTPException(403, "That setup code isn't valid for this username. Setup codes work once, for "
                                 f"{auth.SETUP_MINUTES} minutes: make a new one with kavach enroll <username>.")
    return user


@app.post("/api/totp/setup")
def totp_setup(body: SetupIn, where: str = Depends(_address)) -> dict[str, Any]:
    """A new secret for this Admin's authenticator app, as a QR code. It replaces the old one only after a code from it
    is sent back to /api/totp/confirm, so a scan that went wrong never locks anyone out. Scan it on two phones to have
    two that can sign in and approve."""
    user = _setup_allowed(body, where)
    secret = auth.new_secret()
    store.totp_pending(user["username"], auth.seal(secret), "invite")
    link = auth.link(user["username"], secret)
    qr = segno.make(link, error="m", micro=False)
    return {"username": user["username"], "secret": secret, "link": link,
            "qr": ["".join("1" if c & 1 else "0" for c in row) for row in qr.matrix]}


@app.post("/api/totp/confirm")
def totp_confirm(body: ConfirmIn, where: str = Depends(_address)) -> dict[str, Any]:
    _setup_allowed(body, where)
    row = store.totp(body.username)
    if not row or not row["pending"]:
        raise HTTPException(409, "Start the setup first: scan the QR code, then send a code from the app.")
    step = auth.matching_step(auth.unseal(row["pending"]) or "", body.code) if auth.unseal(row["pending"]) else None
    if step is None:
        auth.missed(body.username, where)
        raise HTTPException(401, "That code doesn't match the QR code just scanned. Use the six digits showing now.")
    _setup_allowed(body, where, use=True)
    store.totp_activate(body.username, step)
    return _signed_in(auth.users()[body.username], where, "totp", "set up an authenticator and signed in")


@app.get("/api/totp/approvals")
def approvals_qr(user: dict = Depends(admin_user)) -> dict[str, Any]:
    """The QR code for the second authenticator entry, 'Kavach approvals', whose codes approve staff sign-ins and
    nothing else. Made from the Admin's own secret, so it needs no new setup."""
    row = store.totp(user["username"])
    secret = auth.unseal(row["secret"]) if row and row["via"] == "invite" and row["secret"] else None
    if not secret:
        raise HTTPException(409, "Set up your authenticator first.")
    link = auth.link(user["username"], auth.approval_secret(secret), f"{auth.ISSUER} approvals")
    qr = segno.make(link, error="m", micro=False)
    _note(user, "APPROVALS_SHOWN", "showed the QR code of their approvals entry")
    return {"username": user["username"], "link": link,
            "qr": ["".join("1" if c & 1 else "0" for c in row) for row in qr.matrix]}


@app.get("/api/passwords")
def list_passwords(_: dict = Depends(admin_user)) -> list[dict[str, Any]]:
    return store.passwords()


@app.post("/api/passwords")
def make_password(body: StaffIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    """A temporary password for someone who isn't an Admin. Shown once, here; only a salted hash is kept. It lasts
    TEMP_PASSWORD_HOURS, replaces any earlier one, and still needs an Admin's code at every sign-in."""
    who = auth.users().get(body.username)
    if not who:
        raise HTTPException(404, "No such person in the staff file.")
    if who["role"] == "Admin":
        raise HTTPException(400, "Admins sign in with their authenticator, not a password.")
    password, salt = auth.new_password(), secrets.token_bytes(16)
    expires_at = time.time() + settings.TEMP_PASSWORD_HOURS * 3600
    store.password_set(who["username"], auth.password_digest(password, salt), salt, secrets.randbelow(2 ** 31),
                       expires_at, user["username"])
    store.log(username=user["username"], role=user["role"], backend="-", outcome="PASSWORD_MADE", mode="sign-in",
              event=f"made a temporary password for {who['username']}, {settings.TEMP_PASSWORD_HOURS} hours")
    return {"username": who["username"], "password": password, "expires_at": expires_at}


@app.delete("/api/passwords/{username}")
def take_back_password(username: str, user: dict = Depends(admin_user)) -> dict[str, Any]:
    if not store.password_drop(username):
        raise HTTPException(404, "That person has no temporary password.")
    store.log(username=user["username"], role=user["role"], backend="-", outcome="PASSWORD_TAKEN", mode="sign-in",
              event=f"took back the temporary password of {username}; their sessions ended")
    return {"ok": True}


@app.post("/api/logout")
def logout(token: str = Depends(_token), user: dict = Depends(current_user)) -> dict[str, Any]:
    """Ends this session on the server, so a copy of it is worth nothing."""
    store.end_session(auth.fingerprint(token), time.time() + settings.TOKEN_TTL_S)
    store.log(username=user["username"], role=user["role"], backend="-", event="signed out", outcome="SIGNED_OUT", mode="sign-in")
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)) -> dict[str, Any]:
    return user


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {"anyone_enrolled": store.enrolled() > 0, "temp_password_hours": settings.TEMP_PASSWORD_HOURS,
            "tags": TAGS, "roles": ROLES, "strategies": STRATEGIES, "max_rows": settings.MAX_ROWS,
            "purposes": [{"key": p.key, "label": p.label, "why": p.why, "roles": list(p.roles),
                          "needs": [t for t in TAGS if t in p.needs]} for p in purposes.PURPOSES.values()],
            "default_purpose": purposes.DEFAULT}


@app.get("/api/backends")
def list_backends(user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    out = []
    for b in connectors.backends().values():
        st = b.status()
        if st["online"]:
            schema = b.schema()
            st.update(tables=len(schema), columns=sum(len(c) for c in schema.values()),
                      scanned=store.has_catalog(b.key))
        elif user["role"] != "Admin":
            st["error"] = "This database isn't answering."      # a driver's own text names hosts and accounts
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
    if user["role"] != "Admin":
        for e in entries:      # partial values of any customer: more than an Analyst may see, and beyond everyone else's own
            e["evidence"]["examples"] = []
    return entries


@app.patch("/api/catalog/{backend}/{table}/{column}")
def override(backend: str, table: str, column: str, body: OverrideIn, user: dict = Depends(admin_user)) -> dict:
    try:
        store.override(backend, table, column, body.tag, body.detector)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    entry = store.catalog_index(backend)[(table.lower(), column.lower())]
    _note(user, "TAG_CHANGED", f"tagged {entry['table']}.{entry['column']} {body.tag or 'as not personal'}", backend)
    return {"ok": True}


@app.get("/api/scan/stream")
def scan_stream(backend: str = "sqlite", user: dict = Depends(admin_user)) -> StreamingResponse:
    """Server-sent events, read with fetch() so the badge travels in the Authorization header."""
    b = _backend(backend)
    lock = _scan_locks.setdefault(backend, threading.Lock())

    def events():
        if not lock.acquire(blocking=False):
            yield "data: " + json.dumps({"type": "busy"}) + "\n\n"
            return
        _note(user, "SCANNED", "scanned every column again", backend)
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
def put_policy(body: PolicyIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    was = store.policy().get(body.tag, {}).get(body.role)
    try:
        store.set_policy(body.tag, body.role, body.strategy)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    _note(user, "RULE_CHANGED", f"changed {body.tag} for {body.role} from {was} to {body.strategy}")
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
def reset_policy(user: dict = Depends(admin_user)) -> dict[str, Any]:
    store.reset_policy()
    _note(user, "RULE_CHANGED", "put every rule back to the default")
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
    return engine.run(user, body.backend, body.sql, body.limit, roles=list(COMPARED), purpose=body.purpose)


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


@app.get("/api/assignments")
def list_assignments(user: dict = Depends(current_user)) -> dict[str, Any]:
    """Which customers each Support user may see."""
    return {"enforced": True, "roles": sorted(scope.ROLES),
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
    _note(user, "ASSIGNED", f"gave {who['username']} one {'customer' if body.customer_id else 'case'}")
    return next(a for a in store.assignments() if a["id"] == id)


@app.post("/api/assignments/open-cases")
def assign_open_cases(body: StaffIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    """Every case that is open now, to one Support person. Each stops counting by itself when its case closes."""
    who = auth.users().get(body.username)
    if not who or who["role"] not in scope.ROLES:
        raise HTTPException(400, f"Only {', '.join(sorted(scope.ROLES))} staff are limited to assigned customers.")
    b = next((x for x in connectors.backends().values() if x.status()["online"]), None)
    if b is None:
        raise HTTPException(503, "No database is running to read the cases from.")
    cases = [str(r[0]) for r in b.run(f"SELECT {scope.CASE_ID} FROM {scope.CASES} WHERE {scope.CASE_STATUS} IN "  # nosec B608  # names are module constants
                                      f"({', '.join(repr(x) for x in scope.OPEN)})", 100_000)[1]]
    have = {a["ticket_id"] for a in store.assignments(who["username"])}
    new = [c for c in cases if c not in have]
    for c in new:
        store.assign(who["username"], None, c, user["username"])
    _note(user, "ASSIGNED", f"gave {who['username']} {len(new)} open cases")
    return {"assigned": len(new), "open_cases": len(cases)}


@app.delete("/api/assignments/{id}")
def remove_assignment(id: int, user: dict = Depends(admin_user)) -> dict[str, Any]:
    if not store.unassign(id):
        raise HTTPException(404, "No such assignment.")
    _note(user, "UNASSIGNED", "took an assignment back")
    return {"ok": True}


@app.get("/api/breakglass")
def glass_list(user: dict = Depends(current_user)) -> dict[str, Any]:
    people = [None] if user["role"] == "Admin" else [
        n for n in auth.users() if n == user["username"] or breakglass.may_decide(user, n)]
    found = sorted((g for n in people for g in store.glass(n)), key=lambda g: -g["id"])
    return {"minutes": breakglass.MINUTES,
            "requests": [{**g, "can_decide": breakglass.may_decide(user, g["username"])} for g in found]}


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
def glass_decision(id: int, body: DecisionIn, user: dict = Depends(current_user)) -> dict[str, Any]:
    return _glass(breakglass.decide, engine, user, id, body.approve, body.note)


@app.post("/api/breakglass/{id}/revoke")
def glass_revoke(id: int, user: dict = Depends(current_user)) -> dict[str, Any]:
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


@app.get("/api/audit")
def audit(limit: int = 200, user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    return store.audit(max(1, min(limit, 1000)), None if user["role"] == "Admin" else user["username"])


@app.get("/api/integrity")
def integrity(backend: str = "sqlite", _: dict = Depends(current_user)) -> dict[str, Any]:
    """Fingerprint every table. The first call is the baseline; later calls must match it exactly."""
    b = _backend(backend)
    t0 = time.perf_counter()
    prints = {t: b.fingerprint(t) for t in b.schema()}
    base = _baselines.setdefault(backend, {"taken_at": time.time(), "tables": prints})
    then = base["tables"]
    tables = [{**p, "baseline": then[t]["digest"] if t in then else None,
               "intact": t in then and p["digest"] == then[t]["digest"] and p["rows"] == then[t]["rows"]}
              for t, p in prints.items()]
    gone = sorted(set(then) - set(prints))          # a dropped table breaks the seal too
    return {"backend": backend, "baseline_at": base["taken_at"], "checked_at": time.time(), "missing": gone,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000), "intact": not gone and all(t["intact"] for t in tables),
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
