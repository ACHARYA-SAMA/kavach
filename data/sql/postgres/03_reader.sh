# The account Kavach signs in with: it can read the bank's tables and nothing else. Run once, after the data is loaded.
psql -v ON_ERROR_STOP=1 -v pw="${KAVACH_DB_PASSWORD:-reader_local_only}" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE ROLE kavach_reader LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE CREATE, TEMPORARY ON DATABASE saffron_bank FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO kavach_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO kavach_reader;
ALTER ROLE kavach_reader SET default_transaction_read_only = on;
SQL
