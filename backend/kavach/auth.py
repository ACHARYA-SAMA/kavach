"""Who is asking. The role always comes from the server's staff file (data/staff.csv), never from the client.

Two ways in, and no other:
- Admins sign in with a six-digit code from an authenticator app (RFC 6238 TOTP), set up once with a one-time setup code
  that someone with access to the server makes: `kavach enroll <username>`. Nobody enrolled means nobody gets in.
- Everyone else signs in with a temporary password an Admin made for them (it lasts 12 hours) and, each time, the code
  showing on an Admin's authenticator at that moment. So every sign-in that isn't an Admin's is approved by one."""
from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import secrets
import struct
import threading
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
TRIES, TRIES_ANYWHERE, TRIES_WINDOW_S = 5, 100, 300
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I/L: read out loud and typed by hand


@lru_cache(maxsize=1)
def users() -> dict[str, dict[str, str]]:
    with open(settings.USERS_CSV, newline="", encoding="utf-8") as f:
        return {r["username"]: {"username": r["username"], "display_name": r["display_name"].split(" (")[0],
                                "role": r["role"], "email": r["email"], "branch": r.get("branch") or ""} for r in csv.DictReader(f)}


# ---------------------------------------------------------------- session tokens
def _sign(payload: str) -> str:
    mac = hmac.new(settings.SECRET, payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def issue(username: str, how: str, until: float | None = None) -> str:
    """how is 'totp' (an Admin's authenticator) or 'pw-<n>' (temporary password number n). A session never outlives
    the password it was opened with."""
    exp = int(min(until or float("inf"), time.time() + settings.TOKEN_TTL_S))
    payload = f"{username}.{exp}.{how}"
    return f"{payload}.{_sign(payload)}"


def verify(token: str | None) -> dict[str, Any] | None:
    """The user, with 'via' saying how they signed in. The caller checks a password session is still live."""
    if not token:
        return None
    try:
        username, exp, how, sig = token.rsplit(".", 3)
        alive = int(exp) >= time.time()
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sign(f"{username}.{exp}.{how}")) or not alive:
        return None
    if how != "totp" and not (how.startswith("pw-") and how[3:].isdigit()):
        return None
    user = users().get(username)
    return {**user, "via": how} if user else None


def fingerprint(token: str) -> str:
    """What is kept of a session that was signed out: enough to refuse it, not enough to use it."""
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- one-time codes (RFC 6238)
def code_at(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The time step a code belongs to, allowing one step of clock drift either way."""
    step = int((now if now is not None else time.time()) // STEP_S)
    code = "".join(code.split())
    if not (code.isascii() and code.isdigit() and len(code) == 6):    # compare_digest raises on non-ASCII text
        return None
    return next((s for s in (step, step - 1, step + 1) if hmac.compare_digest(code_at(secret, s), code)), None)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def link(username: str, secret: str, issuer: str = ISSUER) -> str:
    """What the QR code holds. Authenticator apps show it as 'Kavach (username)'."""
    return f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&digits=6&period={STEP_S}"


def approval_secret(secret: str) -> str:
    """A second secret, made from an Admin's own, for the codes they read out to approve someone else's sign-in. Codes
    from the sign-in secret only ever sign the Admin in: a code read out to a Teller must not be one that would let the
    Teller sign in as the Admin. One-way, so the approval codes say nothing about the sign-in codes."""
    return base64.b32encode(hmac.new(base64.b32decode(secret), b"kavach/approvals/v1", hashlib.sha1).digest()).decode()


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


def _readable(n: int) -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(n))
    return "-".join(raw[i:i + 4] for i in range(0, n, 4))


def new_setup_code() -> str:
    return _readable(12)


def setup_digest(code: str) -> str:
    norm = "".join(code.upper().split()).replace("-", "")
    return hmac.new(settings.SECRET, f"setup|{norm}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- temporary passwords
def new_password() -> str:
    """Twelve characters from 31, about 59 bits: plenty for something that lasts 12 hours and needs an Admin's code too."""
    return _readable(12)


def password_digest(password: str, salt: bytes) -> bytes:
    norm = "".join(password.upper().split()).replace("-", "")
    return hashlib.scrypt(norm.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


# ---------------------------------------------------------------- slowing down guessing
# shortcut: counted per process; behind several workers, move this to the state store or a shared cache
_misses: dict[str, deque] = defaultdict(deque)
_misses_lock = threading.Lock()      # sign-in handlers run on a thread pool


def locked(username: str, where: str) -> bool:
    """Counted per address, so a stranger's wrong codes never lock the Admin out, with a ceiling over all addresses:
    100 guesses at a six-digit code in five minutes is about 1 chance in 3,000."""
    with _misses_lock:
        q, now = _misses.get(username) or deque(), time.time()
        while q and now - q[0][0] > TRIES_WINDOW_S:
            q.popleft()
        return len(q) >= TRIES_ANYWHERE or sum(w == where for _, w in q) >= TRIES


def missed(username: str, where: str) -> None:
    with _misses_lock:
        if len(_misses) > 5000:      # made-up usernames must not fill the memory
            for name in [n for n, q in list(_misses.items()) if not q or time.time() - q[-1][0] > TRIES_WINDOW_S]:
                _misses.pop(name, None)
        _misses[username].append((time.time(), where))


def forgive(username: str, where: str | None = None) -> None:
    """Forget the misses from one address, or from everywhere."""
    with _misses_lock:
        _misses[username] = deque(m for m in _misses.get(username, ()) if where and m[1] != where)
