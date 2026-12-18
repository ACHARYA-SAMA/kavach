# The account Kavach signs in with: it can read the bank's tables and nothing else. Run once, after the data is loaded.
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql ${MYSQL_HOST:+-h "$MYSQL_HOST" -P "$MYSQL_TCP_PORT"} -uroot <<SQL
CREATE USER 'kavach_reader'@'%' IDENTIFIED BY '${KAVACH_DB_PASSWORD:-reader_local_only}';
GRANT SELECT ON saffron_bank.* TO 'kavach_reader'@'%';
SQL
