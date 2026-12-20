# Kavach, explained for the team

Read this before the pitch. All four of us should be able to answer "how does that work?" about any part, and point at the
file. Every number here is from the code or a test run on 18 December 2026.

## The 30-second answer

> Kavach sits between people and the bank's databases. A scanner reads every column once, headers and sample values, and
> tags what's private. When someone asks a question in SQL, Kavach parses it, refuses anything that isn't one read, traces
> every output column back to the table and column it came from, and runs it on a read-only connection. Then, for that
> person's role and purpose, it masks each column: partial, hashed, banded, redacted or scrubbed. It hides totals about fewer
> than 5 people, checks every clear cell against the identifiers the bank really stores, writes an audit entry without the
> values, and sends the answer. The data in the database is never changed. It works the same on SQLite, PostgreSQL and MySQL.

## The big picture

```
 Browser: React 19 + TypeScript, built by Vite                      frontend/src
   Cover (sign-in)  Ask  Catalog  Rules  Access  Audit  Proof        pages/
   all shared state in desk.tsx; the masks are drawn by toon/Value.tsx
          |
          |  JSON API, token in the Authorization header only
          v
 FastAPI app                                                        backend/kavach/api.py
   auth.py      who you are (TOTP for the Admin, temporary password + Admin's code for others)
   engine.py    the masking pipeline (below)       scanner.py + detectors.py   what is private
   breakglass.py  one value, two people           parity.py   same answer on every database
   risk.py      re-identification + oddness score  report.py   compliance report
   store.py     Kavach's own SQLite: catalog, policy, audit trail, grants, assignments, sign-in secrets
          |
          |  SQLAlchemy, one read-only connection pool per database   connectors.py
          v
 SQLite file        PostgreSQL 16         MySQL 8          (the bank's 9 tables, 129,260 rows, never written)
```

Python 3.12, FastAPI, SQLAlchemy 2, **sqlglot** (the SQL parser that does the heavy lifting), cryptography. Front end: React
19, TypeScript, Vite, a hand-written WebGL2 cloth. Ships as one Docker image (388 MB, runs as a non-root user).

## What happens at startup

`api.py` `_warm_up()`, in a background thread so the first request doesn't wait:
1. **Scan** every database that's online (`scanner.scan`) and save the findings in the catalog.
2. **Seal** every table: `connectors.fingerprint()` hashes every row with SHA-256 and adds the hashes up, so the order of rows
   doesn't matter. That's the baseline the Proof page compares against later.
3. Load the **known names** (every name word in the name columns) for scrubbing free text.
4. Load the **exit-check digests**: every stored card, PAN, Aadhaar, phone, email, account number, kept only as keyed hashes.

## The scanner (`scanner.py`, `detectors.py`)

- Takes a random sample of **600 rows per table**, and up to 200 non-empty values per column.
- Two kinds of evidence, combined as `1 - (1 - name score) x (1 - value score)`:
  - **Header**: `name_hint()` knows abbreviations, legacy names and Hinglish (`pita` = father, `mata` = mother, `naam` = name).
    A header alone is trusted 0.7 at most.
  - **Values**: patterns with checksums. Card numbers must pass **Luhn**. Aadhaar is checked with **Verhoeff** (reported, not
    required: the hackathon's fake Aadhaars all fail it on purpose). PAN by its `AAAAA9999A` shape. Phones, emails, UPI IDs,
    IFSC, PIN codes, dates of birth, money, gender codes, addresses, names.
- Confidence **0.6 or more: TAGGED**. **0.35 to 0.6: REVIEW**, a human decides on the Catalog page. Below: CLEAR.
- **Hidden cards**: one random number in ten passes Luhn by luck, so a column only counts as holding cards when at least 3
  values pass and at least half of the card-shaped ones do. That rule found 6,881 card numbers in `transactions.ref_no`.
- **Free text** (support tickets, notes): `find_entities()` finds cards, phones, PANs, emails and known names inside sentences.
- **Six tags**: `PII_HIGH` (government and payment IDs), `PII_MEDIUM` (names, contacts, date of birth),
  `FINANCIAL_CONFIDENTIAL` (balances, limits, income, scores), `QUASI_IDENTIFIER` (PIN code, gender: they identify in
  combination), `FREE_TEXT_PII`, `PSEUDONYMOUS_ID` (customer keys that link a person across tables).
- Result: **51 of 120 columns tagged in about 2 seconds** per database. The Catalog page streams it live (`/api/scan/stream`).

## One question, start to finish (`engine.run`)

This is the heart of it. The Ask page shows these stages with their timings: **parse, check, trace, run, mask**.

| # | Stage | File | What it does |
|---|---|---|---|
| 1 | **Purpose** | `purposes.py` | Every question says why: support call, KYC verification, counter service, branch review, fraud investigation, analytics, oversight. Each badge has its own list. A purpose can only take tags *away* from a role (DPDP Act section 6, purpose limitation). |
| 2 | **Parse** | `lineage.analyze` | sqlglot parses the SQL **in that database's own dialect**. Must be exactly one SELECT on the 9 bank tables. Refused: any write, DDL, `PRAGMA`, `SET`, a second statement, system tables, dangerous functions (`pg_read_file`, `load_extension`, `sleep`...), variables, non-literal `LIMIT`. |
| 3 | **Regenerate** | `lineage.py` | **What runs is rebuilt from the parse tree**, not the text the user typed: comments and tricks in the text are gone. `SELECT *` runs expanded, so column order can't drift. |
| 4 | **Trace** | `lineage._trace` | Every output column is followed through aliases, sub-queries, CTEs, UNIONs, CASE and functions back to `(table, column, aggregate?, unchanged?)`. Can't prove it? The answer is `None`, which means **redacted**. Unknown functions are untrusted unless listed in `_PURE_FUNCS`. |
| 5 | **Check** | `engine.guard` | `_column_uses` lists every place a column *steers* the answer without being shown: WHERE, ORDER BY, GROUP BY, JOIN. Analysts can't filter on identifying data. Nobody can sort by PII (a guess sorted in among real phones would reveal them). Support may look someone up by a *whole* value, which is noted, but not search inside it. Free text can be searched for words, not digits or `@`. |
| 6 | **Scope** | `scope.py` | For Support only: every bank table in the query is swapped for the same table cut down to the customers assigned to them, before any join or count. |
| 7 | **Run** | `connectors.py` | On a connection that is **read-only inside the database**: `PRAGMA query_only` (SQLite), `SET SESSION ... READ ONLY` (PostgreSQL, MySQL). 8-second timeout, 500 rows at most. |
| 8 | **Plan** | `engine.plan` | Per column: catalog tag x role gives the strategy (table below), the purpose may tighten it, **anything computed from a tagged column becomes redacted**, and when a column mixes several sources the strictest wins. |
| 9 | **Mask** | `masking.py` | Applies the strategy to each cell (table below). |
| 10 | **Small groups** | `engine._suppress`, `Groups` | A SUM or AVG is shown only if **at least 5 rows and 5 different people** stand behind it and **nobody holds over 60%**. Then rounded to 3 significant figures, so two totals that differ by one person don't reveal that person. COUNT needs 5 rows. |
| 11 | **Exit check** | `exitcheck.py` | Assumes steps 2 to 10 can be fooled. Every cell still in the clear is compared with keyed BLAKE2b digests of every identifier the bank stores, and with card (Luhn), PAN and SSN shapes. **One hit and the whole answer for that role is held**, and flagged. |
| 12 | **Risk** | `risk.py` | Re-identification meter: k-anonymity of what's shown, counted against the whole table. k = 1 means one row is one identifiable person. |
| 13 | **Audit** | `store.log`, `trail.py` | Who, when, role, purpose, outcome, which columns were masked, and the question's *shape* with every typed value replaced by `?`. Never the values, never database error text. |

Database error text goes to Admins only, because errors can quote stored values.

### Who sees what (default policy, `store.DEFAULT_POLICY`; an Admin can change it on the Rules page)

| Tag | Admin | Support | Analyst | Teller | Branch Manager |
|---|---|---|---|---|---|
| `PII_HIGH` | clear | partial `4111-XXXX-XXXX-1111` | hashed `tok_655eb4d0113d` | partial | partial |
| `PII_MEDIUM` | clear | partial `+91-XXXXXX1099` | redacted | partial | clear |
| `FINANCIAL_CONFIDENTIAL` | clear | partial | range `₹50K–1L` | partial | clear |
| `QUASI_IDENTIFIER` | clear | clear | generalized `122XXX` | clear | clear |
| `FREE_TEXT_PII` | clear | scrubbed (only the private words) | redacted | redacted | scrubbed |
| `PSEUDONYMOUS_ID` | clear | clear | hashed | clear | clear |

**Who each badge can reach** (`scope.py`, applied before anything runs): Admin and Analyst, every customer. Support, only
customers assigned to them, directly or through an open case. **Teller and Branch Manager, only customers whose home branch
is their own** (the `branch` column in `data/staff.csv`; no branch on file means no rows at all). Compare shows the
problem statement's three badges side by side (`store.COMPARED`).

Columns under REVIEW use the suggested tag for non-Admins; a column the scanner never saw counts as `PII_HIGH`.
So a scanner miss means *more* masking, not a leak.

### The masks (`masking.py`)

- **Partial**: keeps what a person needs to verify a caller: last 4 of a card, last 4 of a phone, the PAN's last letters,
  the year of birth.
- **Hashed**: `HMAC-SHA256(server secret, kind + normalised value)`, first 12 hex characters. Normalised first, so
  `+91 99999 62618` and `9999962618` give the same token. Same person, same token: analysts can still count, join and group.
  Without the secret it can't be reversed or guessed by hashing candidates.
- **Generalized**: money in bands (`₹50K–1L`), credit scores in bands (`650–749`), PIN codes cut to 3 digits (`122XXX`), dates of birth to a decade (`1980s`).
- **Redacted**: replaced with a label saying what was there, like `[CARD]`.
- **Scrubbed**: free text with only the private words covered. Cells it isn't sure about show how sure it is (`doubt()`).

## Break-glass (`breakglass.py`)

Support, a Teller or a Branch Manager asks to see **one field of one record**, with a written reason of at least 15
characters. An Admin approves or denies; a Branch Manager may also decide for **Tellers of their own branch, never for
themselves** (`may_decide`). If approved, the asker can reveal that one value for **15 minutes**, from its own endpoint. A grant **never** changes what a
query returns. Every step is audited with a keyed fingerprint of the record, not its key, and reasons are stored with
identifiers redacted. Support can only ask about assigned customers, checked when asking and again when revealing.

## Sign-in (`auth.py`)

- No demo mode. A username alone never signs anyone in.
- **Admin**: a 6-digit TOTP code from an authenticator app (standard RFC 6238: HMAC-SHA1, 30-second steps). The secret is
  stored encrypted (Fernet, key derived from the server secret). Each code works once.
- **Everyone else** (Support, Analyst, Teller, Branch Manager): a temporary password the Admin makes (12 characters, about 59 bits, stored as a salted **scrypt**
  hash, lasts 12 hours) **plus** the Admin's current code, which approves that one sign-in.
- Sessions are HMAC-signed tokens, sent only in the `Authorization` header. A token in a URL is refused, so it never lands in
  logs or browser history. Replacing or taking back a password ends that session at once.
- Five wrong codes from one address lock that username for 5 minutes from that address; 100 from anywhere lock it
  everywhere. So a stranger can't lock the Admin out.

## Parity (`parity.py`)

*Check every database* translates the question with sqlglot from one dialect to the others (syntax, column spellings, what
LIKE means), runs it on each under the same badge, and compares the **masked** answers.

## The seals (`connectors.fingerprint`, `/api/integrity`)

Each table's seal is the sum of a SHA-256 hash of every row, so it doesn't depend on row order. Taken at startup, checked on
the Proof page. If anything had changed a single row, the seal would break. This is how we *prove* "raw data untouched".

## Front end (`frontend/src`)

- `desk.tsx`: all shared state (badge, database, purpose, question, answer). Pages read only this.
- `pages/`: **Cover** (cloth and sign-in desk), **Ask** (question, Pipeline, Lineage, RiskMeter, Comic for Compare,
  RecordCard), **Catalog** (scanner results), **Rules** (policy), **Access** (passwords, break-glass, assignments),
  **Audit**, **Proof** (seals, compliance report).
- `toon/Value.tsx` draws every mask and gives it words for screen readers. `toon/Cloth.tsx` is the WebGL2 cloth.
- `Tour.tsx`: the 90-second tour. It presses the same buttons a person would.
- The page takes the badge's colour: Admin blue, Support orange, Analyst pink, Teller teal, Manager violet. Fonts are bundled, so it works offline.

## Running and shipping

- `scripts\start.ps1` starts PostgreSQL and MySQL in Docker (inside WSL) and the app on port 8765.
- `docker compose up` runs the whole stack. The Dockerfile builds the front end with Node, installs the engine in a virtual
  environment, and runs as user 1001.
- AWS: EC2 t3.micro in Mumbai (ap-south-1), image in ECR, SQLite only, plain HTTP. GitHub Actions CI runs the tests.
- Command line (`cli.py`): `kavach scan`, `query --as support`, `compare`, `parity`, `verify`, `enroll`, `audit-clean`.
- Postman: 29 requests, 51 checks.

## Tests (`backend/tests`)

**315 tests, all passing** on SQLite, PostgreSQL 16 and MySQL 8. Engine rules (`test_kavach.py`), databases, break-glass,
scores, report, CLI (`test_features.py`), sign-in and the red-team fixes (`test_hardening.py`), Tellers and Managers
(`test_branch.py`). The project rule: change
the engine only with a test that checks **what each role is shown**, on every database.

## Numbers to know by heart

| | |
|---|---|
| Data | 9 tables, 129,260 rows, 5,000 customers |
| Scanner | 120 columns, 51 tagged, about 2 seconds; 600-row sample; 6,881 cards found in `ref_no` |
| Databases | SQLite, PostgreSQL 16, MySQL 8 |
| Speed | 20 people for 2 minutes: 4,332 questions, 0 errors, about 40 ms typical, about 148 ms for the slowest 5% |
| Limits | 500 rows per answer, 8-second timeout |
| Small groups | 5 people, nobody over 60%, rounded to 3 figures |
| Break-glass | one field, one record, 15 minutes, 2 people |
| Sign-in | TOTP for the Admin; temporary passwords last 12 hours |
| Tests | 315 |
| Image | 388 MB, non-root; first page load 93 kB of JavaScript |

## Harder questions, with answers

**Why parse the SQL instead of using database views?** Views are per database and per column. They can't see that a card
number left through `substr()`, a CASE, a UNION or a sort. We do export views per role (`/api/views`) as a second layer.

**Why not rewrite the query to mask inside the database?** Masking in Python after the read gives one implementation for
three databases, and lets the exit check look at the real final cells. The database still does the heavy work: filtering,
joining, sorting.

**Can't someone trick the tracer?** That's what the exit check is for: it doesn't use the tracer at all. Also, anything the
tracer can't prove is redacted (fail closed), and unknown functions are untrusted.

**Is hashing reversible?** Not without the server secret: it's a keyed HMAC, not a plain hash, so nobody can hash all
possible phone numbers and match them.

**What's still possible?** Filtering by balance is allowed, so a patient user could narrow one down; it's in the audit trail
and raises their oddness score. Rounding is not differential privacy. Free-text scrubbing is best effort for names the bank
has never stored. We say all of this in the README.

**What would it take for production?** The bank's single sign-on instead of our sign-in, a SELECT-only database account,
HTTPS, and the catalog reviewed by a person. The engine doesn't change.

**Why not machine learning for detection?** Every tag must be explainable to an auditor: the Catalog shows the evidence,
like "header suggests a reference, but 6,881 of the sampled values are Luhn-valid card numbers". Rules with checksums are
also fast and give the same answer every time.

## Where to look for...

| Topic | File |
|---|---|
| Routes, startup | `backend/kavach/api.py` |
| The whole pipeline | `backend/kavach/engine.py` `run()` |
| Parsing, tracing, what's refused | `backend/kavach/lineage.py` |
| Detecting PII | `backend/kavach/scanner.py`, `detectors.py` |
| The masks | `backend/kavach/masking.py` |
| Second lock | `backend/kavach/exitcheck.py` |
| Support's assigned customers | `backend/kavach/scope.py` |
| What the audit keeps | `backend/kavach/trail.py`, `store.py` |
| Sign-in | `backend/kavach/auth.py` |
| The pages | `frontend/src/pages/` |
