# Kavach: handoff for AI IDEs (Claude Code, Cursor, Copilot, Codex)

Read this first. `README.md` is for people; `docs/design-v3.md` is the visual design; `docs/design.md` is the original one.
`AGENTS.md` is an identical copy of this file: change both.

## What this is

Hackathon entry for **ZENITH '26, BFSI-01: Smart Data Masking System for PII Protection**
(https://www.zenith2k26.tech/problem-statements/?id=BFSI-01). Fictional Saffron Bank, synthetic data, 9 tables, 129,260 rows.
Judged on: an automated PII scanner, a masking engine on at least two databases, and an interactive demo.

## Status (20 December 2026)

Kavach won BFSI-01 at ZENITH '26. Done and checked on the Windows laptop:
- Live at https://kavach.3-108-119-191.sslip.io: EC2 t3.small in ap-south-1 (Elastic IP 3.108.119.191), the full compose
  stack (all three databases) behind Caddy with a Let's Encrypt certificate (`compose.cloud.yaml`, `Caddyfile`). Only 80 and
  443 are open; the server's `.env` in `/opt/kavach` has its own secrets. Installable on a phone (`frontend/public/manifest.json`).
  Python versions pinned in `backend/constraints.txt`.
- Engine, API, CLI: 451 tests pass with SQLite, PostgreSQL 16 and MySQL 8 all live.
- Branch staff (`teller`, `manager`): only customers whose home branch is the `branch` column of `data/staff.csv`. A Manager
  decides break-glass requests of Tellers in the same branch, never their own (`breakglass.may_decide`). Compare stays at the
  problem statement's three roles (`store.COMPARED`).
- No demo mode. Five accounts in `data/staff.csv`: `arman` (Admin) signs in with
  an authenticator (set up with `kavach enroll arman`); everyone else signs in with a 12-hour temporary password Arman
  makes on the Access page plus the code on Arman's second authenticator entry, **Kavach approvals** (QR on the Access page, `auth.approval_secret`).
  His sign-in code never approves anyone. Several people can be signed in in one browser tab; the top bar switches, and the
  sessions end with the tab. Tokens only in the Authorization header; the audit trail and report keep no values
  (`trail.py`, `docs/audit-retention.md`); Support limited to assigned customers (`scope.py`).
- Front page: a WebGL cloth printed with masked values hangs over the sign-in desk; grab it and it tears (`toon/Cloth.tsx`).
  Motion across every page, all of it off under reduced motion (`styles/motion.css`).
- Docker image builds (388 MB, non-root) and the full compose stack runs; parity holds inside it.
- Console redesigned as "the Masking Machine" (the owner rejected a graph-paper, handwriting version as AI slop); before and
  after images in `docs/screenshots/`. Judge-walkthrough findings fixed. The 90-second tour (`Tour.tsx`) runs
  with only the Admin signed in: it shows the other roles through Compare.
- Postman collection (29 requests, 51 checks; the sign-in folder needs codes by hand), load test, accessibility audit script, CI workflow.

Not done:
- A native phone app: the console is the phone app (Add to Home Screen).
- An outside security audit. Our own passes (18 and 19 December) ran on SQLite and PostgreSQL, with MySQL through the tests. Everything
  they found is fixed and tested, or listed in `SECURITY.md`.

## Commands

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1                # databases in WSL Docker + app on :8765
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -SqliteOnly
scripts/start.sh [--sqlite]                                               # Mac: SQLite and Homebrew PostgreSQL
docker compose -f compose.yaml -f compose.cloud.yaml up -d                # on the server: adds Caddy and HTTPS (KAVACH_HOST in .env)
cd backend; .venv\Scripts\kavach enroll arman                             # one-time setup code for Arman's authenticator
cd backend; .venv\Scripts\kavach audit-clean [--apply]                    # rewrite audit rows written before scrubbing
cd backend; .venv\Scripts\python.exe -m pytest -q                         # Mac and Linux: .venv/bin/python
npm.cmd --prefix frontend run build                                       # type-check and build; served from frontend/dist
npm.cmd --prefix frontend run dev                                         # :5173, proxies /api to :8765
node frontend/art/build.mjs                                               # redraws every illustration into src/art/*.svg
node scripts/run_postman.mjs
node scripts/shots.mjs <outDir> scripts/shots.json                        # screenshots; audit.json audits every page
backend\.venv\Scripts\python.exe scripts\load_test.py --users 20 --seconds 120   # writes data/performance.json
python scripts/make_postman.py                                            # rewrites the collection
```

Screenshot, audit and Postman scripts make sessions with the server's secret (`scripts/session.mjs`) and hand Support the
open cases first; run them against a throwaway state folder if the real audit trail matters.

Docker runs inside WSL (Ubuntu-22.04, as root). WSL stops when idle and the databases with it; `start.ps1` keeps it awake.

## Layout

```
backend/kavach/
  api.py         routes, startup thread (scan, seals, known names and identifiers), static console; refuses ?token=
  auth.py        sessions, TOTP codes, setup codes, encrypted secrets, temporary passwords (scrypt), wrong-try lockout per address
  trail.py       what the audit trail may keep: query shape with ? for values, fixed messages, record fingerprints
  scope.py       every bank table cut down to the Support user's assigned customers
  lineage.py     parse, refuse, trace every output column, list everything a column steers (_column_uses), build the
                 hidden group counts and the per-person check query
  engine.py      guard -> run -> plan per role and purpose -> mask -> suppress small groups -> exit check -> diary
  exitcheck.py   second lock: clear cells against keyed digests of the identifiers the bank stores, and card/PAN/SSN shapes
  purposes.py    why a question is asked; only ever narrows
  breakglass.py  one field, one record, 15 minutes, two people; a separate door, never a looser query
  risk.py        k-anonymity of a shown result against the whole table; explainable oddness score per user
  parity.py      translate a query between databases, compare the masked answers
  scanner.py detectors.py   tags from headers and values; text patterns, name words, addresses, doubt()
  masking.py connectors.py store.py auth.py settings.py views.py report.py cli.py
backend/tests/   test_kavach.py (engine), test_features.py (databases, break-glass, scores, report, CLI),
                 test_audit.py (the 19 December audit), test_branch.py (Tellers and Managers), test_leaks.py (blank cells, errors, row counts, guessing, weak secrets)
frontend/art/    iso.mjs (colour isometric kit), machine.mjs (the hero), spots.mjs (one picture per page), build.mjs
frontend/src/
  desk.tsx       all shared state: badge, database, purpose, question, answer. Pages and the tour use only this
  Tour.tsx       the 90-second tour, Admin only; every stop calls the same actions a person would
  toon/          Value.tsx (how each mask is drawn and read aloud), Dhaal.tsx (mascot, six moods), Portrait.tsx (people),
                 shapes.tsx (Sheet, Pipe, Wave), Stage.tsx (coloured page top), bits.tsx (buttons, chips, notices),
                 Cloth.tsx (WebGL2 cloth over the front door, tears, falls), Code.tsx (six code boxes, countdown, QR)
  pages/         Cover (sign-in desk: Admin or temporary password, cloth print), Ask (Pipeline, Lineage, RiskMeter, Comic, RecordCard),
                 Catalog, Rules, Access (break-glass, setup codes, assignments), Audit, Proof
  styles/        base, parts, screens, door (front door), motion (every animation, all off under reduced motion)
  presets.ts     the ready-made questions, per dialect (cards needs "CARD_NO" quoted in PostgreSQL)
```

## How the engine decides (keep these)

1. `lineage.analyze` parses in the database's dialect: exactly one SELECT, the 9 tables only, no table functions, variables,
   reused names in WITH, or non-literal LIMIT. **What runs is regenerated from the parse tree**, without comments; a query with
   `*` runs in its expanded form so column order can't differ from the analysis.
2. Each output column is traced to `(table, column, agg, direct)`. Untraceable means `None`, which means redacted. Functions
   sqlglot doesn't know are untraceable unless in `_PURE_FUNCS`; so is a recursive CTE reading itself.
3. Tag x role gives the strategy, then the purpose may only tighten it. For non-Admins REVIEW columns use the suggested tag and
   uncatalogued ones count as PII_HIGH. Admins always see everything.
4. **Anything computed from a tagged column is redacted** for non-Admins.
   What is computed from identifying data or free text, at any level, is replaced by NULL before the query runs
   (`lineage._blank`) and shown as redacted: whether it came back empty or failed would already answer a guess.
5. SUM/AVG over a plain column of a base table is released only if 5 rows, 5 people in every joined table, and 5 people
   *contributing* stand behind it, and nobody holds over 60% (`_check_query`, `Groups.too_small`). Then rounded to 3 figures.
   COUNT needs 5 rows. Totals inside sub-queries are masked; plain inner counts under 5 are hidden.
6. `_column_uses` lists every place a column steers a result without being shown. Analysts can't filter on identifying data;
   Support and branch staff may look up whole values typed as text (`MAX_TYPED` a query, `MAX_LOOKUPS` in 15 minutes, noted), never
   values worked out in the query, and not search inside them. Sorting by PII is blocked (Support may sort by a plain
   contact column). Free text is searchable only for
   everyday words (`common_words`), not names, digits or `@`. Table functions, UNNEST and VALUES are refused: row counts leak. A hidden
   column links only to columns hidden from the same role (`_links`): equality with a visible one would show it.
7. The exit check assumes 1 to 6 can be fooled. Keep it independent of lineage.
8. Database error text goes to Admins only. Connections are read-only in the database.
9. Break-glass returns one value from its own endpoint. Never let a grant change what a query returns.
10. Support queries run with every bank table replaced by the same table cut down to assigned customers
    (`Scope.restrict`), counted and checked queries too. A table that can't be tied to a customer and holds tagged columns is
    refused. Tellers and Managers get the same treatment by home branch; no branch on file means no rows. Break-glass checks the assignment before any lookup and again at reveal.
11. Nothing the user typed or a database said is written to the audit trail: `Store.log` stores `trail.statement(sql)` (values and
    made-up names replaced) and
    `trail.flags()`. Rows with `scrubbed = 0` go through `trail.older()` on every read.
12. A username alone never signs anyone in. Admins: authenticator code. Everyone else: temporary password plus a code
    from an Admin's approvals entry (`/api/login`). Signing out ends the session on the server (`signed_out`). A session from a temporary password is checked against the password on every request.

Change the engine only with a test that asserts on **what the role is shown**, on every database that applies.
Known names and identifiers are read once per process: restart after a bulk load.

## Config

| Variable | Default | |
|---|---|---|
| `KAVACH_SECRET` | file in `backend/state/` | signs sessions and tokens, encrypts authenticator secrets; keep stable and secret; under 16 characters or the example value is refused |
| `KAVACH_USERS_CSV` | `data/staff.csv` | who works here; the tests use the organisers' `data/users.csv` instead |
| `KAVACH_BACKENDS` | `sqlite,postgres,mysql` | |
| `KAVACH_PG_URL` | `postgresql+psycopg://saffron:saffron_local_only@127.0.0.1:55432/saffron_bank` | |
| `KAVACH_MYSQL_URL` | `mysql+pymysql://saffron:saffron_local_only@127.0.0.1:53306/saffron_bank?charset=utf8mb4` | |
| `KAVACH_MAX_ROWS` / `KAVACH_STATEMENT_TIMEOUT_MS` | 500 / 8000 | |

Never commit `.env` or `backend/state/`. Never call or message any phone number in the data.

## Design rules

Flat colour, thick ink, real illustration; tables and controls stay crisp. The page wears the colour of the badge (Admin blue,
Support orange, Analyst pink; text versions `#1F57D6`, `#B34700`, `#A01F73` are validated for colour blindness). Say things in the
problem statement's words: `PII_HIGH`, partial, redacted, hashed, `4111-XXXX-XXXX-1111`. Baloo 2, Figtree, Spline Sans Mono,
self-hosted: the demo must work offline. No handwriting fonts, paper textures or wobbly frames. Every mask has words for screen
readers, every animation a still version. Run `scripts/audit.json` after UI changes.
