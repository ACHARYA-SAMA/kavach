"""Break-glass: one field, of one record, for fifteen minutes, with a written reason and a second pair of eyes.

The grant never loosens a query. It opens a separate door that returns exactly one value, and every step (asked,
approved, denied, revealed, revoked) goes into the audit trail."""
from __future__ import annotations

import time
from typing import Any

from . import connectors, purposes
from .engine import _jsonable, effective_tag
from .store import Store

MINUTES = 15
MIN_REASON = 15
_NOT_ONE_VALUE = {"FREE_TEXT_PII"}


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _log(store: Store, user: dict, g: dict, outcome: str, text: str) -> int:
    where = f"{g['table']}.{g['column']} where {g['key_column']} = {g['key_value']}"
    return store.log(username=user["username"], role=user["role"], backend=g["backend"], sql=f"break-glass: {where}",
                     outcome=outcome, rows=int(outcome == "UNMASKED"), purpose=g.get("purpose"),
                     flags=[{"level": "warn", "code": f"GLASS_{outcome}", "message": text}], mode="break-glass")


def _get(store: Store, id: int) -> dict[str, Any]:
    found = store.glass(id=id)
    if not found:
        raise Refused(404, "No such request.")
    return found[0]


def request(store: Store, user: dict, g: dict[str, Any]) -> dict[str, Any]:
    if user["role"] != "Support":
        raise Refused(403, "Only Support staff can ask to unmask a field: Admins see it already and Analysts never need to.")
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
    matches = len(backend.lookup(g["table"], g["column"], g["key_column"], g["key_value"]))
    if matches != 1:
        raise Refused(400, "No record has that key." if not matches else
                      f"That key matches several records in {g['table']}. Use its own key: {', '.join(backend.keys(g['table']))}.")
    live = [r for r in store.glass(user["username"]) if r["status"] in ("pending", "approved")
            and all(r[k] == g[k] for k in ("backend", "table", "column", "key_column", "key_value"))]
    if live:
        raise Refused(409, f"You already have a {live[0]['status']} request for this field.")
    id = store.glass_add(**{**g, "reason": reason, "username": user["username"]})
    _log(store, user, g, "ASKED", reason)
    return _get(store, id)


def decide(store: Store, admin: dict, id: int, approve: bool, note: str) -> dict[str, Any]:
    g = _get(store, id)
    status = "approved" if approve else "denied"
    if not store.glass_decide(id, status, admin["username"], note.strip(), time.time() + MINUTES * 60 if approve else None):
        raise Refused(409, f"This request was already {g['status']}.")
    _log(store, admin, g, status.upper(), f"{status.capitalize()} for {g['username']}"
         + (f", {MINUTES} minutes" if approve else "") + (f": {note.strip()}" if note.strip() else ""))
    return _get(store, id)


def revoke(store: Store, admin: dict, id: int) -> dict[str, Any]:
    g = _get(store, id)
    if g["status"] != "approved" or not store.glass_decide(id, "revoked", admin["username"], "", None):
        raise Refused(409, f"This request is {g['status']}, so there is nothing to revoke.")
    _log(store, admin, g, "REVOKED", f"Taken back from {g['username']}")
    return _get(store, id)


def reveal(store: Store, user: dict, id: int) -> dict[str, Any]:
    g = _get(store, id)
    if g["username"] != user["username"]:
        raise Refused(403, "This grant belongs to someone else.")
    if not store.glass_used(id):
        raise Refused(403, f"This request is {_get(store, id)['status']}: nothing can be shown.")
    values = connectors.get(g["backend"]).lookup(g["table"], g["column"], g["key_column"], g["key_value"])
    if len(values) != 1:
        raise Refused(409, "The record changed since this was approved. Ask again.")
    audit_id = _log(store, user, g, "UNMASKED", f"Shown once more under request #{id}: {g['reason']}")
    return {"value": _jsonable(values[0]), "expires_at": g["expires_at"], "audit_id": audit_id}
