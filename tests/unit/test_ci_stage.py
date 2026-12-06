"""``scripts/ci-stage.sh`` (M5.1 CI stage wrapper; test added in M5.2).

Runs the script in a temporary directory with small shell commands standing in for make/pytest.
No network, no SUT.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci-stage.sh"
HEADER = "| Stage | Result | Outcome |\n| --- | --- | --- |\n"


def run_stage(
    cwd: Path, label: str, *command: str, outcome_grep: str | None = None
) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    if outcome_grep is not None:
        env["OUTCOME_GREP"] = outcome_grep
    return subprocess.run(
        [str(SCRIPT), label, *command],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def sh(script: str) -> tuple[str, str, str]:
    return ("bash", "-c", script)


def stages(cwd: Path) -> str:
    return (cwd / "reports" / "ci" / "stages.md").read_text(encoding="utf-8")


def test_usage_error_without_a_command(tmp_path: Path) -> None:
    proc = run_stage(tmp_path, "smoke")
    assert proc.returncode == 2
    assert "usage:" in proc.stderr
    assert not (tmp_path / "reports").exists()


def test_pass_row_uses_pytest_final_line_and_keeps_the_log(tmp_path: Path) -> None:
    out = "collected 3 items\n\n===== 111 passed, 64 xfailed in 2.89s =====\n"
    proc = run_stage(tmp_path, "smoke", *sh(f"printf '{out}'"))
    assert proc.returncode == 0
    assert "111 passed" in proc.stdout  # tee: the console still sees the output
    assert stages(tmp_path) == HEADER + "| smoke | PASS | `111 passed, 64 xfailed in 2.89s` |\n"
    assert (tmp_path / "reports" / "ci" / "smoke.log").read_text(encoding="utf-8") == out.replace("\\n", "\n")
    assert not list((tmp_path / "reports" / "ci").glob(".start-*"))  # the marker is removed


def test_failure_keeps_the_exit_code_and_appends_a_second_row(tmp_path: Path) -> None:
    run_stage(tmp_path, "smoke", *sh("echo '=== 1 passed in 0.10s ==='"))
    proc = run_stage(
        tmp_path, "regression", *sh("echo '=== 1 failed, 2 passed in 62.62s (0:01:02) ==='; exit 3")
    )
    assert proc.returncode == 3
    assert stages(tmp_path) == (
        HEADER
        + "| smoke | PASS | `1 passed in 0.10s` |\n"
        + "| regression | FAIL (exit 3) | `1 failed, 2 passed in 62.62s (0:01:02)` |\n"
    )


def test_stderr_is_logged_and_last_line_is_the_fallback(tmp_path: Path) -> None:
    proc = run_stage(tmp_path, "up", *sh("echo starting; echo 'boom: no daemon' >&2; echo; exit 1"))
    assert proc.returncode == 1
    assert stages(tmp_path).endswith("| up | FAIL (exit 1) | `boom: no daemon` |\n")


def test_outcome_grep_reads_table_rows_and_headings(tmp_path: Path) -> None:
    coverage = (
        "| Metric | Covered | Threshold | Result |\n"
        "| Operations (all 20) | 20/20 (100.0%) | yes (threshold 100%) | pass |\n"
        "| Documented responses covered | 34/36 (94.4%) | yes (threshold 90%) | pass |\n"
    )
    proc = run_stage(
        tmp_path,
        "coverage",
        *sh(f"printf '%s' '{coverage}'"),
        outcome_grep=r"^\| (Operations|Documented responses covered) ",
    )
    assert proc.returncode == 0
    assert stages(tmp_path).endswith(
        "| coverage | PASS | `Operations 20/20 (100.0%) - pass; "
        "Documented responses covered 34/36 (94.4%) - pass` |\n"
    )
    run_stage(
        tmp_path, "drift", *sh("echo '# Spec drift: no drift (exit 0)'; echo"), outcome_grep="^# Spec drift:"
    )
    assert stages(tmp_path).endswith("| drift | PASS | `Spec drift: no drift (exit 0)` |\n")


def test_pipes_and_backticks_are_escaped(tmp_path: Path) -> None:
    run_stage(tmp_path, "odd", *sh("echo 'a | b `c`'"))
    assert stages(tmp_path).endswith("| odd | PASS | `a \\| b 'c'` |\n")


def test_fresh_junit_is_copied_and_stale_junit_is_not(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    # A stage that writes reports/junit.xml. The mtime is pushed 5 s ahead because macOS bash 3.2 compares
    # `-nt` in whole seconds (CI's bash 5 compares nanoseconds).
    writer = (
        "import os, pathlib, time; p = pathlib.Path('reports/junit.xml'); p.parent.mkdir(exist_ok=True); "
        "p.write_text('<testsuites name=\"smoke\"/>'); t = time.time() + 5; os.utime(p, (t, t))"
    )
    assert run_stage(tmp_path, "smoke", sys.executable, "-c", writer).returncode == 0
    assert (reports / "ci" / "junit-smoke.xml").read_text(encoding="utf-8") == '<testsuites name="smoke"/>'

    # A stage that does not touch it (drift, coverage) gets no copy.
    os.utime(reports / "junit.xml", (1_000_000_000, 1_000_000_000))
    assert run_stage(tmp_path, "drift", *sh("echo ok")).returncode == 0
    assert not (reports / "ci" / "junit-drift.xml").exists()
