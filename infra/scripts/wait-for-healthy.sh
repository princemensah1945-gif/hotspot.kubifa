#!/usr/bin/env bash
# =============================================================================
# Wait until every container that declares a healthcheck reports "healthy".
#
# Usage: ./infra/scripts/wait-for-healthy.sh [timeout-seconds]
# Exit codes: 0 = all healthy, 1 = timed out, 2 = a container is unhealthy
# =============================================================================
set -euo pipefail

TIMEOUT="${1:-180}"
DEADLINE=$((SECONDS + TIMEOUT))

cd "$(dirname "$0")/../.."

if ! docker compose ps -q >/dev/null 2>&1; then
    echo "ERROR: no compose project here. Run 'make up' first." >&2
    exit 2
fi

printf '%-28s %-10s %s\n' "CONTAINER" "STATE" "HEALTH"

while :; do
    pending=0
    failed=0
    rows=""

    mapfile -t ids < <(docker compose ps -q)

    if [ "${#ids[@]}" -eq 0 ]; then
        echo "ERROR: no containers are running." >&2
        exit 2
    fi

    for id in "${ids[@]}"; do
        name="$(docker inspect -f '{{.Name}}' "$id" | sed 's#^/##')"
        state="$(docker inspect -f '{{.State.Status}}' "$id")"
        health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}n/a{{end}}' "$id")"

        rows+="$(printf '%-28s %-10s %s\n' "$name" "$state" "$health")"$'\n'

        case "$health" in
            healthy|n/a) ;;
            unhealthy)
                failed=1
                ;;
            *)
                pending=1
                ;;
        esac

        if [ "$state" != "running" ]; then
            failed=1
        fi
    done

    printf '%s' "$rows"

    if [ "$failed" -eq 1 ]; then
        echo "" >&2
        echo "ERROR: a container is unhealthy or not running. Recent logs:" >&2
        docker compose logs --tail=30 >&2 || true
        exit 2
    fi

    if [ "$pending" -eq 0 ]; then
        echo ""
        echo "All containers are healthy."
        exit 0
    fi

    if [ "$SECONDS" -ge "$DEADLINE" ]; then
        echo "" >&2
        echo "ERROR: timed out after ${TIMEOUT}s waiting for healthy containers." >&2
        docker compose logs --tail=30 >&2 || true
        exit 1
    fi

    sleep 5
done
