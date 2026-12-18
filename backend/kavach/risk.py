"""Two explainable risk scores: can a masked result still point at one person, and is a user behaving oddly?"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any

from .connectors import Backend, quote

MIN_K = 5
_PLACE = re.compile(r"^(us_)?(city|state|occupation)$", re.I)
_QUASI_KINDS = {"PINCODE", "GENDER", "DOB"}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class Reidentification:
    """k-anonymity of what is shown. k is how many people in the whole table share a row's shown combination of
    birth date, gender, PIN code, city and so on, after masking. k = 1 means the row is one identifiable person."""

    def __init__(self) -> None:
        self._raw: dict[tuple, list[tuple]] = {}
        self._crowd: dict[tuple, Counter] = {}

    def measure(self, backend: Backend, catalog: dict, plans: list, rows: list[list[Any]], show) -> dict[str, Any] | None:
        """show(value, plan) masks a raw value the way the result did."""
        by_table: dict[str, list[tuple[int, Any, str]]] = {}
        for i, p in enumerate(plans):
            if p.derived or len(p.sources) != 1 or p.strategy in ("REDACT", "NULLIFY", "HASH", "SCRUB"):
                continue
            s = p.sources[0]
            if s["detector"] in _QUASI_KINDS and s["tag"] or _PLACE.match(s["column"]) and s["table"] != "branches":
                by_table.setdefault(s["table"], []).append((i, p, s["column"]))
        if not by_table or not rows:
            return None
        table, used = max(by_table.items(), key=lambda kv: len(kv[1]))
        names = {c.lower(): c for (t, _), e in catalog.items() if t == table.lower() for c in [e["column"]]}
        cols = tuple(names.get(c.lower(), c) for _, _, c in used)
        raw_key = (backend.key, table, cols)
        if raw_key not in self._raw:
            q = ", ".join(quote(backend.key, c) for c in cols)
            self._raw[raw_key] = backend.run(f"SELECT {q} FROM {quote(backend.key, table)}", 1_000_000)[1]  # nosec B608  # names pass through quote()
        crowd_key = (*raw_key, tuple(p.strategy for _, p, _ in used))
        if crowd_key not in self._crowd:
            self._crowd[crowd_key] = Counter(tuple(str(show(v, p)) for v, (_, p, _) in zip(r, used))
                                             for r in self._raw[raw_key])
        crowd = self._crowd[crowd_key]
        ks = sorted(max(1, crowd.get(tuple(str(row[i]) for i, _, _ in used), 1)) for row in rows)
        return {"table": table, "columns": [c for _, _, c in used], "population": len(self._raw[raw_key]),
                "k": ks[0], "median": ks[len(ks) // 2], "below": sum(k < MIN_K for k in ks), "rows": len(ks),
                "min_k": MIN_K}


def user_risk(entries: list[dict[str, Any]], users: list[dict[str, str]], now: float) -> list[dict[str, Any]]:
    """Score every user from the audit trail. Each rule adds points and says why; nothing is learned or hidden."""
    out = []
    for u in users:
        mine = [e for e in entries if e["username"] == u["username"]]
        recent = [e for e in mine if now - e["ts"] <= 900]
        reasons: list[dict[str, Any]] = []

        def add(points: int, text: str) -> None:
            reasons.append({"points": points, "text": text})

        stopped = [e for e in recent if e["outcome"] in ("BLOCKED", "REJECTED")]
        if len(stopped) >= 3:
            add(min(50, 10 * len(stopped)), f"{len(stopped)} blocked or refused queries in 15 minutes")
        if any(f["code"] == "EXIT_CHECK" for e in recent for f in e["flags"]):
            add(60, "A result was held at the exit check: an identifier nearly left in clear")
        pulled = sum(e["rows"] for e in recent if e["masked_columns"])
        before = [e["rows"] for e in mine if e["masked_columns"] and now - e["ts"] > 900]
        usual = sum(before) / len(before) if before else 50
        if pulled > max(500, 10 * usual):
            add(25, f"{pulled:,} rows with personal data in 15 minutes; usually about {usual:.0f} per query")
        lookups = sum(f["code"] == "PII_LOOKUP" for e in recent for f in e["flags"])
        if lookups >= 5:
            add(20, f"{lookups} lookups by a personal identifier in 15 minutes")
        hours = {dt.datetime.fromtimestamp(e["ts"], IST).hour for e in recent}
        if any(h < 7 or h >= 21 for h in hours):
            add(10, "Active outside 7 am to 9 pm IST")
        glass = sum(e["outcome"] == "UNMASKED" for e in recent)
        if glass >= 3:
            add(20, f"{glass} break-glass reveals in 15 minutes")
        score = min(100, sum(r["points"] for r in reasons))
        out.append({**{k: u[k] for k in ("username", "display_name", "role")}, "score": score, "queries": len(mine),
                    "level": "high" if score >= 50 else "watch" if score >= 20 else "normal", "reasons": reasons,
                    "last_seen": mine[0]["ts"] if mine else None})
    return sorted(out, key=lambda x: (-x["score"], -x["queries"]))
