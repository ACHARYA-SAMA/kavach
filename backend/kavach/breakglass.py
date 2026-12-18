"""Break-glass: one field, of one record, for fifteen minutes, with a written reason and a second pair of eyes.

The grant never loosens a query. It opens a separate door that returns exactly one value, and every step (asked,
approved, denied, revealed, revoked) goes into the audit trail. The trail names the field and a keyed fingerprint of
the record, never the key itself; reasons and notes are kept with every identifier in them redacted, and the record key
is dropped once the request can no longer be used. Support can only ask about assigned customers."""
from __future__ import annotations

import re
import time
from typing import Any

from . import auth, connectors, purposes
from .engine import MaskingEngine, _jsonable, effective_tag
from .lineage import QueryRejected
from .store import Store

MINUTES = 15
MIN_REASON = 15
ASKERS = {"Support", "Teller", "Manager"}
_NOT_ONE_VALUE = {"FREE_TEXT_PII"}


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _log(store: Store, user: dict, g: dict, outcome: str) -> int:
    return store.log(username=user["username"], role=user["role"], backend=g["backend"],
                     event=f"break-glass: {g['table']}.{g['column']} of record {g['key_digest']}",
                     outcome=outcome, rows=int(outcome == "UNMASKED"), purpose=g.get("purpose"),
                     flags=[{"level": "warn", "code": f"GLASS_{outcome}"}], mode="break-glass")


def _assigned(engine: MaskingEngine, user: dict, backend: connectors.Backend, g: dict, key: str) -> int | None:
    """How many assigned rows have this key; None when the user isn't limited to assigned customers."""
    scope = engine.scope(user, backend, engine.store.catalog_index(backend.key))
    if scope is None:
        return None
    try:
        return scope.holds(lambda sql: backend.run(sql, 1), g["table"], g["key_column"], key)
    except QueryRejected as e:
        raise Refused(403, e.message) from e


def _get(store: Store, id: int) -> dict[str, Any]:
    found = store.glass(id=id)
    if not found:
        raise Refused(404, "No such request.")
    return found[0]


def may_decide(user: dict, username: str) -> bool:
    """An Admin decides every request. A branch Manager decides only for Tellers of the same branch, never for themselves."""
    who = auth.users().get(username)
    return user["role"] == "Admin" or bool(user["role"] == "Manager" and user["branch"] and who
                                           and who["role"] == "Teller" and who["branch"] == user["branch"])


def _decider(user: dict, g: dict) -> None:
    if not may_decide(user, g["username"]):
        raise Refused(403, "Only an Admin, or the Manager of that Teller's branch, can decide this.")


def request(engine: MaskingEngine, user: dict, g: dict[str, Any]) -> dict[str, Any]:
    store = engine.store
    if user["role"] not in ASKERS:
        raise Refused(403, "Only Support and branch staff can ask to unmask a field: Admins see it already and Analysts never need to.")
    reason = " ".join(g["reason"].split())
    if len(reason) < MIN_REASON:
        raise Refused(400, f"Write the reason in at least {MIN_REASON} characters: an Admin and an auditor will read it.")
    try:
        g["purpose"] = purposes.resolve(user["role"], g.get("purpose")).key
    except ValueError as e:
        raise Refused(400, str(e)) from e
    backend = connectors.get(g["backend"])
    catalog = store.catalog_index(g["backend"])
    entry = catalog.get((g["table"].lower(), g["column"].lower()))
    if entry is None:
        raise Refused(404, "That column isn't in the catalog.")
    tag = effective_tag(entry, user["role"])
    if not tag or store.policy()[tag][user["role"]] == "CLEAR":
        raise Refused(400, "That field isn't masked for you.")
    if tag in _NOT_ONE_VALUE:
        raise Refused(400, "Free text can mention other people, so it can't be unmasked as one field.")
    g["table"], g["column"] = entry["table"], entry["column"]
    allowed = {k.lower() for k in backend.keys(g["table"])} | {
        c for (t, c), e in catalog.items() if t == g["table"].lower() and e["detector"] == "CUSTOMER_ID"}
    key_entry = catalog.get((g["table"].lower(), g["key_column"].lower()))
    if g["key_column"].lower() not in allowed or key_entry is None:
        raise Refused(400, f"Point at the record by its key: {', '.join(sorted(allowed))}.")
    key_tag = effective_tag(key_entry, user["role"])
    if key_tag and store.policy()[key_tag][user["role"]] != "CLEAR":
        raise Refused(400, "That key is itself masked for you. Use one you can see.")
    g["key_column"] = key_entry["column"]
    if _assigned(engine, user, backend, g, g["key_value"]) == 0:      # before any lookup, so it can't probe others
        raise Refused(403, "No customer assigned to you has that key.")
    matches = len(backend.lookup(g["table"], g["column"], g["key_column"], g["key_value"]))
    if matches != 1:
        raise Refused(400, "No record has that key." if not matches else
                      f"That key matches several records in {g['table']}. Use its own key: {', '.join(backend.keys(g['table']))}.")
    live = [r for r in store.glass(user["username"]) if r["status"] in ("pending", "approved")
            and all(r[k] == g[k] for k in ("backend", "table", "column", "key_column", "key_value"))]
    if live:
        raise Refused(409, f"You already have a {live[0]['status']} request for this field.")
    # people copy the key into the reason, and only its fingerprint is kept
    reason = re.sub(re.escape(g["key_value"]), "[record]", reason, flags=re.I) if g["key_value"].strip() else reason
    id = store.glass_add(**{**g, "reason": engine.clean(reason, backend), "username": user["username"]})
    _log(store, user, _get(store, id), "ASKED")
    return _get(store, id)


def decide(engine: MaskingEngine, admin: dict, id: int, approve: bool, note: str) -> dict[str, Any]:
    store = engine.store
    g = _get(store, id)
    _decider(admin, g)
    status = "approved" if approve else "denied"
    key = store.glass_key(id)
    note = re.sub(re.escape(key), "[record]", " ".join(note.split()), flags=re.I) if key else note
    note = engine.clean(note, connectors.get(g["backend"])) if note.strip() else ""
    if not store.glass_decide(id, status, admin["username"], note, time.time() + MINUTES * 60 if approve else None):
        raise Refused(409, f"This request was already {g['status']}.")
    _log(store, admin, g, status.upper())
    return _get(store, id)


def revoke(engine: MaskingEngine, admin: dict, id: int) -> dict[str, Any]:
    store = engine.store
    g = _get(store, id)
    _decider(admin, g)
    if g["status"] != "approved" or not store.glass_decide(id, "revoked", admin["username"], "", None):
        raise Refused(409, f"This request is {g['status']}, so there is nothing to revoke.")
    _log(store, admin, g, "REVOKED")
    return _get(store, id)


def reveal(engine: MaskingEngine, user: dict, id: int) -> dict[str, Any]:
    store = engine.store
    g = _get(store, id)
    if g["username"] != user["username"]:
        raise Refused(403, "This grant belongs to someone else.")
    key = store.glass_key(id)
    backend = connectors.get(g["backend"])
    if key is not None and _assigned(engine, user, backend, g, key) == 0:
        raise Refused(403, "That customer is no longer assigned to you, so the grant can't be used.")
    if key is None or not store.glass_used(id):
        raise Refused(403, f"This request is {_get(store, id)['status']}: nothing can be shown.")
    values = backend.lookup(g["table"], g["column"], g["key_column"], key)
    if len(values) != 1:
        raise Refused(409, "The record changed since this was approved. Ask again.")
    audit_id = _log(store, user, g, "UNMASKED")
    return {"value": _jsonable(values[0]), "expires_at": g["expires_at"], "audit_id": audit_id}
