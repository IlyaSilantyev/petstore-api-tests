#!/usr/bin/env bash
# Stop: run `make verify` once. On failure, ask the agent to fix it (exit 2), but never loop:
# if this stop is already a retry (stop_hook_active), report and let it stop.
active=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("stop_hook_active", False))')
cd "$CLAUDE_PROJECT_DIR" || exit 0
[ -f Makefile ] || exit 0
# Skip when nothing in the working tree changed (saves time and tokens).
git diff --quiet HEAD -- 2>/dev/null && [ -z "$(git ls-files --others --exclude-standard)" ] && exit 0
out=$(make verify 2>&1) && exit 0
if [ "$active" = "True" ]; then exit 0; fi
echo "make verify failed. Fix it before finishing:" >&2
echo "$out" | tail -40 >&2
exit 2
