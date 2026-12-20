# Security

Kavach is a hackathon prototype on synthetic data. It has been attacked by its own authors, not by an outside auditor.

## Reporting a problem

Please don't describe a working attack in a public issue. Open an issue that only says you found something, and a maintainer will
arrange a private way to share it.

## What is protected, and from whom

| Threat | Control | Code | Tests |
|---|---|---|---|
| Staff see more than their job needs | Masking by tag, role and purpose on every answer | `engine.py`, `masking.py`, `purposes.py` | `test_kavach.py` |
| A query disguises a value (alias, function, sub-query, UNION) | Every output column is traced to its source; untraceable means redacted | `lineage.py` | `test_kavach.py` |
| A query guesses a value (blank cells, errors, row counts, sorting, matching, generated lists) | Such expressions never reach the database; lookups need whole typed values and run out | `lineage.py`, `engine.py` | `test_leaks.py`, `test_audit.py` |
| The tracing is fooled | Independent check of every clear value before it leaves | `exitcheck.py` | `test_exit_check_holds_a_result_when_lineage_is_fooled` |
| A total describes one person | At least 5 people, none holding over 60%, rounded | `engine.py` | `test_kavach.py`, `test_audit.py` |
| Staff read other people's customers | Every table cut down to assigned customers or the own branch | `scope.py` | `test_hardening.py`, `test_branch.py` |
| SQL changes or injects anything | One SELECT, regenerated from its parse tree, in a read-only session; a SELECT-only account with Docker | `lineage.py`, `connectors.py`, `data/sql/*/03_reader.sh` | `test_connections_are_read_only_without_the_parser` |
| Stolen or guessed sign-ins | TOTP, temporary passwords with a separate approval code, lockout, sessions ended on the server | `auth.py`, `api.py` | `test_hardening.py`, `test_audit.py` |
| The audit trail leaks, or an Admin acts unseen | No values are kept; rule, tag, password and assignment changes are recorded | `trail.py`, `api.py` | `test_hardening.py`, `test_audit.py` |
| One request hangs the server | Limits on time, rows, value size, nesting and request size | `connectors.py`, `lineage.py`, `api.py` | `test_leaks.py`, `test_audit.py` |

## Known limits

- **No HTTPS of its own.** Everything listens on 127.0.0.1. Put a TLS proxy in front before anyone else connects
  (`compose.cloud.yaml` adds Caddy).
- **Patient guessing is slowed, not ended.** Balances and PIN codes can be filtered by anyone who may ask about them. A masked birth date
  shows its year, and the day can be found in a couple of hours of logged lookups.
- **A complete identifier can be tested for existence** through the exit check, at the cost of a held answer and a red flag.
- **Totals are rounded, not differentially private.** Two overlapping totals can narrow down one person's share.
- **The scanner can miss things.** It has no pattern for passport, voter ID, driving licence or GST numbers (none are in this data), and a
  name in a column wrongly judged harmless would show. An Admin can retag any column.
- **The Admin sees everything,** as the problem statement asks. Whoever holds `KAVACH_SECRET` can make sessions.
- **The API description at `/docs` is public** on purpose, for evaluators. It holds no data.
- **Wrong tries are counted in one process.** Several workers would need a shared counter.
