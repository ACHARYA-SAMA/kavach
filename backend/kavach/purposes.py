"""Purpose binding: every query says why it is being asked, and data the purpose doesn't need is redacted.

A purpose can only narrow what a role may see, never widen it (DPDP Act 2023, s.6: personal data is processed only
for the purpose consented to, and only as far as necessary). Seeing more takes a break-glass grant."""
from __future__ import annotations

from dataclasses import dataclass

from .detectors import FINANCIAL, FREE_TEXT, PII_HIGH, PII_MEDIUM, PSEUDO, QUASI, TAGS


@dataclass(frozen=True)
class Purpose:
    key: str
    label: str
    why: str
    roles: tuple[str, ...]
    needs: frozenset[str]


PURPOSES: dict[str, Purpose] = {p.key: p for p in [
    Purpose("support_call", "Support call", "Help a customer who is on the line.", ("Admin", "Support"), frozenset(TAGS)),
    Purpose("kyc_verification", "KYC verification", "Check that a person is who they say they are. Money and notes aren't needed.",
            ("Admin", "Support", "Teller", "Manager"), frozenset({PII_HIGH, PII_MEDIUM, QUASI, PSEUDO})),
    Purpose("counter_service", "Counter service", "Serve the customer standing at the counter. Notes about them aren't needed.",
            ("Admin", "Teller", "Manager"), frozenset(TAGS) - {FREE_TEXT}),
    Purpose("branch_review", "Branch review", "Look after one branch's customers and staff.", ("Admin", "Manager"), frozenset(TAGS)),
    Purpose("fraud_investigation", "Fraud investigation", "Follow the money and the cards. Names and contact details aren't needed.",
            ("Admin", "Support", "Analyst", "Manager"), frozenset({PII_HIGH, FINANCIAL, QUASI, FREE_TEXT, PSEUDO})),
    Purpose("analytics", "Analytics", "Trends and totals. Nobody needs to be named.",
            ("Admin", "Analyst"), frozenset({PII_HIGH, FINANCIAL, QUASI, PSEUDO})),
    Purpose("oversight", "Oversight", "Check that the rules work.", ("Admin",), frozenset(TAGS)),
]}
DEFAULT = {"Admin": "oversight", "Support": "support_call", "Analyst": "analytics", "Teller": "counter_service",
           "Manager": "branch_review"}


def resolve(role: str, key: str | None) -> Purpose:
    """The purpose for this query. Raises ValueError if the role may not use it."""
    purpose = PURPOSES.get(key or DEFAULT[role])
    if purpose is None:
        raise ValueError(f"Unknown purpose '{key}'.")
    if role not in purpose.roles:
        raise ValueError(f"{role} staff can't query for {purpose.label.lower()}. "
                         f"Allowed: {', '.join(p.label.lower() for p in PURPOSES.values() if role in p.roles)}.")
    return purpose
