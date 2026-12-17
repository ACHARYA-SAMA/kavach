"""Kavach's own state (never the bank's data): PII catalog, masking policy and audit trail."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from . import settings
from .detectors import FINANCIAL, FREE_TEXT, PII_HIGH, PII_MEDIUM, PSEUDO, QUASI, TAGS
from .masking import CLEAR, GENERALIZE, HASH, PARTIAL, REDACT, SCRUB, STRATEGIES

ROLES = ["Admin", "Support", "Analyst"]

DEFAULT_POLICY: dict[str, dict[str, str]] = {
    PII_HIGH: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": HASH},
    PII_MEDIUM: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": REDACT},
    FINANCIAL: {"Admin": CLEAR, "Support": PARTIAL, "Analyst": GENERALIZE},
    QUASI: {"Admin": CLEAR, "Support": CLEAR, "Analyst": GENERALIZE},
    FREE_TEXT: {"Admin": CLEAR, "Support": SCRUB, "Analyst": REDACT},
    PSEUDO: {"Admin": CLEAR, "Support": CLEAR, "Analyst": HASH},
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
  backend TEXT, tbl TEXT, col TEXT, sql_type TEXT, detector TEXT, tag TEXT, status TEXT,
  confidence REAL, evidence TEXT, overridden INTEGER DEFAULT 0, scanned_at REAL,
  PRIMARY KEY (backend, tbl, col));
CREATE TABLE IF NOT EXISTS policy (tag TEXT, role TEXT, strategy TEXT, PRIMARY KEY (tag, role));
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, username TEXT, role TEXT, backend TEXT, sql TEXT,
  outcome TEXT, rows INTEGER, masked_columns TEXT, flags TEXT, elapsed_ms REAL, mode TEXT, purpose TEXT);
CREATE TABLE IF NOT EXISTS breakglass (
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, backend TEXT, tbl TEXT, col TEXT, key_col TEXT, key_value TEXT,
  reason TEXT, purpose TEXT, status TEXT, requested_at REAL, decided_at REAL, decided_by TEXT, note TEXT,
  expires_at REAL, reveals INTEGER DEFAULT 0);
"""


class Store:
    def __init__(self, path: str | None = None):
        settings.STATE_DIR.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path or str(settings.STATE_DIR / "kavach_state.db"), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(_SCHEMA)
            if "purpose" not in {r["name"] for r in self._db.execute("PRAGMA table_info(audit)")}:
                self._db.execute("ALTER TABLE audit ADD COLUMN purpose TEXT")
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
        if tag and tag not in TAGS:
            raise ValueError("unknown tag")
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
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO audit (ts, username, role, backend, sql, outcome, rows, masked_columns, flags, "
                "elapsed_ms, mode, purpose) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), e["username"], e["role"], e["backend"], e["sql"], e["outcome"], e.get("rows", 0),
                 json.dumps(e.get("masked_columns", [])), json.dumps(e.get("flags", [])), e.get("elapsed_ms", 0),
                 e.get("mode", "query"), e.get("purpose")))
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
        return [{**dict(r), "masked_columns": json.loads(r["masked_columns"]), "flags": json.loads(r["flags"])}
                for r in rows]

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

    def reset_demo(self) -> None:
        """Back to the first minute of the demo: default rules, scanner's own tags, empty diary, no grants."""
        self.reset_policy()
        with self._lock:
            for table in ("audit", "breakglass"):
                self._db.execute(f"DELETE FROM {table}")
            self._db.execute("DELETE FROM sqlite_sequence")
            self._db.execute("DELETE FROM catalog WHERE overridden=1")
            self._db.commit()

    # ------------------------------------------------------------ break-glass
    def glass_add(self, **g: Any) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO breakglass (username, backend, tbl, col, key_col, key_value, reason, purpose, status, "
                "requested_at) VALUES (?,?,?,?,?,?,?,?,'pending',?)",
                (g["username"], g["backend"], g["table"], g["column"], g["key_column"], g["key_value"], g["reason"],
                 g["purpose"], time.time()))
            self._db.commit()
            return int(cur.lastrowid)

    def glass(self, username: str | None = None, id: int | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM breakglass WHERE 1=1", []
        for col, v in (("username", username), ("id", id)):
            if v is not None:
                q += f" AND {col}=?"
                args.append(v)
        with self._lock:
            rows = [dict(r) for r in self._db.execute(q + " ORDER BY id DESC LIMIT 200", args)]
        for r in rows:
            r["table"], r["column"], r["key_column"] = r.pop("tbl"), r.pop("col"), r.pop("key_col")
            if r["status"] == "approved" and r["expires_at"] <= time.time():
                r["status"] = "expired"
        return rows

    def glass_decide(self, id: int, status: str, by: str, note: str, expires_at: float | None) -> bool:
        """Only a pending request can be decided, once; only a live grant can be revoked."""
        was = "approved" if status == "revoked" else "pending"
        with self._lock:
            cur = self._db.execute(
                "UPDATE breakglass SET status=?, decided_by=?, note=?, decided_at=?, expires_at=? WHERE id=? AND status=?",
                (status, by, note, time.time(), expires_at, id, was))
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
