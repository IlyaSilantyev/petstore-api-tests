#!/usr/bin/env bash
# PostToolUse (Edit|Write): format and lint-fix the edited Python file. Never blocks.
f=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))')
case "$f" in
  *.py) cd "$CLAUDE_PROJECT_DIR" && uv run --quiet ruff format "$f" >/dev/null 2>&1; uv run --quiet ruff check --fix "$f" >/dev/null 2>&1 ;;
esac
exit 0
