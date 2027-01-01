#!/bin/sh
# =============================================================================
# infra/mysql/bootstrap.sh - idempotent schema bootstrap for the Dokploy stack
#
# Runs as the one-shot `db-init` service on EVERY deploy:
#
#     mysql (healthy) -> db-init -> freeradius -> backend -> frontend
#
# WHY THIS EXISTS
#   The official MySQL image only executes /docker-entrypoint-initdb.d/* while
#   it is initialising an EMPTY /var/lib/mysql. A volume that was initialised
#   once - or initialised while the init folder was not bind-mounted - never
#   runs those scripts again. That is exactly how a deployment ends up with
#   `(1146) Table 'hotspot.kubifa.admin_users' doesn't exist`, and why the only
#   previous cure was `docker compose down -v`.
#
#   Every statement in 01-radiusschema.sql / 02-hotspot.kubifa-extension.sql is already
#   idempotent (CREATE TABLE IF NOT EXISTS, plus a guarded ALTER for
#   branches.device_status), so re-applying them on every boot is safe and
#   repairs an empty, partial or drifted schema without deleting the volume.
#
# CREDENTIALS
#   Schema work runs as the APPLICATION account (MYSQL_USER) - the same account
#   the backend already uses, so if the API can connect, this script can create
#   tables. Creating the `radius` FreeRADIUS account needs the global CREATE
#   USER privilege, which the official image only exposes over the unix socket
#   for root@localhost; that step therefore runs only when root is reachable
#   over TCP, and otherwise prints the two-command fallback.
# =============================================================================
set -eu

DB="${MYSQL_DATABASE:-hotspot.kubifa}"
HOST="${MYSQL_HOST:-mysql}"
PORT="${MYSQL_PORT:-3306}"
DIR="${BOOTSTRAP_DIR:-/bootstrap}/init"

: "${MYSQL_USER:?set MYSQL_USER}"
: "${MYSQL_PASSWORD:?set MYSQL_PASSWORD}"

mysql_app() {
	mysql --protocol=TCP --host="$HOST" --port="$PORT" \
		--user="$MYSQL_USER" --password="$MYSQL_PASSWORD" "$DB" "$@"
}

mysql_root() {
	mysql --protocol=TCP --host="$HOST" --port="$PORT" \
		--user=root --password="${MYSQL_ROOT_PASSWORD:-}" "$@"
}

# ---------------------------------------------------------------- 1. wait ---
# `depends_on: service_healthy` already gates us, but a mysql restart can still
# race with the first attempt, so retry briefly instead of failing the deploy.
i=0
until mysql_app -e 'SELECT 1' >/dev/null 2>&1; do
	i=$((i + 1))
	if [ "$i" -gt 60 ]; then
		echo "db-init: FATAL: cannot reach $HOST:$PORT as '$MYSQL_USER' on '$DB'" >&2
		exit 1
	fi
	echo "db-init: waiting for MySQL ($i/60)"
	sleep 2
done
echo "db-init: MySQL reachable on $HOST:$PORT as $MYSQL_USER"

# -------------------------------------------------------------- 2. schema ---
for f in 01-radiusschema.sql 02-hotspot.kubifa-extension.sql; do
	if [ ! -f "$DIR/$f" ]; then
		echo "db-init: FATAL: $DIR/$f missing - upload infra/mysql to Dokploy 'files/'" >&2
		exit 1
	fi
	echo "db-init: applying $f"
	mysql_app < "$DIR/$f"
done

# ------------------------------------------------- 2b. schema backfill ---
# Existing volumes keep their old ENUM, so widen it in place. Re-running is a
# no-op. Then normalise paid vouchers: hard expiry is the package duration
# from activation, so replace the legacy expiry_days-based deadline.
echo "db-init: ensuring vouchers.status includes IN_USE"
mysql_app -e "ALTER TABLE vouchers MODIFY status ENUM('UNUSED','LOCKED','USED','IN_USE','VOID','EXPIRED') NOT NULL DEFAULT 'UNUSED';";
echo "db-init: normalising voucher hard expiry to package duration"
mysql_app -e "UPDATE vouchers
  SET expires_at = CASE
    WHEN UPPER(billing_cycle) = 'HOURS' THEN DATE_ADD(used_at, INTERVAL duration HOUR)
    ELSE DATE_ADD(used_at, INTERVAL duration DAY)
  END
  WHERE status IN ('USED','IN_USE')
    AND plan_type <> 'FREE_TRIAL'
    AND used_at IS NOT NULL";

# MySQL 8 has no `ADD COLUMN IF NOT EXISTS`, so each new column is checked
# against information_schema first; re-running is a no-op.
add_column_if_missing() {
	table="$1"; column="$2"; ddl="$3"; after="$4"
	exists=$(mysql_app -N -e "SELECT COUNT(*) FROM information_schema.COLUMNS
	  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '$table' AND COLUMN_NAME = '$column'")
	if [ "$exists" = "0" ]; then
		echo "db-init: adding $table.$column"
		if [ -n "$after" ]; then
			mysql_app -e "ALTER TABLE \`$table\` ADD COLUMN \`$column\` $ddl AFTER \`$after\`;"
		else
			mysql_app -e "ALTER TABLE \`$table\` ADD COLUMN \`$column\` $ddl;"
		fi
	fi
}

# Same information_schema guard for indexes (MySQL 8 has no CREATE INDEX IF
# NOT EXISTS). `columns` is the parenthesised column list, e.g. "(status, x)".
add_index_if_missing() {
	table="$1"; index="$2"; columns="$3"
	exists=$(mysql_app -N -e "SELECT COUNT(*) FROM information_schema.STATISTICS
	  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '$table' AND INDEX_NAME = '$index'")
	if [ "$exists" = "0" ]; then
		echo "db-init: adding index $index on $table"
		mysql_app -e "ALTER TABLE \`$table\` ADD INDEX \`$index\` $columns;"
	fi
}

# Decimal Mbps support (e.g. 2.4, 1.2). New schemas create DECIMAL(10,2)
# directly; existing INT columns are widened once, guarded by information_schema.
ensure_decimal_mbps_column() {
	table="$1"; column="$2"; extra="$3"
	type=$(mysql_app -N -e "SELECT DATA_TYPE FROM information_schema.COLUMNS
	  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '$table' AND COLUMN_NAME = '$column'")
	if [ -n "$type" ] && [ "$type" != "decimal" ]; then
		echo "db-init: widening $table.$column to DECIMAL(10,2)"
		mysql_app -e "ALTER TABLE \`$table\` MODIFY COLUMN \`$column\` DECIMAL(10,2) $extra;"
	fi
}

# Public portal identity: /<branch_slug>/<32-char portal_key>. Existing rows
# are backfilled below; the backend also repairs any blanks on startup.
add_column_if_missing branches branch_slug "VARCHAR(64) NULL" name
add_column_if_missing branches portal_key "VARCHAR(32) NULL" branch_slug
echo "db-init: backfilling branches.branch_slug and branches.portal_key"
mysql_app -e "UPDATE branches
  SET branch_slug = LOWER(TRIM(BOTH '-' FROM REGEXP_REPLACE(name, '[^a-zA-Z0-9]+', '-')))
  WHERE branch_slug IS NULL OR branch_slug = ''";
mysql_app -e "UPDATE branches
  SET branch_slug = CONCAT('branch-', id)
  WHERE branch_slug IS NULL OR branch_slug = ''";
mysql_app -e "UPDATE branches
  SET portal_key = LOWER(MD5(CONCAT(UUID(), ':', id, ':', RAND())))
  WHERE portal_key IS NULL OR portal_key = ''";
mysql_app -e "ALTER TABLE branches MODIFY COLUMN branch_slug VARCHAR(64) NOT NULL, MODIFY COLUMN portal_key VARCHAR(32) NOT NULL";
add_index_if_missing branches ix_branches_branch_slug "(branch_slug)"
add_unique_index_if_missing() {
	table="$1"; index="$2"; columns="$3"
	exists=$(mysql_app -N -e "SELECT COUNT(*) FROM information_schema.STATISTICS
	  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '$table' AND INDEX_NAME = '$index'")
	if [ "$exists" = "0" ]; then
		echo "db-init: adding unique index $index on $table"
		mysql_app -e "ALTER TABLE \`$table\` ADD UNIQUE INDEX \`$index\` $columns;"
	fi
}
add_unique_index_if_missing branches uq_branches_portal_key "(portal_key)"

# Per-branch PCQ queue types: 0 = no per-user cap; buffer in KiB
# (50 KiB per expected concurrent user, 15000 ~ 300 users).
add_column_if_missing branches pcq_download_rate "INT NOT NULL DEFAULT 0" download_capacity_mbps
add_column_if_missing branches pcq_upload_rate "INT NOT NULL DEFAULT 0" pcq_download_rate
add_column_if_missing branches pcq_total_limit_kib "INT NOT NULL DEFAULT 15000" pcq_upload_rate

ensure_decimal_mbps_column branches upload_capacity_mbps "NULL DEFAULT NULL"
ensure_decimal_mbps_column branches download_capacity_mbps "NULL DEFAULT NULL"
ensure_decimal_mbps_column branches pcq_download_rate "NOT NULL DEFAULT 0"
ensure_decimal_mbps_column branches pcq_upload_rate "NOT NULL DEFAULT 0"

# Decimal Data Limit (GB) support (e.g. 7.7, 8.2, 0.5). New schemas create
# DECIMAL(12,2) directly; existing INT columns are widened once, guarded by
# information_schema so re-running stays a no-op.
ensure_decimal_gb_column() {
	table="$1"; column="$2"
	type=$(mysql_app -N -e "SELECT DATA_TYPE FROM information_schema.COLUMNS
	  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '$table' AND COLUMN_NAME = '$column'")
	if [ -n "$type" ] && [ "$type" != "decimal" ]; then
		echo "db-init: widening $table.$column to DECIMAL(12,2)"
		mysql_app -e "ALTER TABLE \`$table\` MODIFY COLUMN \`$column\` DECIMAL(12,2) NULL DEFAULT NULL;"
	fi
}

for table in plans vouchers; do
	ensure_decimal_mbps_column "$table" upload_speed_mbps "NOT NULL"
	ensure_decimal_mbps_column "$table" download_speed_mbps "NOT NULL"
	ensure_decimal_mbps_column "$table" burst_upload_mbps "NULL DEFAULT NULL"
	ensure_decimal_mbps_column "$table" burst_download_mbps "NULL DEFAULT NULL"
	ensure_decimal_mbps_column "$table" burst_threshold_upload_mbps "NULL DEFAULT NULL"
	ensure_decimal_mbps_column "$table" burst_threshold_download_mbps "NULL DEFAULT NULL"
	ensure_decimal_mbps_column "$table" fup_reduced_upload_mbps "NULL DEFAULT NULL"
	ensure_decimal_mbps_column "$table" fup_reduced_download_mbps "NULL DEFAULT NULL"
	ensure_decimal_gb_column "$table" data_limit_gb
done

# Expired-voucher retention: `expired_at` is the single terminal timestamp the
# nightly purge ages on (existing EXPIRED rows are backfilled from the best
# available column so a deploy can purge immediately).
add_column_if_missing vouchers expired_at "DATETIME NULL" deactivated_at
add_column_if_missing vouchers last_switched_at "DATETIME NULL" expires_at
add_column_if_missing vouchers switch_secret "VARCHAR(16) NOT NULL DEFAULT ''" last_switched_at
add_column_if_missing vouchers switch_secret_enc "VARCHAR(512) DEFAULT NULL" switch_secret
add_column_if_missing vouchers switch_secret_regenerated_at "DATETIME NULL" switch_secret_enc
add_column_if_missing vouchers switch_failed_attempts "INT NOT NULL DEFAULT 0" switch_secret_regenerated_at
add_column_if_missing vouchers switch_locked_until "DATETIME NULL" switch_failed_attempts
add_index_if_missing vouchers ix_vouchers_status_expired_at "(status, expired_at)"
echo "db-init: backfilling vouchers.expired_at for EXPIRED rows"
mysql_app -e "UPDATE vouchers
  SET expired_at = COALESCE(deactivated_at, expires_at, used_at, updated_at, created_at)
  WHERE status = 'EXPIRED' AND expired_at IS NULL";

# Per-voucher device-switch secret: legacy rows get a random 8-char secret.
# Rows with app-encrypted `switch_secret_enc` are never overwritten here.
echo "db-init: backfilling vouchers.switch_secret for legacy rows"
mysql_app -e "UPDATE vouchers
  SET switch_secret = SUBSTRING(
        REPLACE(REPLACE(UPPER(MD5(CONCAT(id, ':', RAND(), ':', UUID()))), '0', 'A'), '1', 'B'),
        1, 8
      ),
      switch_secret_regenerated_at = COALESCE(switch_secret_regenerated_at, NOW())
  WHERE (switch_secret IS NULL OR switch_secret = '')
    AND (switch_secret_enc IS NULL OR switch_secret_enc = '')";

# Multi-device voucher bindings. The init script creates this on fresh volumes;
# re-assert it here for volumes that were initialized before the feature.
echo "db-init: ensuring voucher_device_bindings table"
mysql_app -e "CREATE TABLE IF NOT EXISTS voucher_device_bindings (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  voucher_id     BIGINT      NOT NULL,
  branch_id      BIGINT      NOT NULL,
  mac_address    VARCHAR(17) NOT NULL,
  router_id      BIGINT      DEFAULT NULL,
  ip_address     VARCHAR(45) DEFAULT NULL,
  state          ENUM('ACTIVE','RELEASED') NOT NULL DEFAULT 'ACTIVE',
  bound_at       DATETIME    NOT NULL,
  released_at    DATETIME    DEFAULT NULL,
  release_reason VARCHAR(32) DEFAULT NULL,
  last_seen_at   DATETIME    DEFAULT NULL,
  created_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_voucher_bindings_voucher_state (voucher_id, state),
  KEY ix_voucher_bindings_mac_state (mac_address, state),
  KEY ix_voucher_bindings_branch_state (branch_id, state),
  CONSTRAINT fk_voucher_bindings_voucher FOREIGN KEY (voucher_id) REFERENCES vouchers (id) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_voucher_bindings_branch FOREIGN KEY (branch_id) REFERENCES branches (id) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;";
echo "db-init: backfilling active voucher bindings from legacy mac_address"
mysql_app -e "INSERT INTO voucher_device_bindings
  (voucher_id, branch_id, mac_address, state, bound_at, last_seen_at)
SELECT v.id, v.branch_id, UPPER(TRIM(v.mac_address)), 'ACTIVE',
       COALESCE(v.used_at, v.created_at), COALESCE(v.updated_at, v.created_at)
  FROM vouchers v
 WHERE v.mac_address IS NOT NULL
   AND TRIM(v.mac_address) <> ''
   AND v.status IN ('USED','IN_USE')
   AND NOT EXISTS (
     SELECT 1 FROM voucher_device_bindings b
      WHERE b.voucher_id = v.id
        AND b.mac_address = UPPER(TRIM(v.mac_address))
        AND b.state = 'ACTIVE'
   )";
# Task execution history for Schedules & Logs. Kept here as well as in the
# init SQL so existing MySQL volumes heal on every deploy.
echo "db-init: ensuring task_run_logs table"
mysql_app -e "CREATE TABLE IF NOT EXISTS task_run_logs (
  id                    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  task_name             VARCHAR(128) NOT NULL,
  task_id               VARCHAR(128) NOT NULL,
  queue                 VARCHAR(64) DEFAULT NULL,
  status                ENUM('STARTED','SUCCESS','FAILURE') NOT NULL,
  started_at            DATETIME NOT NULL,
  finished_at           DATETIME DEFAULT NULL,
  duration_ms           INT DEFAULT NULL,
  summary_json          JSON DEFAULT NULL,
  error_type            VARCHAR(128) DEFAULT NULL,
  error_message         TEXT DEFAULT NULL,
  triggered_by          VARCHAR(32) NOT NULL DEFAULT 'beat',
  triggered_by_admin_id BIGINT DEFAULT NULL,
  created_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_task_run_logs_task_id (task_id),
  KEY ix_task_run_logs_started_at (started_at),
  KEY ix_task_run_logs_task_name_started_at (task_name, started_at),
  KEY ix_task_run_logs_status_started_at (status, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;";
# --------------------------------------------------------------- 3. roles ---
# Never fatal: FreeRADIUS is the only consumer of the radius account.
if [ "${DB_INIT_ROLES:-1}" = "1" ] && [ -n "${RADIUS_DB_USER:-}" ]; then
	if mysql_root -e 'SELECT 1' >/dev/null 2>&1; then
		echo "db-init: ensuring roles ($MYSQL_USER, $RADIUS_DB_USER)"
		{
			printf "GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES, CREATE TEMPORARY TABLES, EXECUTE, CREATE VIEW, SHOW VIEW ON \`%s\`.* TO '%s'@'%%';\n" \
				"$DB" "$MYSQL_USER"
			printf "CREATE USER IF NOT EXISTS '%s'@'%%' IDENTIFIED BY '%s';\n" \
				"${RADIUS_DB_USER}" "${RADIUS_DB_PASSWORD:-}"
			for table in radcheck radreply radgroupcheck radgroupreply radusergroup \
				radacct radpostauth nas nasreload radippool; do
				printf "GRANT SELECT, INSERT, UPDATE, DELETE ON \`%s\`.\`%s\` TO '%s'@'%%';\n" \
					"$DB" "$table" "${RADIUS_DB_USER}"
			done
			printf "ALTER USER '%s'@'%%' IDENTIFIED BY '%s';\n" \
				"${RADIUS_DB_USER}" "${RADIUS_DB_PASSWORD:-}"
			printf "FLUSH PRIVILEGES;\n"
		} | mysql_root
	else
		echo "db-init: NOTE: root is not reachable over TCP (MySQL binds root@localhost),"
		echo "         so the FreeRADIUS account was not (re)created."
		echo "         One-time fix, only if RADIUS authentication fails:"
		echo "           docker exec hotspot.kubifa-mysql bash -c '. /docker-entrypoint-initdb.d/03-hotspot.kubifa-roles.sh'"
		echo "           docker exec hotspot.kubifa-mysql bash -c '. /docker-entrypoint-initdb.d/04-hotspot.kubifa-role-passwords.sh'"
	fi
fi

# -------------------------------------------------------------- 4. report ---
tables=$(mysql_app -N -e \
	"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = '$DB'")
admin=$(mysql_app -N -e \
	"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = '$DB' AND TABLE_NAME = 'admin_users'")

echo "db-init: $tables tables in \`$DB\` (admin_users present: $admin)"

if [ "$admin" -ne 1 ]; then
	echo "db-init: FATAL: admin_users still missing - read the SQL errors above" >&2
	exit 1
fi

echo "db-init: schema ready"
