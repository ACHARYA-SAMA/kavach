"""Runtime configuration. Every value can be overridden with an environment variable."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(os.environ.get("KAVACH_ROOT", Path(__file__).resolve().parents[2]))
DATA_DIR = Path(os.environ.get("KAVACH_DATA_DIR", ROOT / "data"))
STATE_DIR = Path(os.environ.get("KAVACH_STATE_DIR", ROOT / "backend" / "state"))
STATIC_DIR = Path(os.environ.get("KAVACH_STATIC_DIR", ROOT / "frontend" / "dist"))
# who works here: one Admin who signs in with an authenticator, and the desks that get temporary passwords from them
USERS_CSV = Path(os.environ.get("KAVACH_USERS_CSV", DATA_DIR / "staff.csv"))

SQLITE_PATH = Path(os.environ.get("KAVACH_SQLITE_PATH", DATA_DIR / "saffron_bank.db"))
BACKEND_URLS = {
    "sqlite": f"sqlite:///file:{SQLITE_PATH}?mode=ro&uri=true",
    "postgres": os.environ.get(
        "KAVACH_PG_URL", "postgresql+psycopg://saffron:saffron_local_only@127.0.0.1:55432/saffron_bank"),
    "mysql": os.environ.get(
        "KAVACH_MYSQL_URL", "mysql+pymysql://saffron:saffron_local_only@127.0.0.1:53306/saffron_bank?charset=utf8mb4"),
}
ENABLED_BACKENDS = [b for b in os.environ.get("KAVACH_BACKENDS", "sqlite,postgres,mysql").split(",") if b]

MAX_ROWS = int(os.environ.get("KAVACH_MAX_ROWS", "500"))
STATEMENT_TIMEOUT_MS = int(os.environ.get("KAVACH_STATEMENT_TIMEOUT_MS", "8000"))
SAMPLE_ROWS = int(os.environ.get("KAVACH_SAMPLE_ROWS", "600"))
TOKEN_TTL_S = 12 * 3600
TEMP_PASSWORD_HOURS = 12


def _load_secret() -> bytes:
    env = os.environ.get("KAVACH_SECRET")
    if env:
        # it signs every session: with a secret anyone can read or guess, anyone can make themselves the Admin
        if env.startswith("change-me") or len(env) < 16:
            raise SystemExit("KAVACH_SECRET must be your own random string of 16 characters or more. "
                             "Make one with: openssl rand -hex 32")
        return env.encode()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = STATE_DIR / "secret.key"
    if not path.exists():
        part = path.with_suffix(".part")     # written whole, then renamed: a crash can't leave an empty key behind
        part.touch(mode=0o600)
        part.write_text(secrets.token_hex(32))
        part.replace(path)
    key = path.read_text().strip()
    if len(key) < 16:
        raise SystemExit(f"{path} is empty or too short. Delete it to make a new one (everyone signs in again).")
    return key.encode()


SECRET = _load_secret()
