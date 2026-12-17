"""Demo identity: the nine sample users from users.csv. The role always comes from the server-side user
record, never from the client, so switching role means signing in as a different user."""
from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import time
from functools import lru_cache
from typing import Any

from . import settings


@lru_cache(maxsize=1)
def users() -> dict[str, dict[str, str]]:
    with open(settings.USERS_CSV, newline="", encoding="utf-8") as f:
        return {r["username"]: {"username": r["username"], "display_name": r["display_name"].split(" (")[0],
                                "role": r["role"], "email": r["email"]} for r in csv.DictReader(f)}


def _sign(payload: str) -> str:
    mac = hmac.new(settings.SECRET, payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def issue(username: str) -> str:
    payload = f"{username}.{int(time.time()) + settings.TOKEN_TTL_S}"
    return f"{payload}.{_sign(payload)}"


def verify(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    try:
        username, exp, sig = token.rsplit(".", 2)
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sign(f"{username}.{exp}")) or int(exp) < time.time():
        return None
    return users().get(username)
