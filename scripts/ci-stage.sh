#!/usr/bin/env bash
# Run one CI stage, keep its log and record a row for the job summary (.github/workflows/tests.yml, M5.1, and
# nightly.yml, M5.2; both set PYTEST_ARGS).
# Usage: scripts/ci-stage.sh <label> <command> [args...]      e.g. scripts/ci-stage.sh smoke make smoke
# - The command's stdout and stderr go to the console and to reports/ci/<label>.log.
# - A Markdown table row goes to reports/ci/stages.md: label, PASS/FAIL with the exit code, and pytest's final
#   outcome line ("111 passed, 64 xfailed in 2.89s"). With OUTCOME_GREP (an extended regex) set, the matching
#   lines instead, joined by "; " (a Markdown heading loses its "#"; a table row keeps its first cell up to " (",
#   its second cell and its last cell). Otherwise, or when nothing matched, the command's last output line.
# - When the stage rewrote reports/junit.xml, it is copied to reports/ci/junit-<label>.xml (the next pytest
#   stage overwrites reports/junit.xml).
# Exit status: the command's. Pass/fail comes only from it, never from the parsed text.
set -uo pipefail

if [[ $# -lt 2 ]]; then
  echo "usage: $0 <label> <command> [args...]" >&2
  exit 2
fi
label=$1
shift

out=reports/ci
mkdir -p "$out"
log="$out/$label.log"
marker="$out/.start-$label"
touch "$marker"

rc=0
"$@" 2>&1 | tee "$log" || rc=$?

if [[ -f reports/junit.xml && reports/junit.xml -nt "$marker" ]]; then
  cp reports/junit.xml "$out/junit-$label.xml"
fi
rm -f "$marker"

if [[ -n "${OUTCOME_GREP:-}" ]]; then
  detail="$(grep -E -- "$OUTCOME_GREP" "$log" | awk -F'|' '
    /^[[:space:]]*\|/ {
      first = $2; sub(/ \(.*/, "", first)
      line = first " " $3 " - " $(NF - 1)
      gsub(/[[:space:]]+/, " ", line); sub(/^ /, "", line); sub(/ $/, "", line)
      out = out sep line; sep = "; "; next
    }
    { sub(/^#+[[:space:]]*/, ""); out = out sep $0; sep = "; " }
    END { print out }')"
else
  # pytest's last line: "===== 111 passed, 64 xfailed in 2.89s =====" (optionally "... in 62.62s (0:01:02) ===").
  detail="$(grep -E '^=+ .+ in [0-9.]+s.* =+$' "$log" | tail -n 1 | sed -E 's/^=+ //; s/ =+$//')"
fi
if [[ -z "$detail" ]]; then
  detail="$(grep -v -E '^[[:space:]]*$' "$log" | tail -n 1)"
fi
detail="${detail//|/\\|}"
# Through a variable: bash 3.2 (macOS) keeps the backslash of a literal \' in the replacement, bash 5 drops it.
quote="'"
detail="${detail//\`/$quote}"
if [[ $rc -eq 0 ]]; then status="PASS"; else status="FAIL (exit $rc)"; fi

if [[ ! -s "$out/stages.md" ]]; then
  printf '| Stage | Result | Outcome |\n| --- | --- | --- |\n' >"$out/stages.md"
fi
# shellcheck disable=SC2016 # the backticks are Markdown code spans, not command substitution
printf '| %s | %s | `%s` |\n' "$label" "$status" "$detail" >>"$out/stages.md"

exit "$rc"
