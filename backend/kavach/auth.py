"""Who is asking. The role always comes from the server-side user record (users.csv), never from the client.

Two ways in. Demo mode (KAVACH_DEMO=1, synthetic data on a laptop) lets anyone wear any of the nine sample badges by
name. Outside demo mode the only way in is a six-digit code from an authenticator app (RFC 6238 TOTP), set up with a
one-time setup code an operator issues: `kavach enroll <username>`. Nobody enrolled means nobody gets in."""
from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import secrets
import struct
import time
from collections import defaultdict, deque
from functools import lru_cache
from typing import Any
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from . import settings

ISSUER = "Kavach"
STEP_S = 30
SETUP_MINUTES = 15
TRIES, TRIES_WINDOW_S = 5, 300


@lru_cache(maxsize=1)
def users() -> dict[str, dict[str, str]]:
    with open(settings.USERS_CSV, newline="", encoding="utf-8") as f:
        return {r["username"]: {"username": r["username"], "display_name": r["display_name"].split(" (")[0],
                                "role": r["role"], "email": r["email"]} for r in csv.DictReader(f)}


# ---------------------------------------------------------------- session tokens
def _sign(payload: str) -> str:
    mac = hmac.new(settings.SECRET, payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def issue(username: str, how: str) -> str:
    """how is 'demo' or 'totp'. A demo token stops working the moment the server leaves demo mode."""
    payload = f"{username}.{int(time.time()) + settings.TOKEN_TTL_S}.{how}"
    return f"{payload}.{_sign(payload)}"


def verify(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    try:
        username, exp, how, sig = token.rsplit(".", 3)
        alive = int(exp) >= time.time()
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sign(f"{username}.{exp}.{how}")) or not alive:
        return None
    if how != "totp" and not (how == "demo" and settings.DEMO):
        return None
    return users().get(username)


# ---------------------------------------------------------------- one-time codes (RFC 6238)
def code_at(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The time step a code belongs to, allowing one step of clock drift either way."""
    step = int((now if now is not None else time.time()) // STEP_S)
    code = "".join(code.split())
    return next((s for s in (step, step - 1, step + 1) if hmac.compare_digest(code_at(secret, s), code)), None)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def link(username: str, secret: str) -> str:
    """What the QR code holds. Authenticator apps show it as 'Kavach (username)'."""
    return f"otpauth://totp/{quote(ISSUER)}:{quote(username)}?secret={secret}&issuer={quote(ISSUER)}&digits=6&period={STEP_S}"


def _vault() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"kavach/totp/v1|" + settings.SECRET).digest()))


def seal(secret: str) -> bytes:
    """Authenticator secrets are stored encrypted with a key derived from KAVACH_SECRET."""
    return _vault().encrypt(secret.encode())


def unseal(blob: bytes | None) -> str | None:
    try:
        return _vault().decrypt(blob).decode() if blob else None
    except InvalidToken:
        return None


def new_setup_code() -> str:
    raw = base64.b32encode(secrets.token_bytes(10)).decode()[:12]
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def setup_digest(code: str) -> str:
    norm = "".join(code.upper().split()).replace("-", "")
    return hmac.new(settings.SECRET, f"setup|{norm}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- slowing down guessing
# shortcut: counted per process; behind several workers, move this to the state store or a shared cache
_misses: dict[str, deque] = defaultdict(deque)


def locked(username: str) -> bool:
    q, now = _misses[username], time.time()
    while q and now - q[0] > TRIES_WINDOW_S:
        q.popleft()
    return len(q) >= TRIES


def missed(username: str) -> None:
    _misses[username].append(time.time())


def forgive(username: str) -> None:
    _misses.pop(username, None)
