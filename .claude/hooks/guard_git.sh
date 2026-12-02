#!/usr/bin/env bash
# PreToolUse (Bash): block pushes to main/master and force pushes. Exit 2 = blocked.
cmd=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("command",""))')
if echo "$cmd" | grep -Eq 'git[[:space:]]+push'; then
  if echo "$cmd" | grep -Eq -- '(--force|-f([[:space:]]|$)|--force-with-lease)'; then
    echo "Blocked by project hook: force push is not allowed." >&2; exit 2
  fi
  if echo "$cmd" | grep -Eq '(^|[[:space:]:])(main|master)([[:space:]]|$)'; then
    echo "Blocked by project hook: never push to main. Push a feat/<step> branch and open a PR." >&2; exit 2
  fi
  branch=$(git -C "$CLAUDE_PROJECT_DIR" branch --show-current 2>/dev/null)
  if [ "$branch" = "main" ] || [ "$branch" = "master" ]; then
    if ! echo "$cmd" | grep -Eq 'git[[:space:]]+push[[:space:]]+[^-[:space:]]+[[:space:]]+[^-[:space:]]+'; then
      echo "Blocked by project hook: current branch is $branch. Push a feat/<step> branch instead." >&2; exit 2
    fi
  fi
fi
exit 0
