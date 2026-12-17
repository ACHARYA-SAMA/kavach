"""Automated PII scanner. Reads schema metadata and a random row sample per table, then scores every
column with name evidence (abbreviated, legacy, Hinglish headers) and value evidence (patterns plus
checksums). Yields one event per column so the UI can show the scan as it happens."""
from __future__ import annotations

import re
import time
from collections import Counter
from typing import Any, Iterator

from . import settings
from .connectors import Backend
from .detectors import (DETECTORS, SEMANTIC, digits_of, find_entities, label_of, luhn_ok, name_hint, tag_of,
                        verhoeff_ok)
from .masking import partial

TAG_AT = 0.6          # confidence needed to tag a column
REVIEW_AT = 0.35      # below TAG_AT but above this: flagged for a human
NAME_WEIGHT = 0.7     # trust in a matching header alone
BUSINESS_TABLES = re.compile(r"branch|merchant|vendor|atm|product|office", re.I)
CONTACT_KINDS = {"PHONE", "PHONE_US", "EMAIL", "ADDRESS", "PINCODE", "PERSON_NAME"}
NUMERIC_ONLY = {"AADHAAR", "ACCOUNT_NUMBER", "PINCODE", "PHONE", "PHONE_US", "CARD_NUMBER"}
HINGLISH = {"pita": "Hindi: pita = father", "mata": "Hindi: mata = mother", "naam": "Hindi: naam = name"}


def _combine(*ps: float) -> float:
    out = 1.0
    for p in ps:
        out *= 1 - max(0.0, min(1.0, p))
    return round(1 - out, 3)


def _is_texty(values: list[str]) -> bool:
    if not values:
        return False
    avg_len = sum(len(v) for v in values) / len(values)
    avg_tok = sum(len(re.split(r"[\s/]+", v.strip())) for v in values) / len(values)
    return avg_len >= 18 and avg_tok >= 3


def _hidden_cards(values: list[str]) -> int:
    """Card numbers mixed into a column of other numbers. One random number in ten passes Luhn, so a few hits mean
    nothing; when most card-shaped values pass, they are cards."""
    shaped = [v for v in values if re.fullmatch(r"[3-6]\d{3}(?:[ -]?\d){9,15}", v.strip())]
    cards = sum(luhn_ok(digits_of(v)) for v in shaped)
    return cards if cards >= 3 and cards / len(shaped) >= 0.5 else 0


def _semantic_check(kind: str, values: list[str]) -> tuple[float, str]:
    """How well the values back up a name-only hint (DOB, MONEY, ...)."""
    if not values:
        return 0.0, "no non-empty values in sample"
    n = len(values)
    if kind == "DOB":
        years = [int(m[1]) for v in values if (m := re.match(r"(\d{4})-\d{2}-\d{2}", v))]
        ok = sum(1920 <= y <= 2010 for y in years)
        return ok / n, f"{ok}/{n} values are dates with plausible birth years"
    if kind in ("MONEY", "CREDIT_SCORE"):
        ok = sum(bool(re.fullmatch(r"-?\d+(\.\d+)?", v.strip())) for v in values)
        return ok / n, f"{ok}/{n} values are numeric"
    if kind == "GENDER":
        ok = sum(v.strip().lower() in {"m", "f", "male", "female", "other", "o", "u", "t"} for v in values)
        forms = sorted({v.strip() for v in values})[:6]
        return ok / n, f"{ok}/{n} values are gender codes; inconsistent forms seen: {', '.join(forms)}"
    if kind == "CUSTOMER_ID":
        ok = sum(bool(re.fullmatch(r"[A-Z]{2,4}-?[A-Z0-9]{6,12}", v.strip())) for v in values)
        return ok / n, f"{ok}/{n} values look like customer keys"
    if kind == "ADDRESS":
        loc = re.compile(r"\d|\b(road|rd|street|st|lane|marg|path|nagar|colony|layout|sector|block|apt|"
                         r"floor|near|cross|main|society|heights|township|gardens|enclave|dr|ave|blvd)\b", re.I)
        ok = sum(bool(loc.search(v)) and len(v) > 5 for v in values)
        return ok / n, f"{ok}/{n} values look like street addresses"
    if kind == "IMMIGRATION":
        return 1.0, "visa / residency categories (" + ", ".join(sorted(set(values))[:4]) + ")"
    if kind == "CARD_EXPIRY":
        return 1.0, "card expiry component"
    return 0.5, ""


def _examples(values: list[str], kind: str | None) -> list[str]:
    seen: list[str] = []
    for v in values:
        m = partial(v, kind) if kind else (v[:4] + "…" if len(v) > 4 else v)
        if str(m) not in seen:
            seen.append(str(m))
        if len(seen) == 3:
            break
    return seen


def classify(table: str, column: str, sql_type: str, values: list[str], null_rate: float) -> dict[str, Any]:
    """Decide detector, tag, confidence and evidence for one column."""
    hint = name_hint(column)
    if re.search(r"(^|_)exp_(mm|yy|yyyy)$|expiry", column.lower()):
        hint = "CARD_EXPIRY"
    n = len(values)
    rates = {k: (sum(d.match(v) for v in values) / n if n else 0.0) for k, d in DETECTORS.items()}
    scores = {k: rates[k] * DETECTORS[k].strength for k in rates}
    best = max(scores, key=lambda k: scores[k]) if scores else None
    distinct = len(set(values))
    categorical = n >= 20 and distinct <= max(12, n * 0.05)
    multiword = n > 0 and sum(len(v.split()) >= 2 for v in values) / n >= 0.6
    notes: list[str] = []
    evidence: dict[str, Any] = {"name_hint": hint, "sample_size": n, "null_rate": null_rate,
                                "match_rates": {k: round(r, 3) for k, r in rates.items() if r >= 0.05}}
    for word, note in HINGLISH.items():
        if word in column.lower():
            notes.append(note)

    detector, conf = None, 0.0

    # Reference / code headers: digits that happen to look like Aadhaar or PIN codes are ignored.
    if hint in ("REFERENCE", "CODE"):
        text_kinds = [k for k in ("EMAIL", "PAN", "SSN", "UPI_ID") if rates.get(k, 0) >= 0.8]
        cards = _hidden_cards(values)
        if cards:
            evidence["entities"] = {"CARD_NUMBER": cards}
            evidence["rows_with_pii"] = round(cards / n, 3)
            notes.append(f"header suggests a {hint.lower()}, but {cards} of {n} sampled values are Luhn-valid card numbers")
            return _finding(table, column, sql_type, "FREE_TEXT", tag_of("FREE_TEXT"), "TAGGED", 0.95, evidence, notes,
                            values, suggested=tag_of("FREE_TEXT"))
        if text_kinds:
            detector, conf = text_kinds[0], _combine(rates[text_kinds[0]] * DETECTORS[text_kinds[0]].strength)
            notes.append(f"header suggests a {hint.lower()}, but values are {label_of(detector)}")
        else:
            label = "IFSC branch code (public)" if rates.get("IFSC", 0) > 0.8 else SEMANTIC[hint][0]
            notes.append(f"{label}: not personal data")
            if best and hint == "REFERENCE" and scores[best] > 0.5 and best in NUMERIC_ONLY:
                notes.append(f"digits resemble {label_of(best)}, ignored for a reference column")
            return _finding(table, column, sql_type, hint, "", "CLEAR", 0.9, evidence, notes, values)

    if hint and hint in DETECTORS:
        r = rates[hint]
        conf = _combine(NAME_WEIGHT, r * DETECTORS[hint].strength)
        detector = hint
        if r < 0.3 and best and scores[best] >= 0.6 and best != hint:
            notes.append(f"header says {label_of(hint)} but {round(rates[best] * 100)}% of values are "
                         f"{label_of(best)}: trusting values")
            detector, conf = best, _combine(0.3, scores[best])
        elif r >= 0.5:
            notes.append(f"header and {round(r * 100)}% of sampled values agree")
        elif n:
            notes.append(f"header match only; {round(r * 100)}% of values fit the pattern")
    elif hint and (hint in SEMANTIC or hint == "CARD_EXPIRY"):
        support, why = _semantic_check(hint, values)
        detector, conf = hint, _combine(NAME_WEIGHT, 0.6 * support)
        if why:
            notes.append(why)
    elif best and scores[best] >= REVIEW_AT and rates[best] >= 0.85 and not (
            best == "PERSON_NAME" and (categorical or not multiword)):
        detector, conf = best, round(scores[best], 3)
        notes.append(f"header '{column}' gives no hint: detected from values alone "
                     f"({round(rates[best] * 100)}% match)")
    elif categorical and n:
        notes.append(f"categorical: {distinct} distinct values in {n} sampled rows")

    # Free text and mixed columns: scan inside each value.
    if detector is None or detector == "PERSON_NAME" and conf < TAG_AT:
        hits = [find_entities(v) for v in values]
        with_pii = sum(1 for h in hits if h)
        kinds = Counter(e.kind for h in hits for e in h)
        texty = _is_texty(values)
        mixed = any(0.15 <= rates.get(k, 0) < 0.85 for k in ("UPI_ID", "EMAIL", "PHONE", "CARD_NUMBER"))
        if n and (texty or mixed) and with_pii / n >= 0.03:
            detector = "FREE_TEXT"
            conf = round(min(0.99, 0.6 + with_pii / n), 3)
            evidence["entities"] = dict(kinds.most_common())
            evidence["rows_with_pii"] = round(with_pii / n, 3)
            notes.append(f"{'mixed values' if mixed and not texty else 'free text'}: "
                         f"{round(with_pii / n * 100)}% of sampled values contain PII ("
                         + ", ".join(f"{k.lower()}×{c}" for k, c in kinds.most_common(4)) + ")")
        elif texty and n:
            notes.append("free text, no PII found in sample")

    if (detector is None and best and scores[best] >= REVIEW_AT * 0.8 and rates[best] >= 0.5
            and best != "IFSC" and not categorical and not (best == "PERSON_NAME" and not multiword)):
        detector, conf = best, round(scores[best], 3)
        notes.append(f"weak signal: {round(rates[best] * 100)}% of values look like {label_of(best)}")
    if detector is None and rates.get("IFSC", 0) > 0.8:
        notes.append("IFSC branch code (public): not personal data")

    # Validators that tell a story about the data.
    if detector == "CARD_NUMBER":
        digits = [digits_of(v) for v in values]
        ok = sum(luhn_ok(d) for d in digits)
        bins = Counter(d[:6] for d in digits)
        notes.append(f"Luhn check passes on {ok}/{n}; top BINs: " + ", ".join(b for b, _ in bins.most_common(3)))
    if detector == "AADHAAR":
        raw = [digits_of(v) for v in values if len(digits_of(v)) == 12]
        if raw:
            ok = sum(verhoeff_ok(d) for d in raw)
            notes.append(f"Verhoeff check passes on {ok}/{len(raw)} unmasked values"
                         + (" (synthetic/test numbers)" if ok == 0 else ""))
        pre = sum(1 for v in values if re.match(r"[xX*]{4}", v))
        if pre:
            notes.append(f"{pre} values already partly masked at source; formats are inconsistent")
    if detector in ("PHONE", "PHONE_US"):
        forms = Counter(re.sub(r"\d", "9", v) for v in values)
        if len(forms) > 1:
            notes.append(f"{len(forms)} different phone formats (e.g. " + ", ".join(list(forms)[:3]) + ")")

    tag = tag_of(detector) if detector else ""
    if detector in CONTACT_KINDS and BUSINESS_TABLES.search(table):
        notes.append(f"business contact for a {table.rstrip('es').rstrip('s')}, not personal data")
        tag, conf = "", 0.85
        return _finding(table, column, sql_type, detector, tag, "CLEAR", conf, evidence, notes, values)

    status = "TAGGED" if tag and conf >= TAG_AT else "REVIEW" if tag and conf >= REVIEW_AT else "CLEAR"
    if status == "REVIEW":
        notes.append("confidence below threshold: needs a human decision")
    return _finding(table, column, sql_type, detector, tag if status == "TAGGED" else "", status, conf,
                    evidence, notes, values, suggested=tag)


def _finding(table: str, column: str, sql_type: str, detector: str | None, tag: str, status: str,
             conf: float, evidence: dict[str, Any], notes: list[str], values: list[str],
             suggested: str = "") -> dict[str, Any]:
    kind = detector if detector in DETECTORS or detector in ("DOB", "ADDRESS", "MONEY", "CREDIT_SCORE") else None
    evidence = {**evidence, "notes": notes,
                "examples": _examples(values, kind) if (tag or status == "REVIEW") else [],
                "label": label_of(detector) if detector else None,
                "suggested_tag": suggested or tag}
    return {"table": table, "column": column, "sql_type": sql_type, "detector": detector, "tag": tag,
            "status": status, "confidence": round(conf, 3), "evidence": evidence}


def scan(backend: Backend, sample_rows: int | None = None) -> Iterator[dict[str, Any]]:
    """Scan every table of a backend. Yields progress events, ending with a summary."""
    t0 = time.perf_counter()
    schema = backend.schema(refresh=True)
    total_cols = sum(len(c) for c in schema.values())
    yield {"type": "start", "backend": backend.key, "tables": len(schema), "columns": total_cols}
    done, tagged = 0, Counter()
    for table, columns in schema.items():
        cols, rows = backend.sample(table, sample_rows or settings.SAMPLE_ROWS)
        yield {"type": "table", "table": table, "sampled": len(rows)}
        for idx, (col, sql_type) in enumerate(columns):
            values = [str(r[idx]) for r in rows if r[idx] is not None and str(r[idx]).strip() != ""]
            if len(values) < 40:
                values = [str(v) for v in backend.non_null_sample(table, col, 200) if str(v).strip()]
            null_rate = backend.null_rate(table, col)
            f = classify(table, col, sql_type, values, null_rate)
            done += 1
            tagged[f["tag"] or f["status"]] += 1
            yield {"type": "column", "progress": round(done / total_cols, 3), "finding": f}
    yield {"type": "done", "backend": backend.key, "columns": total_cols, "summary": dict(tagged),
           "elapsed_ms": round((time.perf_counter() - t0) * 1000)}
