#!/bin/bash
# =============================================================================
# 04-hotspot.kubifa-role-passwords.sh  |  hotspot.kubifa
#
# Sets the passwords for the two unprivileged accounts created by
# 03-hotspot.kubifa-roles.sh. Runs during MySQL first-boot, immediately after the .sql
# files, inside the entrypoint's temporary server (--skip-networking).
#
# WHY A SHELL SCRIPT: passwords must come from the environment, never from a
# committed .sql file. This script is SOURCED by the MySQL entrypoint, so it
# defines a function and calls it once - it must not change shell options or
# call `exit` on success paths.
#
# Values used: MYSQL_ROOT_PASSWORD, MYSQL_USER, MYSQL_PASSWORD,
#              RADIUS_DB_USER, RADIUS_DB_PASSWORD, MYSQL_DATABASE
#
# Passwords may contain any character except a single quote (') and a newline,
# because they are embedded in a SQL string literal:
#   - spaces, #, $, `, \, &, | and % are all safe (printf never re-parses %s)
# =============================================================================

__hotspot_kubifa_roles_valid() {
	_role_name="$1"
	_role_password="$2"

	if [ -z "${_role_password}" ]; then
		echo "ERROR: password for MySQL role '${_role_name}' is empty." >&2
		return 1
	fi
	case "${_role_password}" in
		*"'"*|*$'\n'*)
			echo "ERROR: password for MySQL role '${_role_name}' must not contain a single quote or newline." >&2
			return 1
			;;
	esac
	return 0
}

__hotspot_kubifa_set_role_passwords() {
	__hotspot_kubifa_roles_valid "${MYSQL_USER:-hotspot.kubifa_app}" "${MYSQL_PASSWORD:-}" || return 1
	__hotspot_kubifa_roles_valid "${RADIUS_DB_USER:-radius}" "${RADIUS_DB_PASSWORD:-}" || return 1

	echo ">> 04-hotspot.kubifa-role-passwords.sh: applying role passwords from environment"

	# printf puts the values in as %s arguments, so nothing in the password is
	# ever interpreted as SQL or shell syntax.
	{
		printf "ALTER USER '%s'@'%%' IDENTIFIED BY '%s';\n" \
			"${MYSQL_USER:-hotspot.kubifa_app}" "${MYSQL_PASSWORD}"
		printf "ALTER USER '%s'@'%%' IDENTIFIED BY '%s';\n" \
			"${RADIUS_DB_USER:-radius}" "${RADIUS_DB_PASSWORD}"
		printf "SELECT '04-hotspot.kubifa-role-passwords.sh: role passwords set' AS event;\n"
	} | mysql --protocol=socket --user=root --password="${MYSQL_ROOT_PASSWORD}" "${MYSQL_DATABASE}"

	echo ">> 04-hotspot.kubifa-role-passwords.sh: done"
}

__hotspot_kubifa_set_role_passwords
