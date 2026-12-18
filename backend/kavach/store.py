"""Kavach's own state (never the bank's data): PII catalog, masking policy and audit trail."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any

from . import purposes, settings, trail
from .detectors import DETECTORS, FINANCIAL, FREE_TEXT, PII_HIGH, PII_MEDIUM, PSEUDO, QUASI, SEMANTIC, TAGS
from .masking import CLEAR, GENERALIZE, HASH, PARTIAL, REDACT, SCRUB, STRATEGIES

ROLES = ["Admin", "Support", "Analyst", "Teller", "Manager"]
COMPARED = ["Admin", "Support", "Analyst"]      # the three badges of the problem statement, side by side

DEFAULT_POLICY: dict[str, dict[str, str]] = {
    PII_HIGH: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": HASH, "Teller": PARTIAL, "Manager": PARTIAL},
    PII_MEDIUM: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": REDACT, "Teller": PARTIAL, "Manager": CLEAR},
    FINANCIAL: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": GENERALIZE, "Teller": PARTIAL, "Manager": CLEAR},
    QUASI: {"Admin": CLEAR, "Support": CLEAR, "Analyst": GENERALIZE, "Teller": CLEAR, "Manager": CLEAR},
    FREE_TEXT: {"Admin": CLEAR, "Support": SCRUB, "Analyst": REDACT, "Teller": REDACT, "Manager": SCRUB},
    PSEUDO: {"Admin": CLEAR, "Support": CLEAR, "Analyst": HASH, "Teller": CLEAR, "Manager": CLEAR},
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
  backend TEXT, tbl TEXT, col TEXT, sql_type TEXT, detector TEXT, tag TEXT, status TEXT,
  confidence REAL, evidence TEXT, overridden INTEGER DEFAULT 0, scanned_at REAL,
  PRIMARY KEY (backend, tbl, col));
CREATE TABLE IF NOT EXISTS policy (tag TEXT, role TEXT, strategy TEXT, PRIMARY KEY (tag, role));
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, username TEXT, role TEXT, backend TEXT, sql TEXT,
  outcome TEXT, rows INTEGER, masked_columns TEXT, flags TEXT, elapsed_ms REAL, mode TEXT, purpose TEXT,
  scrubbed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS breakglass (
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, backend TEXT, tbl TEXT, col TEXT, key_col TEXT, key_value TEXT,
  reason TEXT, purpose TEXT, status TEXT, requested_at REAL, decided_at REAL, decided_by TEXT, note TEXT,
  expires_at REAL, reveals INTEGER DEFAULT 0, key_digest TEXT, scrubbed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS totp (
  username TEXT PRIMARY KEY, secret BLOB, pending BLOB, via TEXT, pending_via TEXT, last_step INTEGER DEFAULT 0,
  enrolled_at REAL, approval_step INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS passwords (
  username TEXT PRIMARY KEY, digest BLOB, salt BLOB, gen INTEGER, expires_at REAL, issued_by TEXT, issued_at REAL);
CREATE TABLE IF NOT EXISTS setup_codes (digest TEXT PRIMARY KEY, username TEXT, expires_at REAL, issued_by TEXT);
CREATE TABLE IF NOT EXISTS signed_out (digest TEXT PRIMARY KEY, expires_at REAL);
CREATE TABLE IF NOT EXISTS assignments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, customer_id TEXT, ticket_id TEXT, assigned_by TEXT,
  assigned_at REAL);
"""
_ADDED = {"audit": ("purpose TEXT", "scrubbed INTEGER DEFAULT 0"),
          "breakglass": ("key_digest TEXT", "scrubbed INTEGER DEFAULT 0"), "totp": ("approval_step INTEGER DEFAULT 0",)}


class Store:
    def __init__(self, path: str | None = None):
        settings.STATE_DIR.mkdir(parents=True, exist_ok=True)
        path = path or str(settings.STATE_DIR / "kavach_state.db")
        self._db = sqlite3.connect(path, check_same_thread=False)
        if os.path.exists(path):
            os.chmod(path, 0o600)      # password hashes and the audit trail: not for other accounts on this machine
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(_SCHEMA)
            for table, cols in _ADDED.items():      # older state files: existing rows keep scrubbed = 0
                have = {r["name"] for r in self._db.execute(f"PRAGMA table_info({table})")}
                for col in cols:
                    if col.split()[0] not in have:
                        self._db.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
            for tag, roles in DEFAULT_POLICY.items():
                for role, strat in roles.items():
                    self._db.execute("INSERT OR IGNORE INTO policy VALUES (?,?,?)", (tag, role, strat))
            self._db.commit()

    # ------------------------------------------------------------ policy
    def policy(self) -> dict[str, dict[str, str]]:
        with self._lock:
            rows = self._db.execute("SELECT tag, role, strategy FROM policy").fetchall()
        out: dict[str, dict[str, str]] = {t: {} for t in TAGS}
        for r in rows:
            out.setdefault(r["tag"], {})[r["role"]] = r["strategy"]
        return out

    def set_policy(self, tag: str, role: str, strategy: str) -> None:
        if tag not in TAGS or role not in ROLES or strategy not in STRATEGIES:
            raise ValueError("unknown tag, role or strategy")
        if strategy == "SCRUB" and tag != FREE_TEXT:
            raise ValueError("SCRUB applies to free-text columns only")
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO policy VALUES (?,?,?)", (tag, role, strategy))
            self._db.commit()

    def reset_policy(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM policy")
            for tag, roles in DEFAULT_POLICY.items():
                for role, strat in roles.items():
                    self._db.execute("INSERT INTO policy VALUES (?,?,?)", (tag, role, strat))
            self._db.commit()

    # ------------------------------------------------------------ catalog
    def save_finding(self, backend: str, f: dict[str, Any]) -> None:
        with self._lock:
            row = self._db.execute("SELECT overridden FROM catalog WHERE backend=? AND tbl=? AND col=?",
                                   (backend, f["table"], f["column"])).fetchone()
            if row and row["overridden"]:
                self._db.execute("UPDATE catalog SET evidence=?, confidence=?, scanned_at=? "
                                 "WHERE backend=? AND tbl=? AND col=?",
                                 (json.dumps(f["evidence"]), f["confidence"], time.time(),
                                  backend, f["table"], f["column"]))
            else:
                self._db.execute(
                    "INSERT OR REPLACE INTO catalog VALUES (?,?,?,?,?,?,?,?,?,0,?)",
                    (backend, f["table"], f["column"], f["sql_type"], f["detector"], f["tag"], f["status"],
                     f["confidence"], json.dumps(f["evidence"]), time.time()))
            self._db.commit()

    def override(self, backend: str, table: str, column: str, tag: str, detector: str | None) -> None:
        if tag and tag not in TAGS or detector and detector not in {*DETECTORS, *SEMANTIC}:
            raise ValueError("unknown tag or detector")
        with self._lock:
            cur = self._db.execute(
                "UPDATE catalog SET tag=?, detector=COALESCE(?, detector), status=?, overridden=1 "
                "WHERE backend=? AND lower(tbl)=lower(?) AND lower(col)=lower(?)",
                (tag, detector, "TAGGED" if tag else "CLEAR", backend, table, column))
            self._db.commit()
            if cur.rowcount == 0:
                raise KeyError("column not in catalog")

    def catalog(self, backend: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM catalog WHERE backend=? ORDER BY tbl, rowid",
                                    (backend,)).fetchall()
        return [{"table": r["tbl"], "column": r["col"], "sql_type": r["sql_type"], "detector": r["detector"],
                 "tag": r["tag"], "status": r["status"], "confidence": r["confidence"],
                 "evidence": json.loads(r["evidence"] or "{}"), "overridden": bool(r["overridden"]),
                 "scanned_at": r["scanned_at"]} for r in rows]

    def catalog_index(self, backend: str) -> dict[tuple[str, str], dict[str, Any]]:
        return {(c["table"].lower(), c["column"].lower()): c for c in self.catalog(backend)}

    def has_catalog(self, backend: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM catalog WHERE backend=? LIMIT 1", (backend,)).fetchone() is not None

    # ------------------------------------------------------------ audit
    def log(self, **e: Any) -> int:
        """sql is the question as asked: only its shape is kept. event is a fixed description for anything else.
        Leave both out for a question that was refused before it could be read."""
        text = e["event"] if e.get("event") else trail.statement(e.get("sql"), e["backend"])
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO audit (ts, username, role, backend, sql, outcome, rows, masked_columns, flags, "
                "elapsed_ms, mode, purpose, scrubbed) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)",
                (time.time(), e["username"], e["role"], e["backend"], text, e["outcome"], e.get("rows", 0),
                 json.dumps(e.get("masked_columns", [])), json.dumps(trail.flags(e.get("flags", []))),
                 e.get("elapsed_ms", 0), e.get("mode", "query"),
                 e.get("purpose") if e.get("purpose") in purposes.PURPOSES else None))
            self._db.commit()
            return int(cur.lastrowid)

    def audit(self, limit: int = 200, username: str | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM audit", []
        if username:
            q += " WHERE username=?"
            args.append(username)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._db.execute(q, args).fetchall()
        out = [{**dict(r), "masked_columns": json.loads(r["masked_columns"]), "flags": json.loads(r["flags"])}
               for r in rows]
        return [e if e["scrubbed"] else trail.older(e) for e in out]

    def lookups(self, username: str, since: float) -> int:
        """How many queries looked someone up by a personal value."""
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM audit WHERE username=? AND ts>? AND flags LIKE '%\"PII_LOOKUP\"%'",
                                    (username, since)).fetchone()[0]

    def timings(self, last: int = 2000) -> dict[str, dict[str, Any]]:
        """Measured time per answered query, by database."""
        with self._lock:
            rows = self._db.execute("SELECT backend, elapsed_ms FROM audit WHERE outcome='OK' ORDER BY id DESC LIMIT ?",
                                    (last,)).fetchall()
        by: dict[str, list[float]] = {}
        for r in rows:
            by.setdefault(r["backend"], []).append(r["elapsed_ms"])
        return {b: {"queries": len(v), "p50": sorted(v)[len(v) // 2], "p95": sorted(v)[int(len(v) * 0.95)]}
                for b, v in by.items()}

    def start_over(self) -> None:
        """Default rules, the scanner's own tags, an empty audit trail, no grants. For tests: there is no button for it."""
        self.reset_policy()
        with self._lock:
            for table in ("audit", "breakglass"):
                self._db.execute(f"DELETE FROM {table}")  # nosec B608  # table name from a fixed tuple
            self._db.execute("DELETE FROM sqlite_sequence")
            self._db.execute("DELETE FROM catalog WHERE overridden=1")
            self._db.commit()

    # ------------------------------------------------------------ break-glass
    def glass_add(self, **g: Any) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO breakglass (username, backend, tbl, col, key_col, key_value, reason, purpose, status, "
                "requested_at, key_digest, scrubbed) VALUES (?,?,?,?,?,?,?,?,'pending',?,?,1)",
                (g["username"], g["backend"], g["table"], g["column"], g["key_column"], g["key_value"], g["reason"],
                 g["purpose"], time.time(), trail.digest(g["key_value"])))
            self._db.commit()
            return int(cur.lastrowid)

    def glass(self, username: str | None = None, id: int | None = None) -> list[dict[str, Any]]:
        """A record key is kept only while its request can still be used. Older rows hide their key and reason."""
        q, args = "SELECT * FROM breakglass WHERE 1=1", []
        for col, v in (("username", username), ("id", id)):
            if v is not None:
                q += f" AND {col}=?"
                args.append(v)
        with self._lock:
            self._db.execute("UPDATE breakglass SET key_value=NULL WHERE status='approved' AND expires_at<=? "
                             "AND scrubbed=1", (time.time(),))
            self._db.commit()
            rows = [dict(r) for r in self._db.execute(q + " ORDER BY id DESC LIMIT 200", args)]
        for r in rows:
            r["table"], r["column"], r["key_column"] = r.pop("tbl"), r.pop("col"), r.pop("key_col")
            if r["status"] == "approved" and r["expires_at"] <= time.time():
                r["status"] = "expired"
            if not r["scrubbed"]:
                r["key_digest"] = r["key_digest"] or trail.digest(r["key_value"])
                r["reason"] = "[older request: reason withheld until it is cleaned]"
                r["note"] = "[withheld]" if r["note"] else r["note"]
                if r["status"] not in ("pending", "approved"):
                    r["key_value"] = None
        return rows

    def glass_key(self, id: int) -> str | None:
        """The record key of a request that can still be used, for the lookup only: never listed or exported."""
        with self._lock:
            row = self._db.execute("SELECT key_value FROM breakglass WHERE id=? AND (status='pending' OR "
                                   "status='approved' AND expires_at>?)", (id, time.time())).fetchone()
        return row["key_value"] if row else None

    def glass_decide(self, id: int, status: str, by: str, note: str, expires_at: float | None) -> bool:
        """Only a pending request can be decided, once; only a live grant can be revoked."""
        was = "approved" if status == "revoked" else "pending"
        with self._lock:
            cur = self._db.execute(
                "UPDATE breakglass SET status=?, decided_by=?, note=?, decided_at=?, expires_at=?, "
                "key_value=CASE WHEN ?='approved' THEN key_value END WHERE id=? AND status=?",
                (status, by, note, time.time(), expires_at, status, id, was))
            self._db.commit()
            return cur.rowcount == 1

    def glass_used(self, id: int) -> bool:
        """Count a reveal, only while the grant is live."""
        with self._lock:
            cur = self._db.execute("UPDATE breakglass SET reveals=reveals+1 WHERE id=? AND status='approved' AND expires_at>?",
                                   (id, time.time()))
            self._db.commit()
            return cur.rowcount == 1

    def audit_stats(self) -> dict[str, Any]:
        with self._lock:
            by_role = self._db.execute(
                "SELECT role, outcome, COUNT(*) n FROM audit GROUP BY role, outcome").fetchall()
            total = self._db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
        return {"total": total, "by_role": [dict(r) for r in by_role]}

    # ------------------------------------------------------------ rows written before scrubbing
    def older_rows(self) -> dict[str, int]:
        with self._lock:
            return {t: self._db.execute(f"SELECT COUNT(*) FROM {t} WHERE scrubbed=0").fetchone()[0]  # nosec B608  # table name from a fixed tuple
                    for t in ("audit", "breakglass")}

    def clean_older(self, scrub) -> dict[str, int]:
        """Rewrite older rows the way new ones are written. Every entry stays; only values inside it go.
        scrub(text) masks identifiers in free text."""
        with self._lock:
            audit = [dict(r) for r in self._db.execute("SELECT * FROM audit WHERE scrubbed=0")]
            glass = [dict(r) for r in self._db.execute("SELECT * FROM breakglass WHERE scrubbed=0")]
        for e in audit:
            safe = trail.older({**e, "flags": json.loads(e["flags"] or "[]")})
            with self._lock:
                self._db.execute("UPDATE audit SET sql=?, flags=?, purpose=?, scrubbed=1 WHERE id=?",
                                 (safe["sql"], json.dumps(safe["flags"]), safe["purpose"], e["id"]))
        for g in glass:
            live = g["status"] == "pending" or g["status"] == "approved" and (g["expires_at"] or 0) > time.time()
            reason, note = scrub(g["reason"] or ""), scrub(g["note"] or "")       # outside the lock: scrub reads the store
            with self._lock:
                self._db.execute("UPDATE breakglass SET reason=?, note=?, key_digest=?, key_value=?, scrubbed=1 "
                                 "WHERE id=?", (reason, note, trail.digest(g["key_value"]),
                                                g["key_value"] if live else None, g["id"]))
        with self._lock:
            self._db.commit()
        return {"audit": len(audit), "breakglass": len(glass)}

    # ------------------------------------------------------------ authenticator sign-in
    def totp(self, username: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM totp WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    def totp_pending(self, username: str, sealed: bytes, via: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO totp (username, pending, pending_via) VALUES (?,?,?) ON CONFLICT(username) "
                             "DO UPDATE SET pending=excluded.pending, pending_via=excluded.pending_via", (username, sealed, via))
            self._db.commit()

    def totp_activate(self, username: str, step: int) -> None:
        with self._lock:
            self._db.execute("UPDATE totp SET secret=pending, via=pending_via, pending=NULL, pending_via=NULL, "
                             "last_step=?, enrolled_at=? WHERE username=?", (step, time.time(), username))
            self._db.commit()

    def totp_step(self, username: str, step: int) -> bool:
        """Use a code's time step once: a code that was already accepted can't sign anyone in again."""
        with self._lock:
            cur = self._db.execute("UPDATE totp SET last_step=? WHERE username=? AND last_step<?", (step, username, step))
            self._db.commit()
            return cur.rowcount == 1

    def approval_step(self, username: str, step: int) -> bool:
        """An Admin's code approves one sign-in by someone else, once. Their own sign-ins count separately."""
        with self._lock:
            cur = self._db.execute("UPDATE totp SET approval_step=? WHERE username=? AND approval_step<?", (step, username, step))
            self._db.commit()
            return cur.rowcount == 1

    def enrolled(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM totp WHERE secret IS NOT NULL AND via='invite'").fetchone()[0]

    def setup_code_add(self, digest: str, username: str, expires_at: float, by: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM setup_codes WHERE username=? OR expires_at<?", (username, time.time()))
            self._db.execute("INSERT INTO setup_codes VALUES (?,?,?,?)", (digest, username, expires_at, by))
            self._db.commit()

    def setup_code_ok(self, digest: str, username: str, use: bool = False) -> bool:
        with self._lock:
            ok = self._db.execute("SELECT 1 FROM setup_codes WHERE digest=? AND username=? AND expires_at>?",
                                  (digest, username, time.time())).fetchone() is not None
            if ok and use:
                self._db.execute("DELETE FROM setup_codes WHERE digest=?", (digest,))
                self._db.commit()
            return ok

    # ------------------------------------------------------------ sessions ended early
    def end_session(self, digest: str, expires_at: float) -> None:
        with self._lock:
            self._db.execute("DELETE FROM signed_out WHERE expires_at<?", (time.time(),))
            self._db.execute("INSERT OR IGNORE INTO signed_out VALUES (?,?)", (digest, expires_at))
            self._db.commit()

    def session_ended(self, digest: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM signed_out WHERE digest=?", (digest,)).fetchone() is not None

    # ------------------------------------------------------------ customer assignments
    def assign(self, username: str, customer_id: str | None, ticket_id: str | None, by: str) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO assignments (username, customer_id, ticket_id, assigned_by, assigned_at) "
                                   "VALUES (?,?,?,?,?)", (username, customer_id, ticket_id, by, time.time()))
            self._db.commit()
            return int(cur.lastrowid)

    def unassign(self, id: int) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM assignments WHERE id=?", (id,))
            self._db.commit()
            return cur.rowcount == 1

    def assignments(self, username: str | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM assignments", []
        if username is not None:
            q, args = q + " WHERE username=?", [username]
        with self._lock:
            return [dict(r) for r in self._db.execute(q + " ORDER BY id", args)]

    # ------------------------------------------------------------ temporary passwords
    def password_set(self, username: str, digest: bytes, salt: bytes, gen: int, expires_at: float, by: str) -> None:
        """A new password replaces the old one, and with it every session the old one opened."""
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO passwords VALUES (?,?,?,?,?,?,?)",
                             (username, digest, salt, gen, expires_at, by, time.time()))
            self._db.commit()

    def password(self, username: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM passwords WHERE username=? AND expires_at>?", (username, time.time())).fetchone()
        return dict(row) if row else None

    def password_live(self, username: str, gen: int) -> bool:
        row = self.password(username)
        return bool(row) and row["gen"] == gen

    def password_drop(self, username: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM passwords WHERE username=?", (username,))
            self._db.commit()
            return cur.rowcount == 1

    def passwords(self) -> list[dict[str, Any]]:
        """Who has a temporary password and until when. Never the password: only a salted hash of it is kept."""
        with self._lock:
            rows = self._db.execute("SELECT username, expires_at, issued_by, issued_at FROM passwords WHERE expires_at>? "
                                    "ORDER BY username", (time.time(),)).fetchall()
        return [dict(r) for r in rows]
