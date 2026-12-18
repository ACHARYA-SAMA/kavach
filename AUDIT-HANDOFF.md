# Audit handoff (19 December 2026), branch `audit-fixes`

Delete this file before merging to `main`: the repository is public and the judges' AI will read it.

## Where things stand

Branch `audit-fixes`, cut from `main` at `521aa81` (PR #7). Nothing is merged and no PR is open.

Checked on the Windows laptop with SQLite, PostgreSQL 16 and MySQL 8 all live:

- `pytest`: 402 passed, 1 skipped (the skip is a Unix-permissions test on Windows).
- `npm run build`: clean (type-check included).
- `ruff check backend`: passes, with the new config in `backend/pyproject.toml`.
- `bandit -r backend/kavach -ll`: no issues.
- `npm audit`: 0 vulnerabilities.

The audit had six reviewers: Codex (`gpt-6.3-astra`, high reasoning) plus five Claude agents covering the engine, auth/API, detection, judge-readiness and the frontend. The engine red-team and the auth/API agents were stopped before they finished, and their findings are not acted on yet (see "Still to do").

## What changed, and why

### Security

1. **The approval code was the Admin's sign-in code (critical).**
   - The problem: a Teller who was read Arman's six digits to approve their own sign-in could use them to sign in as Arman instead.
   - The fix: approval codes now come from a second authenticator entry, **"Kavach approvals"**. Its secret is derived from the Admin's secret (`auth.approval_secret`), and its QR is on the Access page (`GET /api/totp/approvals`, Admin only).
   - **Before the demo, Arman must sign in, open Access, click "Add Kavach approvals to my authenticator" and scan the QR.** From then on, read staff the codes on that entry. His sign-in code no longer approves anyone.
   - Tests: `test_hardening.py::test_a_code_read_out_to_approve_someone_cannot_sign_in_as_the_admin` and `test_only_an_admin_gets_the_approvals_qr...`.
2. **After a sign-out, the next person on the device could see the Admin's unmasked answer.** Answers are now tied to whoever asked (`desk.tsx`). The fallback to another badge's view is gone (`Ask.tsx`), and pages remount per user (`App.tsx`).
3. **Tokens and typed SQL were kept in `localStorage`.** They now live in `sessionStorage`, so they end when the browser closes, and the SQL is cleared at the last sign-out. `scripts/shots.mjs` was updated to match.
4. **The purpose rule now covers free text and totals.**
   - Names, phones and e-mails found inside free text follow the purpose (`engine.text_rules`).
   - Money totals are held back when the purpose doesn't need money (KYC, for example).
5. **Small-group totals counted accounts as people.** `transactions` is now resolved to the account's owner (`lineage.whose`, `engine._person_keys`), so 5 accounts of one customer count as 1 person.
6. **Lower-case PANs in support tickets reached Support in full (60 rows).** The PAN patterns are now case-insensitive (detector, free text and exit check).
7. **The exported database views (`views.py`) were weaker than the engine.**
   - Columns under review or never scanned were shown raw; they are now protected like in the engine.
   - The unkeyed md5/SHA2 tokens were reversible (a card number was recovered in 28 s); views now redact instead.
   - Partial masks showed whole short surnames; they don't any more.
   - SQLite rounded money wrongly (`ROUND(x,-3)` doesn't round in SQLite); it now uses `ROUND(x/1000.0)*1000`.
8. **Masks that gave values away by their shape.**
   - Name partials are now a fixed `R•••`, so the mask no longer shows the name's length.
   - Residency status partial is `••••`.
   - "X as nominee" names are now caught.
9. **Other security fixes.**
   - The signing-key file is written atomically, and an empty or short key stops the server.
   - The wrong-try counter is protected by a lock.
   - Year-first dates of birth after a DOB cue are now caught.
   - A scan cut short by a restart is now finished before anyone queries (`api._scanned`).
   - A revoked break-glass value disappears from the record card at once.

### Crashes and correctness

- An unfinished quote in SQL gave a 500; it is now refused with `PARSE_ERROR` (`lineage.py` catches `SqlglotError`).
- Non-ASCII digits in a code gave a 500; that is now just a wrong code.
- Parity with no database online gave an `IndexError`; it now returns a clear answer.
- The integrity check and `kavach verify` now notice a dropped or added table.
- `@app.on_event` was replaced with `lifespan` (removes the deprecation warning).
- The frontend no longer shows `[object Object]` for validation errors.
- "Copy SQL" now works over plain HTTP.
- The Rules page no longer breaks when the staff file has no Teller or Manager.
- The SQL editor now has a visible focus outline.

### Repo hygiene

- Added a `[tool.ruff]` config, with each ignored rule given a reason.
- Applied ruff's safe fixes (imports, typing).
- Each of bandit's B608 lines is marked `# nosec B608  # reason` after checking (names are quoted, values are bound).
- Removed the dead `NOT_PERSON`.
- `pytest.raises(Exception)` now matches the read-only error.
- The Postman wording was regenerated (`python scripts/make_postman.py`).

New regression tests are in `backend/tests/test_audit.py`. 21 of them fail on the old code.

## Still to do, in priority order

1. **AWS http://3.108.119.191 doesn't answer** (timed out on 80 and 8765). Start the EC2 instance. To ship these fixes there, rebuild and push the image (CLAUDE.md "Status").
2. **Update the docs for the approvals entry.**
   - `README.md`: lines ~167, ~175 and ~227 still say "the six digits on Arman's authenticator" for staff sign-in.
   - `CLAUDE.md` and `AGENTS.md`: lines 24 and 125 say the same (keep the two files identical).
   - Update the test count everywhere it appears (402 with all three databases).
   - Note that sessions now end when the browser closes.
3. **Finish the security review.**
   - Rerun the engine red-team (it was stopped): try to get PII out as Analyst, Support, Teller and Manager with real queries.
   - Rerun the auth/API audit. Its unfinished list, which you should verify before fixing:
     - Typed text may reach the audit trail or report through some fields.
     - Sign-out doesn't end the session on the server (add a revocation list).
     - Some endpoints let an unauthenticated caller burn memory or CPU.
     - Break-glass reasons keep the record key in clear.
     - `/api/audit?limit=-1` lifts the 1000-row cap (clamp it to `max(1, …)`).
     - `/docs` is public.
     - A few security headers are missing.
4. **Codex findings not fixed yet.**
   - `compose.yaml` gives the app the PostgreSQL superuser; make a SELECT-only user.
   - README Docker sign-in: use `docker compose exec app kavach enroll arman`, not the host CLI.
   - README: say "51 checks in the collection, 40 automated", not "51 checks".
   - README: say the 6,881 card numbers come from a full-column count, not from the 600-row scanner sample.
5. **Repo items for an automated judge.**
   - Add `SECURITY.md`.
   - Add a `LICENSE` (the owner picks which).
   - In CI: add `pip install ruff && ruff check backend`, and install with `-c backend/constraints.txt`.
   - Move `actions/*` to versions that don't run on Node 20.
6. **Detection gaps (medium; not seen in this data).**
   - No detector for passport, voter ID, driving licence or GSTIN.
   - With a neutral column name, DOB, address and money columns go untagged.
   - Sparse free text under 3% PII is left untagged.
   - The exit check only matches whole cells.
   - DOB cues with typos (6 rows) aren't caught.
   - Unicode and zero-width digits get past the patterns.
7. **Decide on the three untracked files** (`docs/architecture.html`, `docs/codebase-guide.md`, `docs/Kavach_Round1_TeamGNG.pptx`): commit them or leave them out.

## Commands

```powershell
git fetch; git switch audit-fixes
cd backend; .venv\Scripts\python.exe -m pytest -q        # needs start.ps1 for PostgreSQL/MySQL, else SQLite only
npm.cmd --prefix frontend run build
```

When the docs are updated, open a PR from `audit-fixes` into `main`, wait for CI, delete this file, then merge.
