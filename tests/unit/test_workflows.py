"""Static checks of the GitHub Actions workflows (M5.1, M5.2). Parses the YAML; runs only the plan scripts.

No network, no GitHub. actionlint (with shellcheck) checks the syntax; these tests pin the project's own
rules: SHA pins, least privilege, rule 2 on the public monitor, and the plan for every dispatch input.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SETUP_ACTION = ROOT / ".github" / "actions" / "setup-project" / "action.yml"
PIN = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def load(path: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def tests_yml() -> dict[str, Any]:
    return load(WORKFLOWS / "tests.yml")


@pytest.fixture(scope="module")
def nightly() -> dict[str, Any]:
    return load(WORKFLOWS / "nightly.yml")


def all_steps(doc: dict[str, Any]) -> list[dict[str, Any]]:
    if "jobs" in doc:
        return [step for job in doc["jobs"].values() for step in job.get("steps", [])]
    return list(doc["runs"]["steps"])


def triggers(doc: dict[str, Any]) -> dict[str, Any]:
    return cast("dict[str, Any]", doc.get("on", doc.get(True)))  # PyYAML reads the key `on` as True


def test_third_party_actions_are_pinned_to_the_same_sha_everywhere() -> None:
    files = [*sorted(WORKFLOWS.glob("*.yml")), SETUP_ACTION]
    pins: dict[str, set[str]] = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        for step in all_steps(load(path)):
            uses = step.get("uses")
            if uses is None or uses.startswith("./"):
                continue
            assert PIN.match(uses), f"{path.name}: {uses} is not pinned to a full commit SHA"
            assert re.search(re.escape(uses) + r" # v\d+\.\d+\.\d+$", text, re.M), (
                f"{uses}: no version comment"
            )
            action, sha = uses.split("@")
            pins.setdefault(action, set()).add(sha)
    assert {a: len(s) for a, s in pins.items() if len(s) > 1} == {}
    assert set(pins) == {
        "actions/checkout",
        "actions/upload-artifact",
        "astral-sh/setup-uv",
        "grafana/setup-k6-action",
    }


def test_setup_is_shared_and_uses_uv_sync_locked() -> None:
    setup = SETUP_ACTION.read_text(encoding="utf-8")
    assert "uv sync --locked" in setup
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert "--frozen" not in text
        assert "astral-sh/setup-uv" not in text, f"{path.name}: use ./.github/actions/setup-project"
        assert not [s["run"] for s in all_steps(load(path)) if "uv sync" in s.get("run", "")]


def test_least_privilege(tests_yml: dict[str, Any], nightly: dict[str, Any]) -> None:
    for doc in (tests_yml, nightly):
        assert doc["permissions"] == {"contents": "read"}
    job_permissions = {
        name: job["permissions"]
        for doc in (tests_yml, nightly)
        for name, job in doc["jobs"].items()
        if "permissions" in job
    }
    assert job_permissions == {"notify": {"contents": "read", "issues": "write"}}
    for path in WORKFLOWS.glob("*.yml"):
        assert "secrets." not in path.read_text(encoding="utf-8")


def test_concurrency_never_cancels_main_or_nightly(
    tests_yml: dict[str, Any], nightly: dict[str, Any]
) -> None:
    assert tests_yml["concurrency"] == {
        "group": "tests-${{ github.event_name }}-${{ github.ref }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }
    assert nightly["concurrency"] == {
        "group": "nightly-${{ github.event_name }}-${{ github.ref }}",
        "cancel-in-progress": False,
    }


def test_nightly_triggers_match_tests_yml(tests_yml: dict[str, Any], nightly: dict[str, Any]) -> None:
    on = triggers(nightly)
    assert on["schedule"] == [{"cron": "30 2 * * *"}]
    assert set(on) == {"schedule", "workflow_dispatch"}
    for name in ("target", "suite"):
        mine = on["workflow_dispatch"]["inputs"][name]
        theirs = triggers(tests_yml)["workflow_dispatch"]["inputs"][name]
        assert (mine["options"], mine["default"]) == (theirs["options"], theirs["default"])


def test_public_monitor_runs_only_read_only_smoke_and_one_spec_get(nightly: dict[str, Any]) -> None:
    public = nightly["jobs"]["public"]
    assert public["continue-on-error"] is True
    assert public["env"] == {"ENV": "public"}
    runs = [step["run"] for step in public["steps"] if "run" in step]
    make_calls = [re.findall(r"\bmake\b[^\n;&|]*", run) for run in runs]
    assert [call for calls in make_calls for call in calls] == [
        "make smoke",
        "make drift DRIFT_ARGS=--public",
    ]
    assert "PETSTORE_BASE_URL" not in str(public)
    # No other job targets the public site.
    for name, job in nightly["jobs"].items():
        if name != "public":
            assert "public" not in str(job.get("env", {})), name


def test_gating_and_non_gating_jobs(nightly: dict[str, Any]) -> None:
    jobs = nightly["jobs"]
    assert {n for n, j in jobs.items() if j.get("continue-on-error")} == {"public", "load"}
    assert "make contract-explore" in str(jobs["contract-explore"]["steps"])
    assert "make contract\n" not in str(jobs["contract-explore"]["steps"])
    local_runs = " ".join(step.get("run", "") for step in jobs["local"]["steps"])
    for stage in ("make smoke", "make regression", "--fail-under-operations 100", "make drift"):
        assert stage in local_runs
    notify = jobs["notify"]
    assert notify["needs"] == ["plan", "local", "contract-explore", "public"]
    assert "github.event_name == 'schedule'" in notify["if"]
    labels = [step["run"].split()[1] for step in notify["steps"] if "run" in step]
    assert labels == ["ci-failure", "public-monitor"]
    assert all(step["run"].startswith("scripts/ci-notify.sh ") for step in notify["steps"] if "run" in step)


def plan_script(doc: dict[str, Any], job: str) -> str:
    return next(step["run"] for step in doc["jobs"][job]["steps"] if step.get("id") == "plan")


def run_plan(script: str, tmp_path: Path, **env: str) -> tuple[int, dict[str, str], str]:
    output = tmp_path / "output"
    output.write_text("", encoding="utf-8")
    proc = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        env={
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    lines = output.read_text(encoding="utf-8").splitlines()
    return proc.returncode, dict(line.split("=", 1) for line in lines), proc.stdout


NIGHTLY_PLANS = {
    # (event, target, suite): (local, smoke, regression, explore, load, public)
    ("schedule", "local", "full"): "local smoke regression explore load public",
    ("workflow_dispatch", "local", "smoke"): "local smoke",
    ("workflow_dispatch", "local", "regression"): "local regression",
    ("workflow_dispatch", "local", "contract"): "explore",
    ("workflow_dispatch", "local", "full"): "local smoke regression explore load",
    ("workflow_dispatch", "public", "smoke"): "public",
    ("workflow_dispatch", "public", "full"): "public",
}


@pytest.mark.parametrize(("key", "expected"), NIGHTLY_PLANS.items(), ids=["-".join(k) for k in NIGHTLY_PLANS])
def test_nightly_plan(
    nightly: dict[str, Any], tmp_path: Path, key: tuple[str, str, str], expected: str
) -> None:
    event, target, suite = key
    code, outputs, _ = run_plan(
        plan_script(nightly, "plan"), tmp_path, EVENT=event, TARGET=target, SUITE=suite
    )
    assert code == 0
    names = ("local", "smoke", "regression", "explore", "load", "public")
    assert outputs == {n: str(n in expected.split()).lower() for n in names}


@pytest.mark.parametrize("job", ["nightly:plan", "tests:verify"])
@pytest.mark.parametrize("suite", ["contract", "regression"])
def test_public_contract_and_regression_fail_fast(
    tests_yml: dict[str, Any], nightly: dict[str, Any], tmp_path: Path, job: str, suite: str
) -> None:
    doc, name = (nightly, "plan") if job == "nightly:plan" else (tests_yml, "verify")
    code, outputs, stdout = run_plan(
        plan_script(doc, name), tmp_path, EVENT="workflow_dispatch", TARGET="public", SUITE=suite
    )
    assert code == 1
    assert outputs == {}
    assert f"::error::suite={suite} cannot run against target=public" in stdout
    assert "CLAUDE.md rule 2" in stdout


TESTS_PLANS = {
    ("local", "smoke"): "api smoke",
    ("local", "regression"): "api regression",
    ("local", "contract"): "contract",
    ("local", "full"): "api smoke regression contract load",
    ("public", "smoke"): "api smoke",
    ("public", "full"): "api smoke",
}


@pytest.mark.parametrize(("key", "expected"), TESTS_PLANS.items(), ids=["-".join(k) for k in TESTS_PLANS])
def test_tests_yml_plan(
    tests_yml: dict[str, Any], tmp_path: Path, key: tuple[str, str], expected: str
) -> None:
    target, suite = key
    code, outputs, _ = run_plan(plan_script(tests_yml, "verify"), tmp_path, TARGET=target, SUITE=suite)
    assert code == 0
    names = ("api", "smoke", "regression", "contract", "load")
    assert outputs == {"env": target, **{n: str(n in expected.split()).lower() for n in names}}
