"""``scripts/ci-notify.sh`` (nightly failure issues, M5.2) against a stub ``gh`` on ``PATH``.

The stub records every call and answers from environment variables, so each branch (new label, new issue,
comment on the open issue, gh errors) runs without GitHub. No network.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci-notify.sh"
RUN_URL = "https://github.com/o/r/actions/runs/123"
SEP = "\x1f"  # between the arguments of one call
RS = "\x1e"  # after each call (bodies contain newlines)

# Answers like gh does after applying --jq. STUB_FAIL names subcommands ("issue list") that exit 1.
# `label list` answers STUB_LABELS the first time and STUB_LABELS_LATER (default: the same) afterwards.
STUB_GH = r"""#!/usr/bin/env bash
(IFS=$'\x1f'; printf '%s\036' "$*") >>"$GH_LOG"
cmd="$1 $2"
if [[ ",${STUB_FAIL:-}," == *",$cmd,"* ]]; then
  echo "gh: HTTP 502 for $cmd" >&2
  exit 1
fi
case "$cmd" in
  "label list")
    labels="${STUB_LABELS:-}"
    if [[ -e "$GH_LOG.listed" ]]; then labels="${STUB_LABELS_LATER-$labels}"; fi
    touch "$GH_LOG.listed"
    if [[ -n "$labels" ]]; then printf '%s\n' "$labels"; fi ;;
  "label create") ;;
  "issue list") if [[ -n "${STUB_OPEN_ISSUE:-}" ]]; then printf '%s\n' "$STUB_OPEN_ISSUE"; fi ;;
  "issue comment") echo "https://github.com/o/r/issues/$3#issuecomment-1" ;;
  "issue create") echo "https://github.com/o/r/issues/99" ;;
  *) echo "stub gh: unexpected $cmd" >&2; exit 64 ;;
esac
exit 0
"""


def notify(
    tmp_path: Path,
    *args: str,
    labels: str = "",
    labels_later: str | None = None,
    open_issue: str = "",
    fail: str = "",
    run_url: str | None = RUN_URL,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]], str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(STUB_GH, encoding="utf-8")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    summary = tmp_path / "summary.md"
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
        "GH_LOG": str(log),
        "STUB_LABELS": labels,
        "STUB_OPEN_ISSUE": open_issue,
        "STUB_FAIL": fail,
        "GITHUB_SHA": "abc1234",
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    if labels_later is not None:
        env["STUB_LABELS_LATER"] = labels_later
    if run_url is not None:
        env["RUN_URL"] = run_url
    proc = subprocess.run(
        [str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30, check=False
    )
    raw = log.read_text(encoding="utf-8") if log.exists() else ""
    calls = [record.split(SEP) for record in raw.split(RS) if record]
    return proc, calls, summary.read_text(encoding="utf-8") if summary.exists() else ""


ARGS = ("ci-failure", "Nightly run failed", "local: failure; contract-explore: success")


def subcommands(calls: list[list[str]]) -> list[str]:
    return [f"{c[0]} {c[1]}" for c in calls]


def test_first_failure_creates_the_label_and_an_issue(tmp_path: Path) -> None:
    proc, calls, summary = notify(tmp_path, *ARGS, labels="bug\nci-failures")  # no exact match
    assert proc.returncode == 0, proc.stderr
    assert subcommands(calls) == ["label list", "label create", "issue list", "issue create"]
    assert calls[1][2] == "ci-failure"
    issue_list = calls[2]
    assert issue_list[issue_list.index("--label") + 1] == "ci-failure"
    assert issue_list[issue_list.index("--state") + 1] == "open"
    create = calls[3]
    assert create[create.index("--title") + 1] == "Nightly run failed"
    assert create[create.index("--label") + 1] == "ci-failure"
    body = create[create.index("--body") + 1]
    assert "**local: failure; contract-explore: success**" in body
    assert f"- Run: {RUN_URL}" in body
    assert "- Commit: abc1234" in body
    assert "ci-notify: opened a new issue (ci-failure): https://github.com/o/r/issues/99" in proc.stdout
    assert summary == "- opened a new issue (ci-failure): https://github.com/o/r/issues/99\n"


def test_open_issue_gets_a_comment_and_no_new_issue(tmp_path: Path) -> None:
    proc, calls, _ = notify(tmp_path, *ARGS, labels="ci-failure\npublic-monitor", open_issue="41")
    assert proc.returncode == 0, proc.stderr
    assert subcommands(calls) == ["label list", "issue list", "issue comment"]
    comment = calls[2]
    assert comment[2] == "41"
    assert f"- Run: {RUN_URL}" in comment[comment.index("--body") + 1]
    assert "commented on open issue #41 (ci-failure)" in proc.stdout


def test_public_monitor_uses_its_own_label(tmp_path: Path) -> None:
    proc, calls, _ = notify(
        tmp_path, "public-monitor", "Public site monitor failed", "smoke: failure", labels="ci-failure"
    )
    assert proc.returncode == 0, proc.stderr
    assert subcommands(calls) == ["label list", "label create", "issue list", "issue create"]
    assert calls[1][2] == "public-monitor"
    assert calls[2][calls[2].index("--label") + 1] == "public-monitor"


def test_label_created_concurrently_is_accepted(tmp_path: Path) -> None:
    # label create fails because another run just made it; the second check finds it, so the script goes on.
    proc, calls, _ = notify(tmp_path, *ARGS, labels="", labels_later="ci-failure", fail="label create")
    assert proc.returncode == 0, proc.stderr
    assert subcommands(calls) == ["label list", "label create", "label list", "issue list", "issue create"]


def test_label_create_error_fails_without_creating_an_issue(tmp_path: Path) -> None:
    proc, calls, _ = notify(tmp_path, *ARGS, labels="", fail="label create")
    assert proc.returncode == 1
    assert subcommands(calls) == ["label list", "label create", "label list"]


def test_issue_list_error_fails_without_creating_an_issue(tmp_path: Path) -> None:
    proc, calls, summary = notify(tmp_path, *ARGS, labels="ci-failure", fail="issue list")
    assert proc.returncode == 1
    assert subcommands(calls) == ["label list", "issue list"]
    assert "HTTP 502" in proc.stderr
    assert summary == ""


def test_comment_error_fails_the_step(tmp_path: Path) -> None:
    proc, calls, _ = notify(tmp_path, *ARGS, labels="ci-failure", open_issue="41", fail="issue comment")
    assert proc.returncode == 1
    assert subcommands(calls) == ["label list", "issue list", "issue comment"]


def test_missing_run_url_or_arguments_exit_2_before_any_gh_call(tmp_path: Path) -> None:
    proc, calls, _ = notify(tmp_path, *ARGS, run_url=None)
    assert proc.returncode == 2
    assert "RUN_URL" in proc.stderr
    assert calls == []
    proc, calls, _ = notify(tmp_path, "ci-failure", "title only")
    assert proc.returncode == 2
    assert "usage:" in proc.stderr
    assert calls == []
