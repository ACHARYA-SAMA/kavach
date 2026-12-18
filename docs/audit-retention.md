# What the audit trail keeps, and cleaning up older entries

## What is written down

Every question, refusal, break-glass step, sign-in, failed sign-in and Admin change (rules, tags, assignments, passwords) is one row in `audit` (in `backend/state/kavach_state.db`, never committed).

| Kept | Not kept |
|---|---|
| who, role, when, which database | values typed into a query: each becomes `?` (`trail.statement`) |
| the shape of the query: tables, columns, operators | a query refused before it could be read: a fixed note instead (`trail.WITHHELD`) |
| outcome, rows returned, which columns were masked | a database's own error text, which can quote stored values: code `DB_ERROR` and a fixed sentence |
| the purpose, if it is one Kavach knows | a purpose that isn't one: an empty purpose, not the text sent |
| flag codes, and messages Kavach writes from fixed wording and schema names | messages for any other code: a fixed sentence per code (`trail.FIXED`) |

Break-glass (`breakglass` table):

- The record key is kept only while the request can still be used (pending, or approved and not expired). It is dropped when
  the request is denied, revoked or runs out. A keyed fingerprint (`key#…`, HMAC with `KAVACH_SECRET`) stays, so an auditor can
  see that two requests were about the same record without seeing which.
- The reason and the Admin's note are stored with the record key, every identifier and every known name
  taken out (the free-text scrubber).
- The audit trail names the field and the fingerprint, never the key or the reason.

`GET /api/audit`, `GET /api/breakglass` and the compliance report all read through the same rules.

## Entries written before this

Rows written before scrubbing existed have `scrubbed = 0`. They are not deleted and not changed by an upgrade. Every read
passes them through `trail.older()` first, so the console, the API and the report show them only in the scrubbed form: query
values replaced (or the whole query withheld if it can't be parsed), flag messages replaced, unknown purposes dropped, and for
break-glass rows the reason withheld and the key hidden once the request is over. Nothing about them can be shown again as it
was.

The original text is still in the state file until an operator cleans it up.

## Cleanup plan

1. Decide whether your retention rules require the original rows. If they do, stop Kavach and copy
   `backend/state/kavach_state.db` to encrypted storage that only your auditors can open, with a date to destroy it.
2. Count what would change. Nothing is modified:

   ```
   kavach audit-clean
   ```

3. Rewrite the older rows in place. Every entry stays, with its time, user, outcome and flag codes. Only the values inside go:

   ```
   kavach audit-clean --apply
   ```

4. Run `kavach audit-clean` again: it should report 0 and 0.
5. Start Kavach. Destroy the copy from step 1 on the date you set.

Nothing in the console or the API can wipe the audit trail.
