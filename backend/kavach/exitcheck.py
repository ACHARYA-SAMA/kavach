"""Exit check: a second lock that doesn't trust the first one.

Lineage decides what to mask. If a query ever fools it, a real identifier would leave in a column believed to be
clear. So before a result leaves, every clear cell is compared with the identifiers the bank really stores (kept only
as keyed digests) and with card, PAN and SSN shapes. One match and the whole result is held."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from typing import Any

from .connectors import Backend
from .detectors import PII_HIGH, digits_of, luhn_ok, tag_of

_KINDS = {"CARD_NUMBER", "AADHAAR", "PAN", "SSN", "ACCOUNT_NUMBER", "PHONE", "PHONE_US", "EMAIL", "UPI_ID", "CUSTOMER_ID"}
_NUMBERISH = re.compile(r"[\d\s()+.-]{9,24}")
_CARD = re.compile(r"(?<!\d)[3-6]\d{3}(?:[ -]?\d){9,15}(?!\d)")
_SHAPES = re.compile(r"\b(?i:[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z])\b|(?<!\d)(?!000|666)\d{3}([- ])\d{2}\1\d{4}(?!\d)")


class ExitCheck:
    def __init__(self, secret: bytes):
        self._key = hashlib.sha256(b"exit" + secret).digest()
        self._known: dict[tuple, dict[bytes, str]] = {}

    def _digest(self, s: str) -> bytes:
        return hashlib.blake2b(s.encode(), key=self._key, digest_size=10).digest()

    @staticmethod
    def _forms(value: Any) -> Iterable[str]:
        s = str(value).strip().lower()
        if _NUMBERISH.fullmatch(s):
            d = digits_of(s)
            if len(d) >= 9:
                yield d
                if 10 <= len(d) <= 12:
                    yield d[-10:]
        elif len(s) >= 8:
            yield s

    def load(self, backend: Backend, catalog: dict) -> dict[bytes, str]:
        cols = tuple(sorted((e["table"], e["column"], e["detector"]) for e in catalog.values()
                            if e["tag"] and e["detector"] in _KINDS))
        key = (backend.key, cols)
        if key not in self._known:
            # shortcut: read once per process, like the known names; restart after a bulk load
            self._known[key] = {self._digest(f): tag_of(kind) for t, c, kind in cols
                                for v in backend.distinct(t, c) for f in self._forms(v)}
        return self._known[key]

    def leak(self, value: Any, known: dict[bytes, str], hidden_tags: set[str], sql: str) -> bool:
        """Would this clear value give away an identifier the role may not see?"""
        if value is None or isinstance(value, (bool, float)):
            return False
        s = str(value)
        if len(s) < 8 or s in sql:      # something the user typed is not news to them
            return False
        if any(known.get(self._digest(f)) in hidden_tags for f in self._forms(s)):
            return True
        return PII_HIGH in hidden_tags and bool(
            _SHAPES.search(s) or any(luhn_ok(digits_of(m.group())) for m in _CARD.finditer(s)))
