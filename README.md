# Kavach कवच

[![ci](https://github.com/ACHARYA-SAMA/kavach/actions/workflows/ci.yml/badge.svg)](https://github.com/ACHARYA-SAMA/kavach/actions/workflows/ci.yml)

**Kavach is a role-based data masking proxy.** It sits between a bank's staff and its databases, finds personal data on its own,
and masks every answer to fit who is asking and why. The stored data is never changed and never copied.

Built for **ZENITH '26, problem BFSI-01: Smart Data Masking System for PII Protection**, where it won. *Kavach* is Hindi for armour.

**Live:** https://kavach.3-108-119-191.sslip.io (all three databases). On a phone, open it and choose *Add to Home Screen*.

![The same customer seen by an Admin, a Support agent and an Analyst](docs/screenshots/after/04-compare.png)

## The problem

Bank staff and analysts query live customer data, and most can see far more than their job needs. Copying a masked database for
each team goes stale and is one more thing to leak. Masking by column name misses a PAN stored under `col_7`, and is beaten by
wrapping the column in a function.

## What was asked, and where it is

| BFSI-01 asks for | What Kavach does | Code | Proved by |
|---|---|---|---|
| **Automated PII scanner**: headers and sampled values, pattern matching, tags like `PII_HIGH` and `FINANCIAL_CONFIDENTIAL` | Background scan at startup. Tags 51 of 120 columns with a confidence score and written evidence | [`scanner.py`](backend/kavach/scanner.py), [`detectors.py`](backend/kavach/detectors.py) | `test_scanner_finds_pan_behind_meaningless_header`, `test_cards_in_a_reference_column_are_found_and_masked` |
| **Dynamic masking engine** on at least two databases, by role, at query time | One engine for SQLite, PostgreSQL 16 and MySQL 8. Traces each output column to its source, then masks | [`lineage.py`](backend/kavach/lineage.py), [`engine.py`](backend/kavach/engine.py), [`masking.py`](backend/kavach/masking.py) | `test_every_database_gives_the_same_masked_answer`, `test_support_sees_partial_analyst_sees_tokens` |
| **Roles**: Admin full, Support partial (`4111-XXXX-XXXX-1111`), Analyst redacted or hashed | Exactly that by default, editable per tag, plus Teller and Branch Manager | [`store.py`](backend/kavach/store.py) (`DEFAULT_POLICY`) | `test_partial_formats`, `test_branch.py` |
| **Raw data left intact** | Single SELECT only, read-only database sessions, and a fingerprint of every table | [`connectors.py`](backend/kavach/connectors.py) | `test_database_stays_intact`, `test_connections_are_read_only_without_the_parser` |
| **Interactive demonstration** | Web console, command line, Postman collection, OpenAPI page at `/docs` | [`frontend/`](frontend), [`cli.py`](backend/kavach/cli.py) | [Screenshots](docs/screenshots/after), `test_cli_masks_like_the_api` |

## Check it in two minutes

No Docker, database server or sign-in needed: the SQLite bank is in the repo. Needs Python 3.11 or newer.

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -c constraints.txt -e ".[dev]"

.venv/bin/kavach scan                 # tags every column and says why
.venv/bin/kavach compare              # one customer as Admin, Support and Analyst
.venv/bin/kavach query --as analyst "SELECT substr(CARD_NO, 1, 19) AS harmless FROM cards LIMIT 3"   # an attack: redacted
.venv/bin/kavach query --as analyst "DELETE FROM customers"                                          # refused
.venv/bin/kavach verify               # a fingerprint of all nine tables
.venv/bin/python -m pytest -q         # the test suite
```

On Windows use `.venv\Scripts\` instead of `.venv/bin/`. `kavach compare` prints:

```
field         Admin             Support           Analyst
customer_id   CIF-007IS5OP      CIF-007IS5OP      tok_9f41988f5697
cust_nm       Sukhwinder Gill   S▓▓▓ G▓▓▓         [PERSON_NAME]
mob_no        +91-9999981099    +91-▓▓▓▓▓▓1099    [PHONE]
dob_dt        1982-09-25        1982-▓▓-▓▓        [DOB]
pan_no        OFSPG0000G        ▓▓▓▓▓▓000G        tok_170ac324f68d
aadhaar_no    2511 2909 9946    ▓▓▓▓ ▓▓▓▓ 9946    tok_0468dd0e4685
```

## How it works

```mermaid
flowchart LR
  Q[Your SQL] --> P[Read<br/>parse in the database's grammar]
  P --> C[Check<br/>one SELECT, bank tables, no guessing]
  C --> T[Trace<br/>every column back to its table]
  T --> R[Run<br/>read-only connection]
  R --> M[Mask<br/>tag x role x purpose]
  M --> X[Exit check<br/>no known identifier in clear]
  X --> A[Answer]
  S[(Scanner)] -- tags --> M
  C -. stopped .-> D[(Audit trail)]
  X -. held .-> D
  A --> D
  R <--> DB[(SQLite, PostgreSQL, MySQL)]
```

1. **Read and check.** [sqlglot](https://github.com/tobymao/sqlglot) parses the SQL in the database's own dialect. Anything but
   one SELECT on the nine bank tables is refused. What runs is rebuilt from the parse tree, never the typed text.
2. **Trace.** Every output column is followed through aliases, sub-queries, CTEs, unions and functions to the column it came from.
   If it can't be traced, it is redacted.
3. **Scope.** For Support, Teller and Manager, every table is cut down to the customers they may see before any join or total.
4. **Mask.** The column's tag and the person's role pick the rule. The stated purpose can only make it stricter.
5. **Exit check.** Clear cells are compared with keyed digests of the identifiers the bank stores. One match holds the answer.

**Built with:** Python, FastAPI, sqlglot and SQLAlchemy; React, TypeScript and Vite. Kavach keeps its own tags, rules, approvals
and audit trail in a separate SQLite file, never in the bank's tables.

## How the scanner decides

It uses rules, not a machine-learning model, so every tag comes with a reason an auditor can read, the same data gets the same
treatment, and no customer data leaves the machine.

- **Header:** known names, abbreviations and Hinglish (`pita_nm` is a father's name).
- **Values:** patterns over a random sample, with a Luhn check for cards, so a random 16-digit reference isn't called a card.
- **Both together** give a confidence score. 0.60 or more is tagged; 0.35 to 0.60 goes to a person and stays masked until then.
- **Free text** is searched inside each sentence, for names and addresses too.

| Tag | Covers | Columns |
|---|---|---|
| `PII_HIGH` | Card, Aadhaar, PAN, SSN, account number | 8 |
| `PII_MEDIUM` | Name, phone, email, address, birth date, card expiry, visa status | 15 |
| `FINANCIAL_CONFIDENTIAL` | Balances, amounts, limits, income, credit score | 10 |
| `QUASI_IDENTIFIER` | PIN or ZIP code, gender | 3 |
| `FREE_TEXT_PII` | Notes, tickets and references with any of the above inside | 8 |
| `PSEUDONYMOUS_ID` | Customer ID | 7 |

On this data the sample is enough to tag `transactions.ref_no`, whose header says "reference", and a PAN behind `col_7`. Counting the whole
column afterwards, `ref_no` holds 6,881 valid card numbers.

## Who sees what

| Tag | Admin | Support | Analyst | Teller | Manager |
|---|---|---|---|---|---|
| `PII_HIGH` | full | partial | hashed | partial | partial |
| `PII_MEDIUM` | full | partial | redacted | partial | full |
| `FINANCIAL_CONFIDENTIAL` | full | partial | range | partial | full |
| `QUASI_IDENTIFIER` | full | full | range | full | full |
| `FREE_TEXT_PII` | full | scrubbed | redacted | redacted | scrubbed |
| `PSEUDONYMOUS_ID` | full | full | hashed | full | full |
| **Whose records** | all | assigned customers | all | own branch | own branch |

*Partial* is `4111-XXXX-XXXX-2521`. *Hashed* is `tok_655eb4d0113d` (HMAC-SHA256 with a secret key), the same for the same value, so
counts still work. *Range* is `₹50K–1L` or `122XXX`. *Scrubbed* covers only the private words inside a sentence.

## What makes it different

- **It follows the value, not the column name.** Renaming a card number, or wrapping it in `substr`, doesn't unmask it.
- **It counts people, not rows.** A sum or average is released only if at least 5 different people contribute and no one holds
  more than 60% of it. One person repeated 60 times is still one person.
- **A second lock at the exit**, built separately from the tracer, on the assumption that the tracer can be fooled.
- **It covers insiders.** Tellers and Managers reach only their own branch, Support only assigned customers.
- **Break-glass, with two people.** To see one hidden value, someone gives a reason and another person allows it for 15 minutes. A
  Manager decides for Tellers of the same branch, never for themselves.
- **Purpose, not just role.** Each question says why it's asked, after the purpose limitation in India's DPDP Act 2023.
- **It says what's left to risk.** A meter shows how many of the 5,000 customers still fit each row shown.
- **The audit trail can't leak.** It keeps who, when, why and the outcome. Typed values become `?`.

## Run the web console

Needs Node 22 or newer as well.

```bash
cd backend && python3 -m venv .venv && .venv/bin/python -m pip install -c constraints.txt -e ".[dev]" && cd ..
npm --prefix frontend ci && npm --prefix frontend run build
KAVACH_BACKENDS=sqlite backend/.venv/bin/python -m uvicorn kavach.api:app --app-dir backend --port 8765
```

Open http://localhost:8765. **Windows:** the same installs with `py -3.13 -m venv .venv`, `.venv\Scripts\python.exe` and `npm.cmd`,
then `powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -SqliteOnly`. Leave out `-SqliteOnly` for all three databases
(needs Docker inside WSL and the `.env` file below).

**Mac, with PostgreSQL too:** `brew install postgresql@16`, then `scripts/start.sh`.

**All three databases, in Docker:**

```bash
cp .env.example .env      # then set KAVACH_SECRET to the output of: openssl rand -hex 32
docker compose up -d --build
docker compose exec app kavach enroll arman      # the one-time setup code for signing in, below
```

The first start loads the data into both servers (1 to 3 minutes).

**On a public server:** add `KAVACH_HOST=<a name that points at the server>` to `.env` (no domain? `<ip-with-dashes>.sslip.io`
works), open ports 80 and 443, and start it with Caddy in front, which gets the HTTPS certificate itself:
`docker compose -f compose.yaml -f compose.cloud.yaml up -d --build`.

### Signing in

Five accounts, in `data/staff.csv`:

| Account | Role | Signs in with |
|---|---|---|
| `arman` | Admin | his username and the six digits on his authenticator app |
| `support` | Support | a temporary password Arman makes, **and** the six digits on Arman's **Kavach approvals** entry at that moment |
| `analyst` | Analyst | the same |
| `teller` | Teller | the same. Sees only their own branch's customers, partly masked |
| `manager` | Branch Manager | the same. Sees only their own branch, and approves their own Tellers' requests to see one value |

A username alone never gets anyone in, and there is no demo mode.

1. **Once, on the laptop:** from `backend`, run `.venv/bin/kavach enroll arman` (`.venv\Scripts\kavach` on Windows). It prints a one-time setup code (15
   minutes). On the sign-in page choose **Admin**, then *First time here? Set up your authenticator*, type `arman` and the code,
   and scan the QR code with Google or Microsoft Authenticator. Scan it on a second phone too, in case
   one is lost.
2. **Arman signs in** with `arman` and the six digits his phone shows.
3. On **Access**, Arman presses *Add Kavach approvals to my authenticator* and scans that code too, once. It is a second entry whose
   codes only approve other people. His own sign-in code is never read out: whoever heard it could sign in as him.
4. Also on **Access**, he makes a temporary password for each of the others (it lasts 12 hours and is shown
   once), and presses *Give Support every open case*: Support only ever sees customers assigned to them.
5. **Someone else signs in:** *Sign in someone else* in the top bar, or on another device. Choose **Temporary password**,
   type the username, the password, and the six digits on Arman's *Kavach approvals* entry right now. The top bar switches between
   everyone signed in here. Sessions belong to that browser tab and end when it closes.
6. Making a new password, or *Take it back*, signs that person out at once. Every sign-in is in the audit trail, with who
   approved it.

## A five-minute tour

The front page starts under a cloth printed with masked values. Grab it and pull: it stretches, tears and falls. Or press
**Let it drop**, or any key. Behind it is the sign-in desk.

**Before the judges arrive:** sign Arman in on the demo laptop, and scan his QR code on a second phone while it is on screen: one
lost phone otherwise locks everyone out. Sign the others in too for steps 3, 4, 6 and 7, and press *Give Support
every open case*. Keep a recording of the demo on the laptop.

**Only have 90 seconds, or no phone at hand?** As Arman, press **Show me around** (or *Take the tour* at the bottom of any page).
It needs only the Admin signed in, because *Compare three badges* masks one real answer for every role. It runs offline.

1. As **Arman** (Admin), under *See the masking*, choose *One customer, every identifier*. Everything shows. (A few Aadhaar
   numbers say "stored like this": the bank's own records hold them cut short.)
2. **Compare three badges**: one record as a comic strip, as the Admin, Support and an Analyst would see it. Arrow keys turn to
   the next customer.
3. Sign the **Support desk** in. The same question comes back partial, for assigned customers only: PAN `XXXXXX000G`,
   `+91-XXXXXX1099`, `1982-XX-XX`. For a card, choose *Cards, expiry and limits*: `5105-XXXX-XXXX-6791`.
4. Sign the **Analytics desk** in. Names and phones are redacted, PAN and Aadhaar become hashed tokens, PIN codes keep three
   digits.
5. **Check every database**: the same question on all three, the same masked answer.
6. As Support, click any masked value and **Ask to see** it, with a reason. Arman allows it on the **Access** page. Support sees
   that one field for 15 minutes, and the **Audit** page records every step.
7. **The branch.** As the Teller, ask to see one PAN. Switch to the **Manager**, allow it on *Access*, and switch back. Neither can
   reach a customer of another branch.
8. *Try to break it*. As Support or the Analyst: hide a card in a function, repeat one person 60 times to fake a crowd,
   sort a guess in among real phone numbers, delete everything.
9. **Catalog**: Kavach found 6,881 card numbers in `transactions.ref_no`, whose header says "reference", and a PAN behind
   `col_7`. Press *Scan again* to watch it look.
10. **Proof**: try to change the data, then check that all nine seals are unbroken.

**Other commands:**

```
kavach parity --as analyst "SELECT ..."       every database, same answer?
kavach enroll arman                           one-time setup code for the Admin's authenticator
kavach audit-clean [--apply]                  rewrite audit entries written before values were scrubbed
```

**Postman**: import `frontend/public/kavach.postman_collection.json` and run the folders in order (29 requests, 51 checks). The
first folder signs everyone in: type the six digits on Arman's authenticator into `arman_code`, and those on his *Kavach approvals*
entry into `approval_code` and `approval_code_2`, just before each request. `node scripts/run_postman.mjs` skips that folder, makes its
sessions with the server's secret instead, and runs the other 40 checks.

## Speed

Measured on a laptop with `scripts/load_test.py`: 20 people asking at once for 2 minutes, answers of up to 200 rows, masking
included: 4,332 questions, no errors.

| | Typical answer | Slowest 5% take over |
|---|---|---|
| SQLite | 37 ms | 148 ms |
| PostgreSQL | 40 ms | 140 ms |
| MySQL | 40 ms | 148 ms |

A full scan of 120 columns takes about 2 seconds per database. The first page load is about 100 kB of JavaScript.

## Security model and limits

What non-Admins can't do, with tests for each (`backend/tests`):

- Run anything but one SELECT on the nine bank tables. Connections are read-only in the database as well.
- See a computed version of a protected value (`substr`, `CASE`, arithmetic, a union with literals): it is redacted.
- Learn it from a blank cell or an error either. `CASE WHEN pan_no LIKE 'O%' THEN 1 END` is never computed for them: Kavach
  replaces it before the database sees it, so a right guess looks exactly like a wrong one.
- Learn a hidden value by filtering, sorting, grouping, joining on an expression, `LIMIT`, `INTERSECT` or window functions.
  Support and branch staff may look someone up by a whole value they type out: 3 values a query, 20 such queries in 15 minutes, each
  noted in the audit trail. Values worked out inside the query are refused, because joined-up letters would try every PAN at once.
- Spell out a name from free text. Only everyday words can be searched for, never names, digits or pieces of words.
- Read a value from the number of rows. Table functions and `VALUES` lists are refused.
- Match a hidden column with one they can see (`dob_dt = opened_on`). Hidden columns link only to columns that are hidden too.
- Get anything out of a function Kavach doesn't know: its output is redacted.

What is still possible, on purpose or by nature:

- A column the scanner judged harmless is shown in clear. The exit check catches stored identifiers in it, but not names. An Admin
  can retag any column.
- Branch staff can still browse their own branch, masked. Every question is logged and unusual use raises a score, but nothing
  locks them out automatically yet. No software stops someone photographing a screen.
- The lookup limits slow guessing down; they don't end it. A masked birth date shows the year, so someone patient could still find
  the day in a couple of hours, leaving a trail of lookups.
- Any role can filter and sort by balances and PIN codes, so a patient user can bracket one. The audit trail shows it.
- Totals are rounded to 3 significant figures. That blunts comparing two totals, but it is not differential privacy.
- Free-text scrubbing is best effort. On this data no full name stored in a name column survives; a name the bank has never
  stored could. Doubtful cells show how sure Kavach is.
- The exit check can tell someone who guesses a complete identifier that it exists, at the cost of a blocked answer and a red
  flag in the audit trail.
- The Admin signs in with a TOTP code from an authenticator app (the secret is stored encrypted with a key derived from
  `KAVACH_SECRET`, each code is accepted once, and five wrong tries from one address lock that address out
  for five minutes, so a stranger can't easily lock the Admin out). Everyone else needs a temporary password (stored as a salted
  scrypt hash, 12 hours) and a code from the Admin's separate approvals entry, which approves that one sign-in. Signing out ends the
  session on the server. So does replacing or taking back a temporary password. For real use, put Kavach behind your SSO.
- With Docker, Kavach reads the bank as `kavach_reader`, an account that can only `SELECT`. The other ways of starting it use the
  database owner's account by default, in read-only sessions: set `KAVACH_PG_URL` and `KAVACH_MYSQL_URL` to a reading account.
- There is no HTTPS of its own. Everything listens on 127.0.0.1; put a TLS proxy in front before anyone else connects.
  `compose.cloud.yaml` does that with Caddy, which gets the certificate itself.
- Session tokens travel only in the `Authorization` header. A request with a token in its address is refused, so tokens stay
  out of server logs and browser history. The report and the scan stream are fetched with the header too.
- Rule and tag changes, assignments, new passwords, sign-ins and failed sign-ins are in the audit trail too, so an Admin can't loosen a
  rule unseen.
- The audit trail and the compliance report keep who, when, what kind of question, the purpose and the outcome. Values typed
  into a query become `?`, a query refused before it could be read is kept as a fixed note, a database's own error text is not
  kept, break-glass records appear as keyed fingerprints and reasons with identifiers redacted. Entries written before this
  are withheld when shown; [docs/audit-retention.md](docs/audit-retention.md) has the cleanup plan.
- Support reads only assigned customers, and Tellers and Managers only their own branch: every bank table in a query is cut down
  to them before anything is joined, counted or totalled, and break-glass checks the assignment when asking and again when showing. The
  re-identification meter is left out for them, because it counts whole tables.
- The exported database views are a second layer, not a replacement: views can't trace queries or scrub text.

The compliance report (Proof page, as an Admin) maps all this to the DPDP Act and Rules, RBI directions, PCI DSS, GDPR and HIPAA.
It is a working aid, not a certificate.

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q     # tests for PostgreSQL and MySQL skip if they aren't running
node scripts/run_postman.mjs                    # from the repo root, with the app running: 40 checks
node scripts/shots.mjs out scripts/audit.json   # contrast, names, sizes and overflow on every page
```

[CI](.github/workflows/ci.yml) lints the code, checks it and its packages for known weaknesses (ruff, bandit, pip-audit, npm audit), runs
451 tests against live SQLite, PostgreSQL 16 and MySQL 8 as an account that can only read, builds the console, builds the Docker image and runs the Postman collection against it.

| File | Covers |
|---|---|
| [`test_kavach.py`](backend/tests/test_kavach.py) | Scanner, masks, and the attacks: each known way to trick the engine is a test |
| [`test_features.py`](backend/tests/test_features.py) | The three databases agree, break-glass, scores, report, command line |
| [`test_hardening.py`](backend/tests/test_hardening.py) | Sign-in, audit trail, Support's assigned customers |
| [`test_leaks.py`](backend/tests/test_leaks.py) | Answers that leak without being shown: blank cells, errors, row counts, guessed values, weak secrets |
| [`test_audit.py`](backend/tests/test_audit.py) | What our own security audit found: hidden columns matched with visible ones, purpose rules, sessions, odd input |
| [`test_branch.py`](backend/tests/test_branch.py) | Teller and Manager limits, and who may approve whom |

## Repo map

| Path | What's in it |
|---|---|
| `backend/kavach/` | The engine, API and command line. Start with `engine.py`, then `lineage.py` |
| `backend/tests/` | The tests above |
| `frontend/src/` | The console: `pages/` for screens, `toon/` for the drawn parts |
| `data/` | The synthetic bank (SQLite file, and SQL for PostgreSQL and MySQL), the staff file |
| `scripts/` | Start script, load test, Postman, screenshots and accessibility audit |
| `docs/` | Design notes, audit retention plan, pitch and its decks, codebase guide for the team, architecture diagram, screenshots |
| [`SECURITY.md`](SECURITY.md) | What is protected from whom, where each control lives, known limits |

## What's next

Automatic lockouts when someone's score is high, the viewer's name watermarked on every page, and single sign-on.

All data is synthetic, from the ZENITH '26 problem pack. Never call or message any phone number in it.
