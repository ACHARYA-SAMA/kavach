# Kavach — Smart Data Masking for PII Protection (BFSI-01)

## Why
Saffron Bank's database mixes clean columns, legacy names (`col_7`, `pita_nm`), and free text
written by people ("Called cust on 9000052135. Verified DOB 04 Dec 1965"). Internal users
query it directly. Kavach makes every query safe for the person running it, without touching
the stored data.

## Goals (from the published statement)
1. **Automated PII scanner** — scans column names *and* sampled values, tags fields
   (`PII_HIGH`, `PII_MEDIUM`, `FINANCIAL_CONFIDENTIAL`, `QUASI_IDENTIFIER`, `FREE_TEXT_PII`),
   with a confidence score and the evidence behind each tag.
2. **Dynamic masking engine** — one abstraction over SQLite, PostgreSQL and MySQL that
   intercepts a query, traces every output column back to its source column, and masks
   values by the caller's role at execution time. Raw tables are never written.
3. **Demo interface** — evaluators switch role (Admin / Support / Analyst) and watch the same
   query come back differently, live, with proof that the tables are unchanged.

## Non-goals
- Writing masked copies of the data (static masking). Masking happens on read only.
- Real authentication. Demo users come from `data/users.csv`; sign-in is a user picker.
- Write queries. Only `SELECT` / `WITH … SELECT` are accepted.

## Anti-goals (would be failure even if it "works")
- A role sees a raw value through a trick: `SELECT substr(card_no,1,19)`, `card_no || ''`,
  `SELECT * FROM (SELECT card_no …)`, `UNION`, aliases, CTEs, case games on `CARD_NO`.
- PII leaks through free text (tickets, notes, remarks, `extra_info`).
- The engine mutates the database.

## Approaches considered
| Approach | Trade-off | Verdict |
|---|---|---|
| **A. Proxy + result rewriting with SQL lineage** (parse with sqlglot, resolve each projection to source columns, execute read-only, mask values in the result) | One engine for every backend; catches derived expressions; masking logic lives in Python and is testable | **Chosen** |
| B. Per-role database views (`CREATE VIEW … CASE WHEN`) | Native, fast, but differs per dialect and needs DDL rights; free-text scrubbing in SQL is weak | Offered as an *export*: Kavach generates the view DDL per role/dialect for DBAs |
| C. Rewrite the SQL itself to wrap columns in masking functions | Masking runs in the DB, but needs UDFs in every engine and breaks on SQLite hashing | Rejected |

## How it works
- **Connectors**: SQLAlchemy Core URLs for `sqlite` (opened read-only), `postgresql`
  (`default_transaction_read_only`), `mysql` (`SESSION TRANSACTION READ ONLY`).
- **Scanner**: per column — name hints (multilingual/abbreviated: `mob`, `pita_nm`, `dob_dt`,
  `aadhaar`, `ssn`) + value detectors on a sample (Luhn-checked cards, Aadhaar 12-digit,
  PAN `AAAAA9999A`, SSN, Indian/US phone, email, UPI VPA, IFSC, account numbers, dates of birth,
  money). Score = blend of name and value evidence. Free-text columns are scanned for embedded
  PII hit rate. Results are cached as the "catalog"; an Admin can override any tag.
- **Policy**: matrix of tag × role → strategy. Strategies: `CLEAR`, `PARTIAL` (format-preserving,
  e.g. `4111-XXXX-XXXX-1111`), `REDACT`, `HASH` (keyed HMAC token, deterministic so analysts can
  still join/group), `GENERALIZE` (DOB → year, pincode → 3 digits, money → band), `NULL`.
  Detector-specific partial masks (Aadhaar `XXXX XXXX 1234`, email `g•••@domain`).
- **Engine**: parse → reject non-SELECT → qualify columns against the live schema → lineage of
  each output column → execute with row cap → mask per column by the strictest tag in its
  lineage → scrub free text → audit log entry. Aggregates (`COUNT`, `SUM`, `AVG`) over
  financial columns stay visible to Analysts (analytics need them); raw values do not.
- **Inference guard**: predicates on high-sensitivity columns (`WHERE card_no LIKE '4111%'`)
  are flagged for non-Admin roles and logged.
- **Integrity proof**: per-table fingerprint (row count + content hash) before and after each
  query; shown in the UI.
- **Audit**: every query, user, role, backend, masked columns, flags, duration.

## Interface
React console: Query workbench with role switcher and a three-role *side-by-side* mode; Scanner
view (tables → columns, tags, confidence, evidence); Policy matrix; Audit trail; Integrity panel;
backend switcher (SQLite / PostgreSQL / MySQL).

## Left to the builder
Exact detector thresholds, colours, animation, generated-view syntax per dialect.
