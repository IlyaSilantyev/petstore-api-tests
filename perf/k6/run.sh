#!/usr/bin/env bash
# `make load`: NFR-02 k6 load smoke against the LOCAL Petstore only (CLAUDE.md rule 2).
# Base URL: $PETSTORE_BASE_URL, else base_url from config/local.yaml. Refuses (exit 2, before k6 starts and before
# any request) unless ENV is local and the host is localhost, 127.0.0.1 or the compose service `petstore`.
# load_smoke.js repeats the host check in setup(). Exit status: k6's (99 = threshold breached).
set -euo pipefail

cd "$(dirname "$0")/../.."

refuse() {
  echo "make load: REFUSED: $1 (CLAUDE.md rule 2: never load-test anything but local)" >&2
  exit 2
}

[[ "${ENV:-local}" == "local" ]] || refuse "ENV='${ENV}' (load runs against ENV=local only)"

base="${PETSTORE_BASE_URL:-}"
if [[ -z "$base" ]]; then
  base="$(sed -n -E "s/^base_url:[[:space:]]*[\"']?([^\"'[:space:]#]+).*/\1/p" config/local.yaml)"
fi
[[ -n "$base" ]] || refuse "no base URL (PETSTORE_BASE_URL unset and none in config/local.yaml)"

# scheme://authority[/...]; no userinfo; host[:port]
[[ "$base" =~ ^[Hh][Tt][Tt][Pp][Ss]?://([^/?#]*)([/?#]|$) ]] || refuse "'$base' is not an http(s) URL"
authority="${BASH_REMATCH[1]}"
[[ "$authority" != *@* ]] || refuse "'$base' contains userinfo"
[[ "$authority" =~ ^([A-Za-z0-9.-]+)(:[0-9]{1,5})?$ ]] || refuse "'$base' has no plain host[:port]"
host="$(printf '%s' "${BASH_REMATCH[1]}" | tr '[:upper:]' '[:lower:]')"
case "$host" in
  localhost | 127.0.0.1 | petstore) ;;
  *) refuse "host '$host' of '$base' is not localhost, 127.0.0.1 or petstore" ;;
esac

command -v k6 >/dev/null || { echo "make load: k6 not found (https://grafana.com/docs/k6/)" >&2; exit 127; }

# One RUN_ID for the whole run (k6 evaluates the init code once per VU).
RUN_ID="${RUN_ID:-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')}"
out=reports/k6
mkdir -p "$out"
echo "make load: k6 load smoke against $base (RUN_ID=$RUN_ID)"
rc=0
K6_NO_USAGE_REPORT=true k6 run --quiet --no-usage-report \
  -e PETSTORE_BASE_URL="$base" -e K6_REPORT_DIR="$out" -e RUN_ID="$RUN_ID" \
  --summary-export "$out/summary.json" \
  perf/k6/load_smoke.js || rc=$?

case "$rc" in
  0) echo "make load: PASS (thresholds met). Summary: $out/summary.md, $out/summary.json" ;;
  99) echo "make load: FAIL: thresholds breached (k6 exit 99). Summary: $out/summary.md" >&2 ;;
  108) echo "make load: ABORTED by the script (k6 exit 108), see the log above" >&2 ;;
  *) echo "make load: k6 exited $rc" >&2 ;;
esac
exit "$rc"
