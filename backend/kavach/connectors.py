"""Database-agnostic access layer. Every connection is opened read-only at the database level, so even
a query that slipped past the SQL checks could not change a row."""
from __future__ import annotations

import contextlib
import hashlib
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine

from . import settings

LABELS = {"sqlite": "SQLite", "postgres": "PostgreSQL", "mysql": "MySQL"}
RANDOM_FN = {"sqlite": "RANDOM()", "postgres": "RANDOM()", "mysql": "RAND()"}


def quote(dialect: str, name: str) -> str:
    if dialect == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


@dataclass
class Backend:
    key: str
    url: str
    _engine: Engine | None = None
    _schema: dict[str, list[tuple[str, str]]] | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    last_error: str | None = None

    @property
    def dialect(self) -> str:
        return self.key

    @property
    def label(self) -> str:
        return LABELS[self.key]

    # ------------------------------------------------------------ connection
    def engine(self) -> Engine:
        with self._lock:
            if self._engine is None:
                kw: dict[str, Any] = {"pool_pre_ping": True}
                if self.key == "sqlite":
                    kw["connect_args"] = {"check_same_thread": False}
                else:
                    kw["connect_args"] = {"connect_timeout": 3}
                eng = create_engine(self.url, **kw)
                event.listen(eng, "connect", self._on_connect)
                self._engine = eng
            return self._engine

    def _on_connect(self, dbapi_conn: Any, _record: Any) -> None:
        cur = dbapi_conn.cursor()
        ms = settings.STATEMENT_TIMEOUT_MS
        if self.key == "sqlite":
            cur.execute("PRAGMA query_only = ON")
            dbapi_conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)      # no query may build a huge value
        elif self.key == "postgres":
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            cur.execute(f"SET statement_timeout = {int(ms)}")
        elif self.key == "mysql":
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute(f"SET SESSION max_execution_time = {int(ms)}")
        cur.close()
        if self.key == "postgres":
            dbapi_conn.commit()

    def status(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            with self.engine().connect() as c:
                c.exec_driver_sql("SELECT 1")
            self.last_error = None
            return {"key": self.key, "label": self.label, "online": True,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
        except Exception as e:  # noqa: BLE001 - report any driver error as offline
            self.last_error = str(e).splitlines()[0][:200]
            return {"key": self.key, "label": self.label, "online": False, "error": self.last_error}

    # ------------------------------------------------------------ metadata
    def schema(self, refresh: bool = False) -> dict[str, list[tuple[str, str]]]:
        if self._schema is None or refresh:
            insp = inspect(self.engine())
            out: dict[str, list[tuple[str, str]]] = {}
            for t in sorted(insp.get_table_names()):
                out[t] = [(c["name"], str(c["type"])) for c in insp.get_columns(t)]
            self._schema = out
        return self._schema

    # ------------------------------------------------------------ execution
    def run(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple], bool]:
        """Execute through the raw DB-API cursor: no parameter interpolation, so '%' in LIKE is literal."""
        with self.engine().connect() as conn:
            raw = conn.connection.driver_connection
            if self.key == "sqlite":
                deadline = time.monotonic() + settings.STATEMENT_TIMEOUT_MS / 1000
                raw.set_progress_handler(lambda: int(time.monotonic() > deadline), 20_000)
            cur = raw.cursor()
            try:
                cur.execute(sql)
                cols = [d[0] for d in (cur.description or [])]
                rows = cur.fetchmany(max_rows + 1)
            finally:
                cur.close()
                if self.key == "sqlite":
                    raw.set_progress_handler(None, 0)
                with contextlib.suppress(Exception):      # a read-only transaction has nothing to undo
                    raw.rollback()
        truncated = len(rows) > max_rows
        return cols, [tuple(r) for r in rows[:max_rows]], truncated

    def sample(self, table: str, n: int) -> tuple[list[str], list[tuple]]:
        q = quote(self.key, table)
        cols, rows, _ = self.run(f"SELECT * FROM {q} ORDER BY {RANDOM_FN[self.key]} LIMIT {int(n)}", n)  # nosec B608  # names pass through quote(), values are bound
        return cols, rows

    def non_null_sample(self, table: str, column: str, n: int) -> list[Any]:
        qt, qc = quote(self.key, table), quote(self.key, column)
        _, rows, _ = self.run(
            f"SELECT {qc} FROM {qt} WHERE {qc} IS NOT NULL ORDER BY {RANDOM_FN[self.key]} LIMIT {int(n)}", n)  # nosec B608  # names pass through quote(), values are bound
        return [r[0] for r in rows]

    def lookup(self, table: str, column: str, key_column: str, key: str) -> list[Any]:
        """One column of the rows with an exact key. Names come from the schema, the key is a bound parameter."""
        mark = "?" if self.key == "sqlite" else "%s"
        names = {c.lower() for c, _ in self.schema()[table]}
        if column.lower() not in names or key_column.lower() not in names:
            raise KeyError("unknown column")
        with self.engine().connect() as conn:
            raw = conn.connection.driver_connection
            cur = raw.cursor()
            try:
                cur.execute(f"SELECT {quote(self.key, column)} FROM {quote(self.key, table)} "  # nosec B608  # names pass through quote(), values are bound
                            f"WHERE {quote(self.key, key_column)} = {mark}", (key,))
                return [r[0] for r in cur.fetchmany(3)]
            finally:
                cur.close()
                raw.rollback()

    def keys(self, table: str) -> list[str]:
        return list(inspect(self.engine()).get_pk_constraint(table)["constrained_columns"])

    def distinct(self, table: str, column: str) -> list[str]:
        qt, qc = quote(self.key, table), quote(self.key, column)
        _, rows, _ = self.run(f"SELECT DISTINCT {qc} FROM {qt} WHERE {qc} IS NOT NULL", 1_000_000)  # nosec B608  # names pass through quote(), values are bound
        return [str(r[0]) for r in rows]

    def null_rate(self, table: str, column: str) -> float:
        qt, qc = quote(self.key, table), quote(self.key, column)
        _, rows, _ = self.run(f"SELECT COUNT(*), COUNT({qc}) FROM {qt}", 1)  # nosec B608  # names pass through quote(), values are bound
        total, filled = rows[0]
        return 0.0 if not total else round(1 - filled / total, 4)

    def fingerprint(self, table: str) -> dict[str, Any]:
        """Order-independent content hash: sum of per-row SHA-256 values. Same data, same digest."""
        q = quote(self.key, table)
        acc, n = 0, 0
        with self.engine().connect() as conn:
            cur = conn.connection.driver_connection.cursor()
            try:
                cur.execute(f"SELECT * FROM {q}")  # nosec B608  # names pass through quote(), values are bound
                while True:
                    batch = cur.fetchmany(5000)
                    if not batch:
                        break
                    for row in batch:
                        h = hashlib.sha256("\x1f".join("" if v is None else str(v) for v in row).encode())
                        acc = (acc + int.from_bytes(h.digest()[:16], "big")) % (1 << 128)
                        n += 1
            finally:
                cur.close()
        return {"table": table, "rows": n, "digest": f"{acc:032x}"}


_BACKENDS: dict[str, Backend] = {}


def backends() -> dict[str, Backend]:
    if not _BACKENDS:
        for key in settings.ENABLED_BACKENDS:
            if key in settings.BACKEND_URLS:
                _BACKENDS[key] = Backend(key, settings.BACKEND_URLS[key])
    return _BACKENDS


def get(key: str) -> Backend:
    b = backends().get(key)
    if b is None:
        raise KeyError(f"Unknown backend '{key}'")
    return b
