# Kavach कवच

**One question. Three badges. Three different answers.** A bank's private data goes in; what comes out depends on who's asking,
and the stored data never changes.

Built for ZENITH '26, problem BFSI-01 (Smart Data Masking System for PII Protection). *Kavach* is Hindi for armour. The robot is
Dhaal (ढाल, shield).

![Dhaal, the Masking Machine: cards go in on a belt and three versions come out through three pipes](docs/screenshots/after/01-front-door.png)

![The same customer seen by an Admin, a Support agent and an Analyst](docs/screenshots/after/04-compare.png)

| What the problem asks for | Where to see it |
|---|---|
| **Automated PII scanner** that tags fields from headers and sampled values | **Catalog** page, `kavach scan`. 51 of 120 columns tagged in about 2 seconds, at startup, in the background |
| **Dynamic masking engine** on at least two databases, by role, raw data untouched | **Ask** page, `kavach query`. SQLite, PostgreSQL 16 and MySQL 8, with a button that proves they agree |
| **Interactive demo** where evaluators switch roles | Web console (sign each role in, switch in the top bar), command line, Postman collection, OpenAPI page |

## Who signs in, and how

Five accounts, in `data/staff.csv`:

| Account | Role | Signs in with |
|---|---|---|
| `arman` | Admin | his username and the six digits on his authenticator app |
| `support` | Support | a temporary password Arman makes, **and** the six digits on Arman's authenticator at that moment |
| `analyst` | Analyst | the same |
| `teller` | Teller | the same. Sees only their own branch's customers, partly masked |
| `manager` | Branch Manager | the same. Sees only their own branch, and approves their own Tellers' requests to see one value |

A username alone never gets anyone in, and there is no demo mode.

1. **Once, on the laptop:** from `backend`, run `.venv\Scripts\kavach enroll arman`. It prints a one-time setup code (15
   minutes). On the sign-in page choose **Admin**, then *First time here? Set up your authenticator*, type `arman` and the code,
   and scan the QR code with Google or Microsoft Authenticator. Scan it on a second phone too if someone else should be able to
   approve sign-ins.
2. **Arman signs in** with `arman` and the six digits his phone shows. He can stay signed in.
3. On **Access**, Arman makes a temporary password for the Support desk or the Analytics desk (it lasts 12 hours and is shown
   once), and presses *Give Support every open case*: Support only ever sees customers assigned to them.
4. **Someone else signs in:** *Sign in someone else* in the top bar, or on another device. Choose **Temporary password**,
   type `support` or `analyst`, the password, and the six digits on Arman's phone right now. Arman stays signed in; the top
   bar switches between everyone signed in on this device.
5. Making a new password, or *Take it back*, signs that person out at once. Every sign-in is in the audit trail, with who
   approved it.

## Five minutes for judges

The front page starts under a cloth printed with masked values. Grab it and pull: it stretches, tears and falls. Or press
**Let it drop**, or any key. Behind it is the sign-in desk.

**Before the judges arrive:** sign Arman in on the demo laptop, and scan his QR code on a second phone while it is on screen: one
lost phone otherwise locks everyone out. Sign Support and the Analyst in too if you want steps 3, 4 and 6, and press *Give Support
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
7. *Try to break it*. As Support or the Analyst: hide a card in a function, repeat one person 60 times to fake a crowd,
   sort a guess in among real phone numbers, delete everything.
8. **Catalog**: Kavach found 6,881 card numbers in `transactions.ref_no`, whose header says "reference", and a PAN behind
   `col_7`. Press *Scan again* to watch it look.
9. **Proof**: try to change the data, then check that all nine seals are unbroken.

## What makes it different

- **It follows the value, not the name.** Every output column is traced through aliases, sub-queries, CTEs, unions and functions
  to the table it came from. *How each column got here* shows the path.
- **It counts people, not rows.** A sum or average is released only if at least 5 different people contribute and no one holds
  most of it.
- **A second lock at the exit.** Before anything leaves, every clear cell is compared with the identifiers the bank really
  stores. If the tracer were ever fooled, the whole answer is held.
- **Purpose, not just role.** Each question says why it's asked. A purpose can only take away. (DPDP Act 2023, purpose limitation.)
- **Break-glass** for one field of one record, with a reason, a second person and a clock.
- **It measures what's left.** The re-identification meter says how many of the 5,000 customers still fit each shown row.
- **It reads Hinglish.** `pita_nm` is a father's name. Names, addresses, cards and phones are covered inside sentences, using the
  name words the bank already stores.

## Run it

**Windows**, first time (Python 3.11 or newer, Node 22 or newer):

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd ..\frontend
npm.cmd ci
npm.cmd run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -SqliteOnly
```

Leave out `-SqliteOnly` for all three databases (needs Docker inside WSL and a `.env` file, below). Open http://localhost:8765.

**Mac or Linux**: the same steps with `python3 -m venv .venv` and `.venv/bin/python`, then
`KAVACH_BACKENDS=sqlite backend/.venv/bin/python -m uvicorn kavach.api:app --app-dir backend --port 8765`.

**Everything in Docker**:

```bash
cp .env.example .env      # then set KAVACH_SECRET to a long random string
docker compose up -d --build
```

The first start loads the data into both servers (1 to 3 minutes).

**Command line** (after the install above, from `backend`, as `.venv\Scripts\kavach` or `.venv/bin/kavach`):

```
kavach scan                                   tag every column
kavach query --as support "SELECT * FROM cards LIMIT 5"
kavach compare                                one record, three badges
kavach parity --as analyst "SELECT ..."       every database, same answer?
kavach verify                                 are the seals unbroken?
kavach enroll arman                           one-time setup code for the Admin's authenticator
kavach audit-clean [--apply]                  rewrite audit entries written before values were scrubbed
```

**Postman**: import `frontend/public/kavach.postman_collection.json` and run the folders in order (29 requests, 51 checks). The
first folder signs everyone in: type the six digits on Arman's authenticator into `arman_code`, `approval_code` and
`approval_code_2` just before each request. `node scripts/run_postman.mjs` skips that folder and makes its sessions with the
server's secret instead.

## How it works

```mermaid
flowchart LR
  Q[Your SQL] --> P[Read<br/>parse in the database's grammar]
  P --> C[Check<br/>one SELECT, bank tables, no guessing]
  C --> T[Trace<br/>every column back to its table]
  T --> R[Run<br/>read-only connection]
  R --> M[Mask<br/>catalog tag x role x purpose]
  M --> X[Exit check<br/>no known identifier in clear]
  X --> A[Answer]
  S[(Scanner)] -- tags --> M
  C -. stopped .-> D[(Audit trail)]
  X -. held .-> D
  A --> D
  R <--> DB[(SQLite, PostgreSQL, MySQL)]
```

| Rule | Looks like | Default for |
|---|---|---|
| partial | `4111-XXXX-XXXX-2521` | Support: identifiers, contact details, money |
| hashed | `tok_655eb4d0113d`, the same for the same value, so joins and counts still work | Analyst: identifiers, customer keys |
| range | `₹50K–1L`, `122XXX` | Analyst: money, PIN codes |
| redacted | a black bar saying what was there | Analyst: names, contacts, free text |
| scrubbed | only the private words inside a sentence are covered | Support: free text |

## Speed

Measured on a laptop with `scripts/load_test.py`: 20 people asking at once for 2 minutes, answers of up to 200 rows, masking
included: 4,332 questions, no errors.

| | Typical answer | Slowest 5% take over |
|---|---|---|
| SQLite | 37 ms | 148 ms |
| PostgreSQL | 40 ms | 140 ms |
| MySQL | 40 ms | 148 ms |

A full scan of 120 columns takes about 2 seconds per database. The first page load is 93 kB of JavaScript.

## Security model and limits

What non-Admins can't do, with tests for each (`backend/tests`):

- Run anything but one SELECT on the nine bank tables. Connections are read-only in the database as well.
- See a computed version of a protected value (`substr`, `CASE`, arithmetic, a union with literals): it is redacted.
- Learn a hidden value by filtering, sorting, grouping, joining on an expression, `LIMIT`, `INTERSECT` or window functions.
  Support may look someone up by a whole value, which is noted in the audit trail.
- Trust an unknown function: its output is redacted.

What is still possible, on purpose or by nature:

- Any role can filter and sort by balances, so a patient user can bracket one. The audit trail shows it.
- Totals are rounded to 3 significant figures. That blunts comparing two totals, but it is not differential privacy.
- Free-text scrubbing is best effort. On this data no full name stored in a name column survives; a name the bank has never
  stored could. Doubtful cells show how sure Kavach is.
- The exit check can tell someone who guesses a complete identifier that it exists, at the cost of a blocked answer and a red
  flag in the audit trail.
- The Admin signs in with a TOTP code from an authenticator app (the secret is stored encrypted with a key derived from
  `KAVACH_SECRET`, each code is accepted once, five wrong tries lock the username for five minutes). Everyone else needs a
  temporary password (stored as a salted scrypt hash, 12 hours) and the Admin's code at that moment, which approves that one
  sign-in. A session from a temporary password ends the moment the password is replaced, taken back or runs out; the Admin's
  own session can't be ended early before its 12 hours. For real use, put Kavach behind your SSO and give it a SELECT-only
  database account.
- Session tokens travel only in the `Authorization` header. A request with a token in its address is refused, so tokens stay
  out of server logs and browser history. The report and the scan stream are fetched with the header too.
- The audit trail and the compliance report keep who, when, what kind of question, the purpose and the outcome. Values typed
  into a query become `?`, a query refused before it could be read is kept as a fixed note, a database's own error text is not
  kept, break-glass records appear as keyed fingerprints and reasons with identifiers redacted. Entries written before this
  are withheld when shown; [docs/audit-retention.md](docs/audit-retention.md) has the cleanup plan.
- Support reads only assigned customers: every bank table in a query is cut down to them before anything is
  joined, counted or totalled, and break-glass checks the assignment when asking and again when showing. The
  re-identification meter is left out for them, because it counts whole tables.
- The exported database views are a second layer, not a replacement: views can't trace queries or scrub text.

The compliance report (Proof page, as an Admin) maps all this to the DPDP Act and Rules, RBI directions, PCI DSS, GDPR and HIPAA.
It is a working aid, not a certificate.

## Tests

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q      # 303 tests; those for PostgreSQL and MySQL skip if they aren't running
cd ..
node scripts/run_postman.mjs               # needs the app running
node scripts/shots.mjs out scripts/audit.json   # contrast, names, sizes and overflow on every page
```

All data is synthetic, from the ZENITH '26 problem pack. Never call or message any phone number in it.
