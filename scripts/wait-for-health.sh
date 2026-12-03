#!/usr/bin/env bash
# Wait until the Petstore container reports healthy, then confirm from the host.
# Usage: scripts/wait-for-health.sh [timeout_seconds]   (default 120, or $HEALTH_TIMEOUT)
set -euo pipefail

TIMEOUT="${1:-${HEALTH_TIMEOUT:-120}}"
SERVICE="${SERVICE:-petstore}"
HOST_URL="${HEALTH_URL:-http://localhost:8080/api/store/inventory}"

cid="$(docker compose ps -q "$SERVICE")"
if [[ -z "$cid" ]]; then
  echo "wait-for-health: service '$SERVICE' is not running (try 'make up')" >&2
  exit 1
fi

start=$SECONDS
while true; do
  status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid")"
  elapsed=$((SECONDS - start))
  case "$status" in
    healthy) break ;;
    unhealthy)
      echo "wait-for-health: $SERVICE is unhealthy after ${elapsed}s" >&2
      docker compose logs --tail 50 "$SERVICE" >&2
      exit 1 ;;
  esac
  if (( elapsed >= TIMEOUT )); then
    echo "wait-for-health: timed out after ${TIMEOUT}s (status: $status)" >&2
    docker compose logs --tail 50 "$SERVICE" >&2
    exit 1
  fi
  sleep 2
done

code="$(curl -s -o /dev/null -w '%{http_code}' "$HOST_URL" || true)"
if [[ "$code" != "200" ]]; then
  echo "wait-for-health: container healthy but $HOST_URL returned $code" >&2
  exit 1
fi
echo "wait-for-health: $SERVICE healthy in ${elapsed}s ($HOST_URL -> 200)"
