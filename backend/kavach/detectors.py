"""PII detectors: value patterns, checksum validators, column-name hints and a free-text entity finder.

Everything here is pure functions over strings so the scanner, the masking engine and the tests share
one definition of what each kind of PII looks like.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

# ---------------------------------------------------------------- sensitivity tags
PII_HIGH = "PII_HIGH"                      # government / payment identifiers
PII_MEDIUM = "PII_MEDIUM"                  # contact details, names, DOB
FINANCIAL = "FINANCIAL_CONFIDENTIAL"       # balances, limits, income, scores
QUASI = "QUASI_IDENTIFIER"                 # re-identifies when combined (pincode, gender)
FREE_TEXT = "FREE_TEXT_PII"                # human-written text with PII inside
PSEUDO = "PSEUDONYMOUS_ID"                 # internal keys that link a person across tables
TAGS = [PII_HIGH, PII_MEDIUM, FINANCIAL, QUASI, FREE_TEXT, PSEUDO]


# ---------------------------------------------------------------- checksums
def luhn_ok(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


_V_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
        [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
        [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
        [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_V_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
        [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
        [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(digits: str) -> bool:
    """Real Aadhaar numbers pass Verhoeff. The hackathon pack's never do, so it is reported, not required."""
    if not digits.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def digits_of(s: str) -> str:
    return re.sub(r"\D", "", s)


# ---------------------------------------------------------------- value detectors (whole-cell)
@dataclass(frozen=True)
class Detector:
    key: str
    label: str
    tag: str
    strength: float                      # how much a 100% match rate alone should be trusted
    match: Callable[[str], bool]


def _rx(p: str, flags: int = 0) -> Callable[[str], bool]:
    r = re.compile(p, flags)
    return lambda s: bool(r.fullmatch(s.strip()))


def _card(s: str) -> bool:
    s = s.strip()
    return bool(re.fullmatch(r"\d(?:[ -]?\d){12,18}", s)) and luhn_ok(digits_of(s))


def _in_phone(s: str) -> bool:
    s = s.strip()
    if not re.fullmatch(r"[+()\d\s-]{10,18}", s):
        return False
    d = digits_of(s)
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return len(d) == 10 and d[0] in "6789"


_ORG_WORDS = re.compile(r"\b(ltd|pvt|inc|llp|corp|corporation|bank|dept|department|govt|limited|services|"
                        r"technologies|infotech|industries|enterprises|traders|stores|mart|market|hospital|"
                        r"school|college|university|municipal|company|co)\b", re.I)


def _person_name(s: str) -> bool:
    s = s.strip()
    if _ORG_WORDS.search(s) or not 2 <= len(s) <= 60:
        return False
    return bool(re.fullmatch(r"[A-Za-z][a-z]+\.?(?: [A-Za-z][a-zA-Z]*\.?){0,3}|[A-Z]{2,}(?: [A-Z]{1,}){0,3}", s))


DETECTORS: dict[str, Detector] = {d.key: d for d in [
    Detector("CARD_NUMBER", "Payment card number (Luhn-valid)", PII_HIGH, 0.98, _card),
    Detector("AADHAAR", "Aadhaar number", PII_HIGH, 0.9,
             _rx(r"[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}|[xX*]{4}[ -]?[xX*]{4}[ -]?\d{4}")),
    Detector("PAN", "Indian PAN", PII_HIGH, 0.97, _rx(r"[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]", re.I)),
    Detector("SSN", "US Social Security Number", PII_HIGH, 0.95, _rx(r"(?!000|666)\d{3}[- ]?(?!00)\d{2}[- ]?(?!0000)\d{4}")),
    Detector("ACCOUNT_NUMBER", "Bank account number", PII_HIGH, 0.45, _rx(r"\d{9,18}")),
    Detector("PHONE", "Phone number (IN)", PII_MEDIUM, 0.9, _in_phone),
    Detector("PHONE_US", "Phone number (US)", PII_MEDIUM, 0.9,
             _rx(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]\d{4}")),
    Detector("EMAIL", "E-mail address", PII_MEDIUM, 0.98, _rx(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    Detector("UPI_ID", "UPI handle (VPA)", PII_MEDIUM, 0.85, _rx(r"[\w.\-]{2,}@[a-zA-Z]{3,}")),
    Detector("PERSON_NAME", "Person name", PII_MEDIUM, 0.5, _person_name),
    Detector("PINCODE", "PIN / ZIP code", QUASI, 0.4, _rx(r"[1-9]\d{5}|\d{5}(?:-\d{4})?")),
    Detector("IFSC", "IFSC branch code (public)", "", 0.95, _rx(r"[A-Z]{4}0[A-Z0-9]{6}")),
]}

# Detectors whose tag is decided by the column name rather than its values.
SEMANTIC = {
    "DOB": ("Date of birth", PII_MEDIUM),
    "ADDRESS": ("Postal address", PII_MEDIUM),
    "MONEY": ("Monetary amount", FINANCIAL),
    "CREDIT_SCORE": ("Credit score", FINANCIAL),
    "GENDER": ("Gender", QUASI),
    "CUSTOMER_ID": ("Customer key", PSEUDO),
    "IMMIGRATION": ("Residency / visa status", PII_MEDIUM),
    "CARD_EXPIRY": ("Card expiry (cardholder data)", PII_MEDIUM),
    "REFERENCE": ("Transaction / system reference", ""),
    "CODE": ("Internal code", ""),
}


def label_of(key: str) -> str:
    if key in DETECTORS:
        return DETECTORS[key].label
    if key in SEMANTIC:
        return SEMANTIC[key][0]
    return {"FREE_TEXT": "Free text with embedded PII"}.get(key, key)


def said(key: str | None) -> str:
    """A detector's name the way a person would say it mid-sentence: 'phone number', 'Aadhaar number'."""
    if not key:
        return "value"
    name = re.sub(r" \(.*\)| / .*", "", label_of(key))
    return name if re.match(r"[A-Z]{2}|Aadhaar|Indian", name) else name[0].lower() + name[1:]


def tag_of(key: str) -> str:
    if key in DETECTORS:
        return DETECTORS[key].tag
    if key in SEMANTIC:
        return SEMANTIC[key][1]
    return FREE_TEXT if key == "FREE_TEXT" else ""


# ---------------------------------------------------------------- column-name hints
# Legacy schemas abbreviate, mix languages (pita = father) and change case; normalise before matching.
NAME_HINTS: list[tuple[str, str]] = [
    (r"residency|visa|immigration", "IMMIGRATION"),
    (r"(^|_)(rrn|utr|ref|ref_no|txn_id|ticket_id|app_id|kyc_id|card_ref|tkt)($|_)", "REFERENCE"),
    (r"(^|_)(branch_code|branch|ifsc|region|code|status|type|network|variant|channel|category|priority|mode)$",
     "CODE"),
    (r"card_?(no|num|number)$|^cc_?num", "CARD_NUMBER"),
    (r"aadh?aa?r|(^|_)uid(_no)?$", "AADHAAR"),
    (r"(^|_)pan(_no|_num)?$", "PAN"),
    (r"(^|_)ssn$|social_?sec", "SSN"),
    (r"(^|_)(account_no|acct_no|acc_no|a_c_no|linked_acct|old_acct|acct)$|account_?num", "ACCOUNT_NUMBER"),
    (r"us_phone|phone_us", "PHONE_US"),
    (r"(^|_)(mob|mobile|mob_no|alt_mob|phone|phone_no|contact_no|tel)($|_)|mob_no$", "PHONE"),
    (r"e_?mail", "EMAIL"),
    (r"(^|_)(upi|vpa)(_id)?$", "UPI_ID"),
    (r"(^|_)(dob|dob_dt|birth|date_of_birth|birth_dt)($|_)", "DOB"),
    (r"addr|address|street", "ADDRESS"),
    (r"(^|_)(pincode|pin_code|pin|zip|us_zip|postal)($|_)", "PINCODE"),
    (r"(^|_)(gender|sex)$", "GENDER"),
    (r"(^|_)(cust_nm|customer_name|name_on_card|nominee_nm|pita_nm|mata_nm|father_nm|father_name|"
     r"mother_name|spouse_nm|holder_nm|full_name)$", "PERSON_NAME"),
    (r"(^|_)(customer_id|cust_id|cif|cif_id)$", "CUSTOMER_ID"),
    (r"credit_score|cibil", "CREDIT_SCORE"),
    (r"(bal|balance|amount|amt|limit|income|salary|outstanding|sanction|bal_after)($|_)|_inr$", "MONEY"),
]
_NAME_HINTS_RX = [(re.compile(p), k) for p, k in NAME_HINTS]


def name_hint(column: str) -> str | None:
    norm = re.sub(r"[^a-z0-9]+", "_", column.lower()).strip("_")
    for rx, key in _NAME_HINTS_RX:
        if rx.search(norm):
            return key
    return None


# ---------------------------------------------------------------- free-text entities
@dataclass(frozen=True)
class Entity:
    start: int
    end: int
    kind: str
    text: str

    @property
    def tag(self) -> str:
        return {"CARD_NUMBER": PII_HIGH, "AADHAAR": PII_HIGH, "PAN": PII_HIGH, "SSN": PII_HIGH,
                "ACCOUNT_NUMBER": PII_HIGH, "PHONE": PII_MEDIUM, "PHONE_US": PII_MEDIUM, "EMAIL": PII_MEDIUM,
                "UPI_ID": PII_MEDIUM, "PERSON_NAME": PII_MEDIUM, "DOB": PII_MEDIUM,
                "MONEY": FINANCIAL}.get(self.kind, PII_MEDIUM)


_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
# An Indian address ends in a six-digit PIN, a US one in a state and ZIP. It starts at a house number, with or without
# a cue, and may run over commas but not over the end of a sentence.
_ADDRESS = re.compile(
    r"(?i)(?<![\w/])((?:(?:h\.? ?no|flat|plot|house|door|shop|apt)\.? ?(?:no\.? ?)?)?\d[\w/-]{0,9},? (?=[^.\n]*[a-z]{3})"
    r"[^.\n]{6,100}?(?:(?<=[a-z] )[1-9]\d{5}|,? [a-z]{2} \d{5}))(?![\d-])")
_STREET = re.compile(r"(?i)\b(h\.? ?no|flat|plot|house|door|shop|apt|apartments?|road|rd|street|st|cross|lane|marg|path|nagar|"
                     r"colony|residency|heights|township|vihar|park|gardens?|enclave|extension|layout|sector|block|society|"
                     r"temple|floor|ave|avenue|blvd|drive|dr|way|ct)\b")
_TEXT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ADDRESS", _ADDRESS),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("UPI_ID", re.compile(r"(?<![\w.])[\w.\-]{2,}@[a-zA-Z]{3,}\b")),
    ("SSN", re.compile(r"(?<!\d)(?<!\d[ -])(?!000|666)\d{3}([- ])\d{2}\1\d{4}(?![ -]?\d)")),
    ("PAN", re.compile(r"\b[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]\b", re.I)),     # typed in lower case too
    ("CARD_NUMBER", re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")),
    ("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)|(?<![\w*])[xX*]{4}[ -][xX*]{4}[ -]\d{4}(?!\d)")),
    ("PHONE_US", re.compile(r"\+1[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]\d{4}")),
    ("PHONE", re.compile(r"(?<![\d+])(?:\+91[\s-]?|91[\s-]|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
    ("DOB", re.compile(r"(?i)\b(?:dob|d\.o\.b\.?|date of birth|born on|birth date)[\s:.-]*"
                       r"(\d{1,2}[\s/.-](?:" + _MONTHS + r"|\d{1,2})[\s/.-]\d{2,4}|\d{4}[\s/.-]\d{1,2}[\s/.-]\d{1,2})")),
    # the cue is often mistyped ("DpB 15-08-2005"); a full date from 1930 to 2009 in a note is nearly always a birth date
    ("DOB", re.compile(r"(?i)(?<![\d/.-])(\d{1,2}[\s/.-](?:" + _MONTHS + r"|\d{1,2})[\s/.-](?:19[3-9]\d|200\d))(?![\d/-])")),
    ("MONEY", re.compile(r"(?i)(?:rs\.?|inr|₹)\s?\d[\d,]*(?:\.\d+)?(?:/-)?|\b\d[\d,]{2,}(?:\.\d+)?/-")),
    ("ACCOUNT_NUMBER", re.compile(r"(?<![\d\w])\d{9,18}(?![\d\w])")),
]
_NAME_CUE = re.compile(
    r"(?:\b(?:cust(?:omer)?|holder|nominee|applicant|mr|mrs|ms|shri|smt|sri|dr)\.?:?\s+|"
    r"(?:joint|poa) holder:?\s+)((?:[A-Z][a-z]+)(?:\s+[A-Z][a-z]+){0,2})")
_SIGNOFF_NAME = re.compile(
    r"(?im)^(?:regards|thanks(?: (?:&|and) regards)?|thank you|warm regards|best regards|sincerely|"
    r"dhanyavaad|shukriya)[,.!]?\s*\n+\s*-?\s*((?:[A-Z][a-z]+)(?:\s+[A-Z][a-z]+){0,2})\s*$")
_AS_ROLE_NAME = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s+as\s+(?:the\s+|a\s+)?(?:nominee|joint holder|guarantor)\b")
_JSON_NAME = re.compile(r'"(?:\w*_)?(?:name|nm|naam)"\s*:\s*"([^"]{2,60})"', re.I)
_NAME_STOP = {"Called", "Verified", "Card", "Customer", "Team", "Hi", "Id", "The", "Pls", "Please", "Wants", "Ne",
              "Has", "Is", "Was", "Asked", "Said", "Not", "No", "Care", "Support", "Shared"}


_NAME_LEAD = re.compile(r"(?i)(?:\b(?:cust|customer|name|naam|nominee|guarantor|holder|mr|mrs|ms|shri|smt)\.?:?(?: is)?\s+"
                        r"|\n\s*-?\s*)$")


_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")      # D'Souza is one word


# Common Indian first names and surnames, for people the bank has never stored. Kept offline.
COMMON_NAMES = frozenset("""
    aarav aarti abhishek aditi aditya ajay akash akshay alok aman amit amrita anand ananya anil anita anjali ankit
    ankita anuj anushka aparna archana arjun arun asha ashish ashok ashwin ayesha bharat bhavna chandan deepak
    deepika dev dhruv dinesh divya farhan fatima gaurav gauri geeta girish gopal govind harish harsh hemant imran
    isha jaya jyoti kabir kajal kamal karan karthik kavita kavya kiran krishna kunal lakshmi lalit madhu mahesh
    manish manoj meena megha mohammed mohan mohit mukesh nandini naveen neeraj neha nikhil nisha nitin pallavi
    pankaj pooja pradeep prakash pramod pranav prashant preeti priya priyanka rahul raj rajesh rakesh ramesh rashmi
    ravi rekha ritu rohan rohit sachin sahil salman sameer sandeep sandhya sanjay santosh sarita sarthak seema
    shalini shankar shikha shreya shruti shubham simran sneha sonia suman sumit sunil sunita suresh swati tanvi
    tarun uma usha varun vidya vijay vikas vikram vinay vineet vinod vishal vivek yash zoya
    agarwal ahmed ali ansari arora bajaj banerjee basu bhat bhatt bhattacharya biswas bose chakraborty chatterjee
    chauhan chopra das dasgupta desai deshmukh deshpande dubey dutta fernandes garg ghosh gill goel gowda goyal
    gupta hegde hussain iyengar iyer jadhav jain jha joshi kapoor kaur khan khanna kulkarni kumar kumari mahajan
    malhotra mathew mehta menon mishra mittal mukherjee naidu nair narayan nayak pandey patel patil pawar pillai
    pinto prasad qureshi rajput rao rastogi rathore reddy roy saha sahoo sarkar saxena sen sethi shah sharma shetty
    shinde shukla siddiqui singh sinha soni sood srivastava subramanian thakur thomas tiwari tripathi trivedi
    varghese varma verma vyas yadav
""".split())


def name_words(full_names: Iterable[str]) -> frozenset[str]:
    """The words people's names are made of, learned from columns the scanner tagged as names."""
    return frozenset(w for n in full_names for w in _WORD.findall(n.lower()) if len(w) > 1)


def _known_names(text: str, names: frozenset[str]) -> Iterator[tuple[int, int]]:
    """Two or more known name words in a row, in any case, counting initials (MANI S); a single one only after a cue
    or on a line of its own."""
    run: list[re.Match[str]] = []
    for w in [*_WORD.finditer(text), None]:
        part = w and (w.group().lower() in names or re.fullmatch("[A-Z]", w.group()))
        if part and (not run or re.fullmatch(r"\.?[ \t]+", text[run[-1].end():w.start()])):
            run.append(w)
            continue
        if any(len(r.group()) > 1 for r in run):
            s, e = run[0].start(), run[-1].end()
            lead = _NAME_LEAD.search(text[:s])
            # "alone" tolerates punctuation and emoji after a sign-off name ("- Harish!!!", "Amit 😡")
            alone = lead and "\n" in lead.group() and re.match(r"[^\w\n]*(\n|$)", text[e:])
            if len(run) > 1 or alone or lead and "\n" not in lead.group():
                yield s, e
        run = [w] if w and part else []


def find_entities(text: str, names: frozenset[str] = frozenset()) -> list[Entity]:
    """Non-overlapping PII spans in a free-text value, earliest and most specific first."""
    if not text:
        return []
    found: list[Entity] = []
    taken = [False] * len(text)

    def claim(s: int, e: int, kind: str) -> None:
        if any(taken[s:e]):
            return
        for i in range(s, e):
            taken[i] = True
        found.append(Entity(s, e, kind, text[s:e]))

    for kind, rx in _TEXT_PATTERNS:
        for m in rx.finditer(text):
            s, e = m.span(1) if kind in ("DOB", "ADDRESS") else m.span()
            frag = text[s:e]
            if kind == "CARD_NUMBER" and not luhn_ok(digits_of(frag)):
                continue
            if kind == "ADDRESS" and not _STREET.search(frag):
                continue
            if kind == "PHONE" and not _in_phone(frag):
                continue
            claim(s, e, kind)
    if names:
        for s, e in _known_names(text, names):
            claim(s, e, "PERSON_NAME")
    for rx in (_SIGNOFF_NAME, _JSON_NAME, _AS_ROLE_NAME):
        for m in rx.finditer(text):
            if not _ORG_WORDS.search(m.group(1)) and m.group(1).split()[0] not in _NAME_STOP:
                claim(m.start(1), m.end(1), "PERSON_NAME")
    for m in _NAME_CUE.finditer(text):
        words = m.group(1).split()
        while words and words[-1] in _NAME_STOP:
            words.pop()
        if not words or words[0] in _NAME_STOP:
            continue
        s = m.start(1)
        claim(s, s + len(" ".join(words)), "PERSON_NAME")
    return sorted(found, key=lambda x: x.start)


_LEFT_NUMBER = re.compile(r"(?<![\w•])\d{6,}(?![\w•])")
_LEFT_NAME = re.compile(r"(?i)\b(?:my name is|mera naam|naam hai|s/o|d/o|w/o|c/o)\s+(?!\w?•)[a-z]{3,}")


def doubt(scrubbed: str) -> tuple[float, str] | None:
    """How sure is the scrubbing of this text? None when nothing looks left over, else a score and the reason."""
    score, why = 1.0, []
    if n := len(_LEFT_NUMBER.findall(scrubbed)):
        score -= min(0.45, 0.15 * n)
        why.append("a long number was left in" if n == 1 else f"{n} long numbers were left in")
    if _LEFT_NAME.search(scrubbed):
        score -= 0.25
        why.append("a word after a name cue was left in")
    if re.search(r"(?<!•)\w@\w", scrubbed):
        score -= 0.3
        why.append("something like an address with @ was left in")
    return (round(score, 2), " and ".join(why)) if why else None
