"""HTTP API and static file host for the Kavach console."""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, breakglass, connectors, parity, purposes, report, risk, scanner, settings, views
from .detectors import TAGS
from .engine import MaskingEngine
from .masking import STRATEGIES, Masker
from .store import ROLES, Store

store = Store()
engine = MaskingEngine(store, Masker(settings.SECRET))
app = FastAPI(title="Kavach — Smart Data Masking", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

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
    lock = _scan_locks.setdefault(key, threading.Lock())
    if store.has_catalog(key) and not lock.locked():
        return
    with lock:      # a scan saves column by column: wait for it rather than read half a catalog
        if not store.has_catalog(key):
            for ev in scanner.scan(_backend(key)):
                if ev["type"] == "column":
                    store.save_finding(key, ev["finding"])


# ---------------------------------------------------------------- models
class LoginIn(BaseModel):
    username: str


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
def list_users() -> list[dict[str, str]]:
    return list(auth.users().values())


@app.post("/api/login")
def login(body: LoginIn) -> dict[str, Any]:
    user = auth.users().get(body.username)
    if not user:
        raise HTTPException(404, "Unknown user.")
    return {"token": auth.issue(user["username"]), "user": user}


@app.get("/api/me")
def me(user: dict = Depends(current_user)) -> dict[str, Any]:
    return user


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {"tags": TAGS, "roles": ROLES, "strategies": STRATEGIES, "max_rows": settings.MAX_ROWS,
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
def scan_stream(backend: str = "sqlite", token: str = Query(...)) -> StreamingResponse:
    user = auth.verify(token)
    if not user or user["role"] != "Admin":
        raise HTTPException(403, "Only Admins can run the scanner.")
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
    return _glass(breakglass.request, store, user, body.model_dump())


@app.post("/api/breakglass/{id}/decision")
def glass_decision(id: int, body: DecisionIn, user: dict = Depends(admin_user)) -> dict[str, Any]:
    return _glass(breakglass.decide, store, user, id, body.approve, body.note)


@app.post("/api/breakglass/{id}/revoke")
def glass_revoke(id: int, user: dict = Depends(admin_user)) -> dict[str, Any]:
    return _glass(breakglass.revoke, store, user, id)


@app.post("/api/breakglass/{id}/reveal")
def glass_reveal(id: int, user: dict = Depends(current_user)) -> dict[str, Any]:
    return _glass(breakglass.reveal, store, user, id)


@app.get("/api/risk/users")
def users_at_risk(user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    scores = risk.user_risk(store.audit(2000), list(auth.users().values()), time.time())
    return scores if user["role"] == "Admin" else [s for s in scores if s["username"] == user["username"]]


@app.get("/api/performance")
def performance(_: dict = Depends(current_user)) -> dict[str, Any]:
    return {"live": store.timings(), "load_test": report.load_test()}


@app.get("/api/report", response_class=HTMLResponse)
def compliance_report(backend: str = "sqlite", token: str = Query(...)) -> str:
    """Opened in its own tab, so the badge travels as a query token like the scan stream's."""
    user = auth.verify(token)
    if not user or user["role"] != "Admin":
        raise HTTPException(403, "Only Admins can export the compliance report.")
    b = _backend(backend)
    _ensure_scanned(backend)
    return report.html(user, b, store, integrity(backend, user))


@app.post("/api/demo/reset")
def reset_demo(user: dict = Depends(admin_user)) -> dict[str, Any]:
    store.reset_demo()
    for key, b in connectors.backends().items():
        if b.status()["online"]:
            with _scan_locks.setdefault(key, threading.Lock()):
                for ev in scanner.scan(b):
                    if ev["type"] == "column":
                        store.save_finding(key, ev["finding"])
    store.log(username=user["username"], role=user["role"], backend="sqlite", sql="(demo reset)", outcome="RESET")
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
