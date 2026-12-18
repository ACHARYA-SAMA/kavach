#!/bin/bash
# Starts Kavach on a Mac: PostgreSQL from Homebrew, then the app on http://localhost:8765
#   scripts/start.sh            SQLite and PostgreSQL; the first run creates and loads PostgreSQL
#   scripts/start.sh --sqlite   SQLite only
# Once: brew install postgresql@16, and the setup in README.md. For MySQL as well, use docker compose.
set -euo pipefail
cd "$(dirname "$0")/.."
export KAVACH_BACKENDS=sqlite
if [ "${1:-}" != --sqlite ]; then
  export KAVACH_BACKENDS=sqlite,postgres LC_ALL=en_US.UTF-8      # Homebrew's PostgreSQL won't start without a locale
  bin=$(brew --prefix)/opt/postgresql@16/bin data=$PWD/.pgdata
  up() { "$bin/pg_ctl" -D "$data" -o "-p 55432 -k /tmp -c listen_addresses=127.0.0.1" -l "$data/server.log" -w start >/dev/null; }
  if [ ! -e "$data/loaded" ]; then
    echo "Creating PostgreSQL (first time only)..."
    "$bin/pg_ctl" -D "$data" -m immediate stop >/dev/null 2>&1 || true      # a first run that was cut short
    rm -rf "$PWD/.pgdata"
    "$bin/initdb" -D "$data" -U postgres --auth=trust -E UTF8 --locale=C >/dev/null
    up
    "$bin/psql" -h 127.0.0.1 -p 55432 -U postgres -qc "CREATE ROLE saffron LOGIN PASSWORD 'saffron_local_only'" -c "CREATE DATABASE saffron_bank OWNER saffron"
    for f in data/sql/postgres/*.sql; do PGOPTIONS="-c client_min_messages=warning" "$bin/psql" -h 127.0.0.1 -p 55432 -U saffron -d saffron_bank -qv ON_ERROR_STOP=1 -f "$f" >/dev/null; done
    touch "$data/loaded"
  elif ! "$bin/pg_ctl" -D "$data" status >/dev/null; then up; fi
fi
exec backend/.venv/bin/python -m uvicorn kavach.api:app --app-dir backend --port 8765
