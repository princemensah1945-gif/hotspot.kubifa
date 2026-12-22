#!/usr/bin/env bash
# =============================================================================
# hotspot.kubifa - acceptance verification (criteria b, c, e, f, g)
#
#   (a) every service healthy   -> make up  (then this script re-checks)
#   (b) backend /health -> 200 with db+redis+broker
#   (c) RADIUS authenticates a radcheck user
#   (d) Celery task round-trip  (printed as a one-liner; needs a worker)
#   (e) hotspot.kubifa tables + FKs present in MySQL
#   (f) no secret committed
#   (g) production compose has no bind mounts
#
# Usage: ./infra/scripts/verify.sh
# =============================================================================
set -uo pipefail

cd "$(dirname "$0")/../.."

failures=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; failures=$((failures + 1)); }

echo "=============================================================="
echo " (a) container health"
echo "=============================================================="
if ./infra/scripts/wait-for-healthy.sh 60 > /tmp/hotspot.kubifa-health.txt 2>&1; then
    pass "(a) all services healthy"
else
    fail "(a) some services are not healthy (see /tmp/hotspot.kubifa-health.txt)"
fi
cat /tmp/hotspot.kubifa-health.txt

echo
echo "=============================================================="
echo " (b) backend /health"
echo "=============================================================="
code="$(curl -s -o /tmp/hotspot.kubifa-health.json -w '%{http_code}' http://127.0.0.1:8000/health || true)"
cat /tmp/hotspot.kubifa-health.json 2>/dev/null; echo
if [ "$code" = "200" ] && grep -q '"status":"ok"' /tmp/hotspot.kubifa-health.json 2>/dev/null; then
    pass "(b) /health returned 200 with status=ok"
else
    fail "(b) /health returned ${code:-no-response}"
fi

echo
echo "=============================================================="
echo " (c) RADIUS authentication from radcheck"
echo "=============================================================="
if ./infra/scripts/verify-radius-auth.sh; then
    pass "(c) Access-Accept for hotspot.kubifatest"
else
    fail "(c) FreeRADIUS rejected the test user"
fi

echo
echo "=============================================================="
echo " (d) Celery dispatch + result"
echo "=============================================================="
if docker compose exec -T backend python -c "
from app.core.celery import ping
result = ping.delay('verify')
print('task id:', result.id)
print('result :', result.get(timeout=15))
"; then
    pass "(d) Celery task executed and result retrieved"
else
    fail "(d) Celery task failed - is celery-worker running?"
fi

echo
echo "=============================================================="
echo " (e) hotspot.kubifa extension tables + foreign keys"
echo "=============================================================="
docker compose logs mysql 2>/dev/null | grep -A 12 "hotspot.kubifa extension tables created" || true
fk_count="$(docker compose exec -T mysql sh -c '
    mysql --user="$MYSQL_USER" --password="$MYSQL_PASSWORD" "$MYSQL_DATABASE" --skip-column-names -e "
      SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE
       WHERE TABLE_SCHEMA = DATABASE()
         AND REFERENCED_TABLE_NAME IN (\"radcheck\", \"radacct\");"' 2>/dev/null | tr -d '[:space:]')"

if [ "${fk_count:-0}" -ge 8 ] 2>/dev/null; then
    pass "(e) ${fk_count} foreign keys reference radcheck/radacct"
else
    fail "(e) expected >= 8 FKs to radcheck/radacct, found '${fk_count:-0}'"
fi

echo
echo "=============================================================="
echo " (f) no committed secrets"
echo "=============================================================="
if ! git rev-parse --git-dir > /dev/null 2>&1; then
    echo "SKIP  (f) not a git repository yet"
elif git ls-files --error-unmatch .env > /dev/null 2>&1; then
    fail "(f) .env is tracked by git"
else
    leaked="$(git grep -nE '^(MYSQL_ROOT_PASSWORD|MYSQL_PASSWORD|RADIUS_DB_PASSWORD|RADIUS_SHARED_SECRET|BACKEND_SECRET_KEY|JWT_SECRET|JWT_REFRESH_SECRET)=[^C]' \
                -- ':!*.example' ':!*.md' ':!infra/mysql/init/*.sh' 2>/dev/null || true)"
    if [ -z "$leaked" ]; then
        pass "(f) no credentials tracked by git (.env is ignored)"
    else
        echo "$leaked"
        fail "(f) possible committed credential(s) listed above"
    fi
fi

echo
echo "=============================================================="
echo " (g) production compose has no bind mounts"
echo "=============================================================="
prod_binds="$(docker compose -f docker-compose.yml -f docker-compose.prod.yml config 2>/dev/null | grep -c 'type: bind' || true)"
if [ "${prod_binds:-0}" -eq 0 ]; then
    pass "(g) production compose defines 0 bind mounts"
else
    fail "(g) production compose still defines ${prod_binds} bind mount(s)"
fi

echo
echo "=============================================================="
if [ "$failures" -eq 0 ]; then
    echo " ALL CHECKS PASSED"
    exit 0
fi
echo " ${failures} CHECK(S) FAILED"
exit 1
