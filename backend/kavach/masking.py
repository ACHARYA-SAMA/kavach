"""Masking strategies. Each takes a raw value plus the detector kind that describes it and returns the
value a given role is allowed to see. Nothing here touches a database."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from .detectors import digits_of, find_entities

CLEAR, PARTIAL, GENERALIZE, HASH, REDACT, NULLIFY, SCRUB = (
    "CLEAR", "PARTIAL", "GENERALIZE", "HASH", "REDACT", "NULLIFY", "SCRUB")
STRATEGIES = [CLEAR, PARTIAL, GENERALIZE, HASH, REDACT, NULLIFY, SCRUB]
# Higher = reveals less. When one output mixes several sources the strictest wins.
STRICTNESS = {CLEAR: 0, SCRUB: 1, PARTIAL: 2, GENERALIZE: 3, HASH: 4, REDACT: 5, NULLIFY: 6}

X = "X"


class Masker:
    def __init__(self, secret: bytes):
        self.secret = secret

    # ------------------------------------------------------------ public
    def apply(self, value: Any, strategy: str, kind: str | None, *, derived: bool = False,
              text_policy: dict[str, str] | None = None, names: frozenset[str] = frozenset()) -> tuple[Any, list[list]]:
        """Return (masked value, spans). Spans mark masked regions inside scrubbed text."""
        if value is None or strategy == CLEAR:
            return value, []
        if strategy == NULLIFY:
            return None, []
        if strategy == SCRUB:
            return self.scrub(str(value), text_policy or {}, names)
        if strategy == REDACT:
            return f"[{(kind or 'PII').replace('_NUMBER', '')}]", []
        if strategy == HASH:
            return self.token(value, kind), []
        if strategy == GENERALIZE:
            return generalize(value, kind), []
        if strategy == PARTIAL:
            return (partial(value, kind) if kind else partial_generic(str(value))), []
        return f"[{kind or 'PII'}]", []

    def token(self, value: Any, kind: str | None) -> str:
        """Deterministic keyed token. Normalised first, so '+91 99999 62618' and '9999962618' match:
        analysts can still count, join and group without ever seeing the value."""
        norm = _normalise(value, kind)
        mac = hmac.new(self.secret, f"{kind}|{norm}".encode(), hashlib.sha256).hexdigest()
        return f"tok_{mac[:12]}"

    def scrub(self, text: str, policy_by_tag: dict[str, str], names: frozenset[str] = frozenset()
              ) -> tuple[str, list[list]]:
        out, spans, pos = [], [], 0
        cursor = 0
        for ent in find_entities(text, names):
            strat = policy_by_tag.get(ent.tag, REDACT)
            out.append(text[pos:ent.start])
            cursor += ent.start - pos
            if strat in (CLEAR,):
                rep = ent.text
            elif strat == SCRUB:
                rep = partial(ent.text, ent.kind)
            else:
                rep, _ = self.apply(ent.text, strat, ent.kind)
                rep = "∅" if rep is None else str(rep)
            out.append(rep)
            if rep != ent.text:
                spans.append([cursor, cursor + len(rep), ent.kind, strat])
            cursor += len(rep)
            pos = ent.end
        out.append(text[pos:])
        return "".join(out), spans


# ---------------------------------------------------------------- partial (format-preserving)
def partial(value: Any, kind: str | None) -> Any:
    s = str(value)
    k = kind or ""
    if k == "CARD_NUMBER":
        d = digits_of(s)
        return f"{d[:4]}-XXXX-XXXX-{d[-4:]}" if len(d) >= 12 else partial_generic(s)
    if k == "AADHAAR":
        return f"XXXX XXXX {digits_of(s)[-4:]}"
    if k == "PAN":
        return "XXXXXX" + s[-4:] if len(s) == 10 else partial_generic(s)
    if k == "SSN":
        return f"XXX-XX-{digits_of(s)[-4:]}"
    if k in ("PHONE", "PHONE_US"):
        return _keep_last_digits(s, 4, keep_prefix=True)
    if k == "ACCOUNT_NUMBER":
        return _keep_last_digits(s, 4)
    if k == "EMAIL":
        local, _, domain = s.partition("@")
        return f"{local[:1]}{'•' * max(3, min(len(local) - 1, 8))}@{domain}"
    if k == "UPI_ID":
        local, _, handle = s.partition("@")
        return f"{local[:2]}{'•' * max(3, min(len(local) - 2, 6))}@{handle}"
    if k == "PERSON_NAME":
        return " ".join(w[:1] + "•••" for w in s.split())      # the same length for every name: lengths narrow it down
    if k == "ADDRESS":
        return re.sub(r"\d", X, s[:6]) + "•" * 6 if s else s
    if k == "DOB":
        d = _as_date(value)
        return f"{d.year}-XX-XX" if d else partial_generic(s)
    if k == "PINCODE":
        return s[:3] + X * (len(s) - 3)
    if k in ("MONEY", "CREDIT_SCORE"):
        return _money_mask(value)
    if k == "IMMIGRATION":
        return "••••"         # a handful of categories: any part of one names it
    return partial_generic(s)


def partial_generic(s: str) -> str:
    if len(s) <= 4:
        return "•" * len(s)
    return re.sub(r"[A-Za-z0-9]", "•", s[:-4]) + s[-4:]


def _keep_last_digits(s: str, n: int, keep_prefix: bool = False) -> str:
    total = sum(c.isdigit() for c in s)
    prefix_len = 0
    if keep_prefix:
        m = re.match(r"\+\d{1,2}[\s-]?", s)
        prefix_len = m.end() if m else 0
    out, seen = [], 0
    for i, c in enumerate(s):
        if c.isdigit():
            seen += 1
            out.append(c if i < prefix_len or seen > total - n else X)
        else:
            out.append(c)
    return "".join(out)


def _number(value: Any) -> tuple[Decimal, int, int, str] | None:
    """First number inside a value ('Rs 3,493/-' -> 3493) with its span, so text around it survives."""
    s = str(value)
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return Decimal(m.group().replace(",", "")), m.start(), m.end(), s
    except InvalidOperation:
        return None


def _money_mask(value: Any) -> str:
    found = _number(value)
    if not found:
        return partial_generic(str(value))
    n, a, b, s = found
    whole = f"{int(abs(n)):,}"
    head = whole.split(",")[0]
    tail = re.sub(r"\d", X, whole[len(head):]) if "," in whole else X * max(0, len(whole) - 1)
    head = head if "," in whole else whole[:1]
    return s[:a] + ("-" if n < 0 else "") + head + tail + s[b:]


# ---------------------------------------------------------------- generalisation
_BANDS = [(0, "₹0"), (1_000, "< ₹1K"), (10_000, "₹1K–10K"), (50_000, "₹10K–50K"), (100_000, "₹50K–1L"),
          (500_000, "₹1L–5L"), (1_000_000, "₹5L–10L"), (5_000_000, "₹10L–50L"), (10**18, "₹50L+")]


def generalize(value: Any, kind: str | None) -> Any:
    k = kind or ""
    if k == "MONEY":
        found = _number(value)
        if not found:
            return "[BAND]"
        n = abs(found[0])
        if n == 0:
            return "₹0"
        for upper, label in _BANDS[1:]:
            if n < upper:
                return label
    if k == "CREDIT_SCORE":
        try:
            n = int(Decimal(str(value)))
        except (InvalidOperation, ValueError):
            return "[BAND]"
        return "300–549" if n < 550 else "550–649" if n < 650 else "650–749" if n < 750 else "750–900"
    if k == "DOB":
        d = _as_date(value)
        return f"{d.year // 10 * 10}s" if d else "[DATE]"
    if k == "PINCODE":
        s = str(value)
        return s[:3] + X * (len(s) - 3)
    if k == "GENDER":
        s = str(value).strip().lower()
        return "F" if s.startswith("f") else "M" if s.startswith("m") else "U"
    if isinstance(value, (int, float, Decimal)):
        return generalize(value, "MONEY")
    return f"[{k or 'GENERALIZED'}]"


# ---------------------------------------------------------------- helpers
def _as_date(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value))
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    return None


def _normalise(value: Any, kind: str | None) -> str:
    s = str(value).strip()
    if kind in ("PHONE", "PHONE_US"):
        d = digits_of(s)
        return d[-10:]
    if kind in ("CARD_NUMBER", "AADHAAR", "SSN", "ACCOUNT_NUMBER", "PINCODE"):
        return digits_of(s) or s
    return s.lower()
