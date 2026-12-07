#!/usr/bin/env bash
# Allure report on GitHub Pages (roadmap M5.3, brief docs/briefs/M5.3.md). Used by the `publish` jobs of
# .github/workflows/tests.yml and nightly.yml (install through .github/actions/setup-allure). Unit tests:
# tests/unit/test_ci_publish_allure.py (a local bare repository stands in for GitHub).
#
#   scripts/ci-publish-allure.sh install <dir>
#     Download the Allure 2 CLI zip of ALLURE_VERSION, check it against ALLURE_SHA256 (both required; the pinned
#     values live in .github/actions/setup-allure/action.yml) and unzip it into <dir>. Prints the `bin`
#     directory and appends it to GITHUB_PATH when that is set. ALLURE_URL overrides the release URL (tests).
#
#   scripts/ci-publish-allure.sh publish <report> <artifact-dir>...
#     <report> is the folder name under reports/ on the Pages branch: the workflow, plus `-public` for the
#     public-site runs (`tests`, `tests-public`, `nightly`, `nightly-public`), so trends never mix the two sites.
#     Each <artifact-dir> is a downloaded artifact containing allure-results/ (a missing one is skipped).
#     1. Merge every allure-results/ into one directory; categories.json comes from config/allure-categories.json,
#        environment.properties is the union of the artifacts' files (differing values joined with ", ") plus the
#        ci.* keys, executor.json names the run (trend labels and links).
#     2. Clone the Pages branch (depth 1). History: reports/<report>/latest/history, trimmed to KEEP_RUNS - 1
#        entries, so the new report holds at most KEEP_RUNS runs.
#     3. `allure generate`. 4. Copy the report to reports/<report>/<RUN_NUMBER>/ and reports/<report>/latest/
#        (latest only moves forward), keep the KEEP_FOLDERS newest run folders, rewrite the index pages, commit.
#        The trend lives in latest/history, so it covers KEEP_RUNS runs while only KEEP_FOLDERS full reports stay
#        on the site (~13 MB each); older runs are visible in the trend only.
#     5. Push; when the push is rejected, fetch and rebase (on a conflict: reset to the remote branch and apply
#        again). At most 3 attempts. Never a force-push (CLAUDE.md rule 9).
#
# Environment for publish: RUN_NUMBER (required); RUN_URL; KEEP_RUNS (20, history trend length, >= 2);
# KEEP_FOLDERS (5, numbered run folders kept per report, >= 1); PAGES_BRANCH (gh-pages);
# PAGES_REMOTE (default $GITHUB_SERVER_URL/$GITHUB_REPOSITORY.git); PAGES_URL (default
# https://<owner>.github.io/<repo>); PUBLISH_TOKEN (the job's github.token: sent as an HTTP header through
# GIT_CONFIG_* variables, never written to disk or printed); ALLURE (the CLI, default `allure`); WORK_DIR
# (default $RUNNER_TEMP/allure-publish); GITHUB_STEP_SUMMARY, GITHUB_SHA, GITHUB_EVENT_NAME, GITHUB_REF_NAME,
# GITHUB_WORKFLOW (optional).
# Exit codes: 0 published (or nothing to publish: a warning), 1 failed, 2 usage error.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATEGORIES="${CATEGORIES:-$ROOT/config/allure-categories.json}"
PUSH_ATTEMPTS=3

die() {
  echo "ci-publish-allure: $*" >&2
  exit 1
}

usage() {
  echo "usage: $0 install <dir> | publish <report> <artifact-dir>..." >&2
  exit 2
}

bot_git() {
  git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" "$@"
}

sha256_of() {
  if command -v sha256sum >/dev/null; then
    sha256sum "$1" | cut -d ' ' -f 1
  else
    shasum -a 256 "$1" | cut -d ' ' -f 1
  fi
}

cmd_install() {
  [[ $# -eq 1 ]] || usage
  local dest=$1
  [[ -n "${ALLURE_VERSION:-}" && -n "${ALLURE_SHA256:-}" ]] || die "ALLURE_VERSION and ALLURE_SHA256 are required"
  local url="${ALLURE_URL:-https://github.com/allure-framework/allure2/releases/download/$ALLURE_VERSION/allure-$ALLURE_VERSION.zip}"
  mkdir -p "$dest"
  local zip="$dest/allure-$ALLURE_VERSION.zip"
  curl --fail --silent --show-error --location --retry 3 --output "$zip" "$url"
  local actual
  actual="$(sha256_of "$zip")"
  if [[ "$actual" != "$ALLURE_SHA256" ]]; then
    rm -f "$zip"
    die "checksum mismatch for allure-$ALLURE_VERSION.zip: expected $ALLURE_SHA256, got $actual"
  fi
  unzip -q -o "$zip" -d "$dest"
  rm -f "$zip"
  local bin="$dest/allure-$ALLURE_VERSION/bin"
  [[ -x "$bin/allure" ]] || die "the zip has no allure-$ALLURE_VERSION/bin/allure"
  if [[ -n "${GITHUB_PATH:-}" ]]; then echo "$bin" >>"$GITHUB_PATH"; fi
  echo "$bin"
}

# --- publish helpers --------------------------------------------------------------------------------------------

# Union of Java .properties files (key=value lines): the first file's key order, then new keys; a key with
# different values gets them joined with ", " in file order.
merge_properties() {
  awk '
    /^[[:space:]]*(#|!|$)/ { next }
    {
      i = index($0, "=")
      if (i == 0) next
      key = substr($0, 1, i - 1)
      value = substr($0, i + 1)
      if (!(key in values)) { order[++n] = key; values[key] = value; seen[key, value] = 1 }
      else if (!((key, value) in seen)) { values[key] = values[key] ", " value; seen[key, value] = 1 }
    }
    END { for (k = 1; k <= n; k++) print order[k] "=" values[order[k]] }
  ' "$@"
}

json_string() {
  # A JSON string literal for $1 (jq does the escaping).
  jq -Rn --arg s "$1" '$s'
}

# Keep the newest $2 entries of every Allure history file in directory $1 (trend files are arrays, newest first;
# history.json maps each test to its previous results, newest first).
trim_history() {
  local dir=$1 keep=$2 file tmp
  for file in history-trend.json duration-trend.json categories-trend.json retry-trend.json; do
    [[ -f "$dir/$file" ]] || continue
    tmp="$dir/$file.tmp"
    jq --argjson keep "$keep" 'if type == "array" then .[:$keep] else . end' "$dir/$file" >"$tmp"
    mv "$tmp" "$dir/$file"
  done
  if [[ -f "$dir/history.json" ]]; then
    tmp="$dir/history.json.tmp"
    jq --argjson keep "$keep" \
      'if type == "object" then map_values(if (.items | type) == "array" then .items |= .[:$keep] else . end) else . end' \
      "$dir/history.json" >"$tmp"
    mv "$tmp" "$dir/history.json"
  fi
}

# Numeric run folders of reports/<report>/ in the current directory, newest first.
run_folders() {
  local dir="reports/$1" entry
  [[ -d "$dir" ]] || return 0
  for entry in "$dir"/*/; do
    entry="${entry%/}"
    entry="${entry##*/}"
    if [[ "$entry" =~ ^[0-9]+$ ]]; then echo "$entry"; fi
  done | sort -rn
}

html_escape() {
  local s=$1
  s="${s//&/&amp;}"
  s="${s//</&lt;}"
  s="${s//>/&gt;}"
  printf '%s' "$s"
}

write_report_index() {
  local report=$1 run stats
  {
    printf '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8"><title>%s: Allure reports</title></head>\n' \
      "$(html_escape "$report")"
    printf '<body>\n<h1>Allure reports: %s</h1>\n' "$(html_escape "$report")"
    printf '<p><a href="latest/">Latest report</a> (its trend covers the last %s runs). <a href="../../">All reports</a></p>\n' \
      "$KEEP_RUNS"
    printf '<p>Full reports are kept for the newest %s runs; older runs are visible in the trend only.</p>\n' \
      "$KEEP_FOLDERS"
    printf '<ul>\n'
    while read -r run; do
      [[ -n "$run" ]] || continue
      stats="$(jq -r '.statistic | "passed \(.passed), failed \(.failed), broken \(.broken), skipped \(.skipped)"' \
        "reports/$report/$run/widgets/summary.json" 2>/dev/null || true)"
      printf '<li><a href="%s/">Run #%s</a> %s</li>\n' "$run" "$run" "$(html_escape "$stats")"
    done < <(run_folders "$report")
    printf '</ul>\n</body>\n</html>\n'
  } >"reports/$report/index.html"
}

write_root_index() {
  local entry name
  {
    printf '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8"><title>Petstore API tests: Allure reports</title></head>\n'
    printf '<body>\n<h1>Petstore API tests: Allure reports</h1>\n<ul>\n'
    for entry in reports/*/; do
      [[ -d "$entry" ]] || continue
      name="${entry%/}"
      name="${name##*/}"
      printf '<li>%s: <a href="reports/%s/latest/">latest</a>, <a href="reports/%s/">all runs</a></li>\n' \
        "$(html_escape "$name")" "$name" "$name"
    done
    printf '</ul>\n</body>\n</html>\n'
  } >index.html
}

# Put the generated report into the checkout in the current directory and commit it.
apply_report() {
  local report=$1 run=$2 generated=$3 newest old
  mkdir -p "reports/$report"
  rm -rf "reports/$report/$run"
  cp -R "$generated" "reports/$report/$run"
  newest="$(run_folders "$report" | head -n 1)"
  if [[ "$run" == "$newest" ]]; then
    rm -rf "reports/$report/latest"
    cp -R "$generated" "reports/$report/latest"
  else
    echo "ci-publish-allure: run $run is older than run $newest; latest/ stays at run $newest"
  fi
  while read -r old; do
    [[ -n "$old" ]] || continue
    echo "ci-publish-allure: pruning reports/$report/$old (keeping the newest $KEEP_FOLDERS run folders)"
    rm -rf "reports/${report:?}/$old"
  done < <(run_folders "$report" | tail -n +"$((KEEP_FOLDERS + 1))")
  write_report_index "$report"
  write_root_index
  touch .nojekyll
  git add -A
  bot_git commit --quiet -m "Allure report: $report #$run" -m "Run: ${RUN_URL:-unknown}" \
    -m "Commit: ${GITHUB_SHA:-unknown}"
}

# After a clean rebase the index pages may miss what the other commit added: rewrite them into our commit.
refresh_indexes() {
  local report=$1
  write_report_index "$report"
  write_root_index
  touch .nojekyll
  git add -A
  if ! git diff --cached --quiet; then
    bot_git commit --quiet --amend --no-edit
    echo "ci-publish-allure: index pages rewritten after the rebase"
  fi
}

cmd_publish() {
  [[ $# -ge 2 ]] || usage
  local report=$1
  shift
  [[ "$report" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "report name '$report' must match [a-z0-9][a-z0-9-]*"
  local run="${RUN_NUMBER:-}"
  [[ "$run" =~ ^[0-9]+$ ]] || die "RUN_NUMBER must be a number (got '$run')"
  KEEP_RUNS="${KEEP_RUNS:-20}"
  [[ "$KEEP_RUNS" =~ ^[0-9]+$ && "$KEEP_RUNS" -ge 2 ]] || die "KEEP_RUNS must be a number >= 2"
  KEEP_FOLDERS="${KEEP_FOLDERS:-5}"
  [[ "$KEEP_FOLDERS" =~ ^[0-9]+$ && "$KEEP_FOLDERS" -ge 1 ]] || die "KEEP_FOLDERS must be a number >= 1"
  command -v jq >/dev/null || die "jq is required"
  local branch="${PAGES_BRANCH:-gh-pages}"
  local remote="${PAGES_REMOTE:-}"
  if [[ -z "$remote" ]]; then
    [[ -n "${GITHUB_REPOSITORY:-}" ]] || die "set PAGES_REMOTE or GITHUB_REPOSITORY"
    remote="${GITHUB_SERVER_URL:-https://github.com}/$GITHUB_REPOSITORY.git"
  fi
  local pages_url="${PAGES_URL:-}"
  if [[ -z "$pages_url" && -n "${GITHUB_REPOSITORY:-}" ]]; then
    local owner="${GITHUB_REPOSITORY%%/*}"
    owner="$(printf '%s' "$owner" | tr '[:upper:]' '[:lower:]')"
    pages_url="https://$owner.github.io/${GITHUB_REPOSITORY#*/}"
  fi
  pages_url="${pages_url%/}"

  local work="${WORK_DIR:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/allure-publish}"
  rm -rf "$work"
  mkdir -p "$work"
  work="$(cd "$work" && pwd)"
  local results="$work/results" generated="$work/report" site="$work/site"
  mkdir -p "$results"

  # 1. Merge the artifacts' results.
  local artifact count=0 env_files=() file name
  for artifact in "$@"; do
    if [[ ! -d "$artifact/allure-results" ]]; then
      echo "ci-publish-allure: $artifact has no allure-results/, skipped"
      continue
    fi
    for file in "$artifact"/allure-results/*; do
      [[ -f "$file" ]] || continue
      name="${file##*/}"
      case "$name" in
        categories.json | executor.json) ;;
        environment.properties) env_files+=("$file") ;;
        *)
          if [[ -e "$results/$name" ]]; then
            echo "ci-publish-allure: $name appears in more than one artifact; keeping the first" >&2
          else
            cp "$file" "$results/$name"
          fi
          ;;
      esac
    done
    echo "ci-publish-allure: merged $artifact/allure-results"
  done
  count="$(find "$results" -maxdepth 1 -name '*-result.json' | wc -l | tr -d ' ')"
  if [[ "$count" -eq 0 ]]; then
    echo "::warning::ci-publish-allure: no Allure results in the artifacts; nothing published for $report"
    if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
      printf '## Allure report (%s)\n\nNo Allure results in this run; nothing was published.\n' "$report" \
        >>"$GITHUB_STEP_SUMMARY"
    fi
    return 0
  fi
  echo "ci-publish-allure: $count results"
  cp "$CATEGORIES" "$results/categories.json"
  {
    if [[ ${#env_files[@]} -gt 0 ]]; then merge_properties "${env_files[@]}"; fi
    echo "ci.report=$report"
    echo "ci.workflow=${GITHUB_WORKFLOW:-unknown}"
    echo "ci.run=$run"
    echo "ci.event=${GITHUB_EVENT_NAME:-unknown}"
    echo "ci.ref=${GITHUB_REF_NAME:-unknown}"
    echo "ci.commit=${GITHUB_SHA:-unknown}"
  } >"$results/environment.properties"
  local report_url="" latest_url=""
  if [[ -n "$pages_url" ]]; then
    report_url="$pages_url/reports/$report/$run/"
    latest_url="$pages_url/reports/$report/latest/"
  fi
  {
    printf '{\n'
    printf '  "name": "GitHub Actions",\n  "type": "github",\n'
    printf '  "buildOrder": %s,\n' "$run"
    printf '  "buildName": %s,\n' "$(json_string "$report #$run")"
    printf '  "buildUrl": %s,\n' "$(json_string "${RUN_URL:-}")"
    printf '  "reportName": %s,\n' "$(json_string "Petstore API tests: $report")"
    printf '  "reportUrl": %s\n' "$(json_string "$report_url")"
    printf '}\n'
  } >"$results/executor.json"

  # 2. The Pages branch (depth 1) and the report's history.
  if [[ -n "${PUBLISH_TOKEN:-}" ]]; then
    local basic
    basic="$(printf 'x-access-token:%s' "$PUBLISH_TOKEN" | base64 | tr -d '\n')"
    if [[ -n "${GITHUB_ACTIONS:-}" ]]; then echo "::add-mask::$basic"; fi
    export GIT_CONFIG_COUNT=1
    export GIT_CONFIG_KEY_0="http.${GITHUB_SERVER_URL:-https://github.com}/.extraheader"
    export GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $basic"
  fi
  local status=0
  git ls-remote --exit-code --heads "$remote" "$branch" >/dev/null || status=$?
  if [[ $status -eq 0 ]]; then
    git clone --quiet --depth 1 --single-branch --branch "$branch" "$remote" "$site"
  elif [[ $status -eq 2 ]]; then
    echo "ci-publish-allure: $branch does not exist yet; this run creates it"
    git init --quiet "$site"
    git -C "$site" checkout --quiet --orphan "$branch"
    git -C "$site" remote add origin "$remote"
  else
    die "cannot read $remote (git ls-remote exit $status)"
  fi
  local history="$site/reports/$report/latest/history"
  if [[ -d "$history" ]]; then
    cp -R "$history" "$results/history"
    trim_history "$results/history" "$((KEEP_RUNS - 1))"
    echo "ci-publish-allure: history from reports/$report/latest/history"
  else
    echo "ci-publish-allure: no history for $report yet (first report)"
  fi

  # 3. Generate.
  "${ALLURE:-allure}" generate "$results" --clean -o "$generated"
  [[ -f "$generated/index.html" ]] || die "allure generate wrote no index.html"

  # 4 and 5. Apply, commit, push with retries.
  cd "$site"
  apply_report "$report" "$run" "$generated"
  local attempt=1
  while ! git push --quiet origin "HEAD:refs/heads/$branch"; do
    if [[ $attempt -ge $PUSH_ATTEMPTS ]]; then
      die "push to $branch rejected $PUSH_ATTEMPTS times; giving up (the report is not published)"
    fi
    attempt=$((attempt + 1))
    echo "ci-publish-allure: push rejected; fetching $branch and rebasing (attempt $attempt of $PUSH_ATTEMPTS)"
    git fetch --quiet origin "+refs/heads/$branch:refs/remotes/origin/$branch" ||
      die "cannot fetch $branch"
    if bot_git rebase --quiet "origin/$branch"; then
      refresh_indexes "$report"
    else
      echo "ci-publish-allure: rebase conflict; applying the report again on top of origin/$branch"
      git rebase --abort
      git reset --quiet --hard "origin/$branch"
      apply_report "$report" "$run" "$generated"
    fi
  done
  echo "ci-publish-allure: published reports/$report/$run to $branch (push attempt $attempt)"

  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
      printf '## Allure report (%s)\n\n' "$report"
      if [[ -n "$report_url" ]]; then
        printf -- '- This run: %s\n- Latest: %s\n- All runs: %s/reports/%s/\n\n' \
          "$report_url" "$latest_url" "$pages_url" "$report"
      fi
      # shellcheck disable=SC2016 # the backticks are Markdown code spans, not command substitution
      printf 'Published to `%s` as `reports/%s/%s/` (%s results). GitHub Pages deploys it within a few minutes; ' \
        "$branch" "$report" "$run" "$count"
      printf 'the trend covers the last %s runs; full reports are kept for the newest %s.\n' \
        "$KEEP_RUNS" "$KEEP_FOLDERS"
    } >>"$GITHUB_STEP_SUMMARY"
  fi
}

[[ $# -ge 1 ]] || usage
command=$1
shift
case "$command" in
  install) cmd_install "$@" ;;
  publish) cmd_publish "$@" ;;
  *) usage ;;
esac
