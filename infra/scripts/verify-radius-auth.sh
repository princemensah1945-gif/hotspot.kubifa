#!/usr/bin/env bash
# =============================================================================
# Acceptance criterion (c): FreeRADIUS authenticates a user that exists only in
# the radcheck table of the SHARED MySQL database.
#
# Steps:
#   1. upsert hotspot.kubifatest / hotspot.kubifapass into radcheck (through the app account)
#   2. send an Access-Request with radclient from inside the RADIUS container
#   3. assert an Access-Accept came back
# =============================================================================
set -euo pipefail

cd "$(dirname "$0")/../.."

echo ">> [1/3] Seeding radcheck with the test user (hotspot.kubifatest / hotspot.kubifapass)"
docker compose exec -T mysql sh -s <<'MYSQL_SH'
set -eu
mysql --user="$MYSQL_USER" --password="$MYSQL_PASSWORD" "$MYSQL_DATABASE" <<'SQL'
DELETE FROM radcheck WHERE username = 'hotspot.kubifatest';
INSERT INTO radcheck (username, attribute, op, value)
VALUES ('hotspot.kubifatest', 'Cleartext-Password', ':=', 'hotspot.kubifapass');
SQL
MYSQL_SH

echo ">> [2/3] Sending an Access-Request through FreeRADIUS"
output="$(docker compose exec -T freeradius sh -c \
    'echo "User-Name=hotspot.kubifatest,User-Password=hotspot.kubifapass" | radclient -x 127.0.0.1:1812 auth "$RADIUS_SHARED_SECRET"' \
    || true)"
echo "$output"

echo ">> [3/3] Asserting Access-Accept"
if grep -q "Access-Accept" <<<"$output"; then
    echo ""
    echo "PASS (c): FreeRADIUS authenticated hotspot.kubifatest against the shared MySQL."
    exit 0
fi

echo "" >&2
echo "FAIL (c): no Access-Accept received. Check:" >&2
echo "  docker compose logs freeradius" >&2
echo "  docker compose exec mysql sh -c 'mysql -u\$MYSQL_USER -p\$MYSQL_PASSWORD \$MYSQL_DATABASE -e \"SELECT * FROM radcheck\"'" >&2
exit 1
