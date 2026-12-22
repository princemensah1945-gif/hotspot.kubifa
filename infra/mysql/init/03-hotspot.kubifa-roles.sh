#!/bin/bash
# =============================================================================
# 03-hotspot.kubifa-roles.sh  |  hotspot.kubifa
#
# Two unprivileged MySQL accounts. The application NEVER connects as root.
#
#   ${MYSQL_USER}      backend / Celery / Alembic
#                      read/write on the whole shared schema (it owns both the
#                      hotspot.kubifa tables and the RADIUS tables, because voucher
#                      redemption writes radcheck/radreply/radacct in the same
#                      transaction)
#
#   ${RADIUS_DB_USER}  FreeRADIUS
#                      read/write on the RADIUS tables ONLY - it cannot touch
#                      payments, vouchers, users_meta, audit_log or anything
#                      else
#
# PASSWORDS ARE NOT IN THIS FILE.
# This file creates both accounts with no password; the next init script
# (04-hotspot.kubifa-role-passwords.sh) sets them from the container environment
# (MYSQL_PASSWORD / RADIUS_DB_PASSWORD). Between the two steps MySQL is still
# running in the entrypoint's temporary server with --skip-networking, so the
# passwordless accounts are never reachable over TCP.
#
# WHY A SHELL SCRIPT:
# Table-level GRANTs must name the schema, and the schema comes from
# MYSQL_DATABASE. The previous .sql version hard-coded `hotspot.kubifa`, so first boot
# aborted with:
#     ERROR 1146 (42S02) at line 45: Table 'hotspot.kubifa.radcheck' doesn't exist
# whenever the database was named anything else. Substituting the environment
# keeps this file correct for any MYSQL_DATABASE.
#
# NOTE: the MySQL entrypoint SOURCES non-executable .sh files into its own
# shell (like 04-hotspot.kubifa-role-passwords.sh), so this file must not change shell
# options and must not call `exit`. Everything lives in a function instead.
# =============================================================================

__hotspot_kubifa_define_roles() {
	local db_name="${MYSQL_DATABASE:-hotspot.kubifa}"
	local app_user="${MYSQL_USER:-hotspot.kubifa_app}"
	local radius_user="${RADIUS_DB_USER:-radius}"

	echo ">> 03-hotspot.kubifa-roles.sh: defining roles for schema \`${db_name}\`"

	{
		# 1. Application account -------------------------------------------------
		printf "CREATE USER IF NOT EXISTS '%s'@'%%';\n" "${app_user}"

		# DML on every table in the shared schema.
		printf "GRANT SELECT, INSERT, UPDATE, DELETE ON \`%s\`.* TO '%s'@'%%';\n" \
			"${db_name}" "${app_user}"
		# DDL for Alembic migrations (still scoped to this one schema).
		printf "GRANT CREATE, ALTER, INDEX, DROP, REFERENCES ON \`%s\`.* TO '%s'@'%%';\n" \
			"${db_name}" "${app_user}"
		# Needed by a few reporting queries and by batched voucher generation.
		printf "GRANT CREATE TEMPORARY TABLES, EXECUTE ON \`%s\`.* TO '%s'@'%%';\n" \
			"${db_name}" "${app_user}"

		# 2. FreeRADIUS account - RADIUS tables only -----------------------------
		printf "CREATE USER IF NOT EXISTS '%s'@'%%';\n" "${radius_user}"
		for table in radcheck radreply radgroupcheck radgroupreply radusergroup \
			radacct radpostauth nas nasreload radippool; do
			printf "GRANT SELECT, INSERT, UPDATE, DELETE ON \`%s\`.\`%s\` TO '%s'@'%%';\n" \
				"${db_name}" "${table}" "${radius_user}"
		done

		# 3. Report (visible in `docker compose logs mysql`) ----------------------
		printf "SELECT '03-hotspot.kubifa-roles.sh: roles defined' AS event;\n"
		printf "SELECT GRANTEE AS role_name, GROUP_CONCAT(DISTINCT PRIVILEGE_TYPE ORDER BY PRIVILEGE_TYPE) AS privileges FROM information_schema.SCHEMA_PRIVILEGES WHERE TABLE_SCHEMA = '%s' GROUP BY GRANTEE ORDER BY role_name;\n" \
			"${db_name}"
	} | mysql --protocol=socket --user=root --password="${MYSQL_ROOT_PASSWORD}"
}

__hotspot_kubifa_define_roles
