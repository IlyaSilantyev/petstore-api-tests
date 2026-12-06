#!/usr/bin/env bash
# Report a failed nightly job as a GitHub issue (.github/workflows/nightly.yml, M5.2). No secrets: gh uses the
# job's GITHUB_TOKEN (GH_TOKEN) with `permissions: issues: write` on the notify job only.
# Usage: scripts/ci-notify.sh <label> <title> <details>
#   e.g. scripts/ci-notify.sh ci-failure "Nightly run failed" "local: failure; contract-explore: success"
# Environment: RUN_URL (required, the run's URL); GH_TOKEN and GH_REPO for gh; GITHUB_SHA, GITHUB_STEP_SUMMARY
# (optional).
# - The label is created when it does not exist yet.
# - An open issue with the label gets a comment; only when none is open is a new issue created, so a failure that
#   repeats every night stays in one issue until someone closes it.
# - When gh cannot list the open issues, the script fails without creating one (no duplicate on an API error).
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "usage: $0 <label> <title> <details>" >&2
  exit 2
fi
label=$1
title=$2
details=$3
if [[ -z "${RUN_URL:-}" ]]; then
  echo "ci-notify: RUN_URL is not set" >&2
  exit 2
fi

has_label() {
  local names
  # Captured first: `gh ... | grep -q` could fail on SIGPIPE under pipefail even when the label matched.
  names="$(gh label list --search "$label" --limit 100 --json name --jq '.[].name')" || return 1
  grep -Fqx -- "$label" <<<"$names"
}

if ! has_label; then
  # Another run may create it between the check and here: accept the label if it exists afterwards.
  gh label create "$label" --color B60205 --description "Opened by nightly.yml when a scheduled job fails" ||
    has_label
fi

body="$(
  printf '**%s**\n\n' "$details"
  printf -- '- Run: %s\n' "$RUN_URL"
  printf -- '- Commit: %s\n\n' "${GITHUB_SHA:-unknown}"
  # shellcheck disable=SC2016 # the backticks are Markdown code spans, not command substitution
  printf 'Later failures with the label `%s` are added here as comments while this issue is open. ' "$label"
  printf 'Close it once the cause is fixed.\n'
)"

number="$(gh issue list --label "$label" --state open --limit 1 --json number --jq '.[0].number // empty')"
if [[ -n "$number" ]]; then
  url="$(gh issue comment "$number" --body "$body")"
  result="commented on open issue #$number ($label): $url"
else
  url="$(gh issue create --title "$title" --label "$label" --body "$body")"
  result="opened a new issue ($label): $url"
fi

echo "ci-notify: $result"
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  printf -- '- %s\n' "$result" >>"$GITHUB_STEP_SUMMARY"
fi
