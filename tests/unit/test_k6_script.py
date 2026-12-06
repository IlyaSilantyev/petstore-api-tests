"""NFR-02 k6 load smoke (``perf/k6/``, M4.4): static checks only. No k6, no network."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "perf" / "k6" / "load_smoke.js"
RUNNER = ROOT / "perf" / "k6" / "run.sh"
ALLOWED = ("localhost", "127.0.0.1", "petstore")


@pytest.fixture(scope="module")
def script() -> str:
    return SCRIPT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def runner() -> str:
    return RUNNER.read_text(encoding="utf-8")


def test_script_guard_allows_only_local_hosts(script: str) -> None:
    match = re.search(r"const ALLOWED_HOSTS = \[([^\]]*)\];", script)
    assert match, "ALLOWED_HOSTS list missing"
    hosts = tuple(h.strip().strip("'\"") for h in match.group(1).split(","))
    assert hosts == ALLOWED
    # The guard runs first in setup() and aborts the test.
    setup = script.split("export function setup()", 1)[1]
    assert setup.index("ALLOWED_HOSTS.includes(host)") < setup.index("http.")
    assert "exec.test.abort(" in setup
    assert "'petstore.swagger.io'" in script  # blockHostnames


def test_script_thresholds_and_load_shape(script: str) -> None:
    # G4 (M4.5): gated on the load phase only; setup/teardown requests are never gated.
    assert re.search(r"'http_req_failed\{phase:load\}':\s*\['rate==0'\]", script)
    assert re.search(r"'http_req_duration\{phase:load\}':\s*\['p\(95\)<500'\]", script)
    assert re.search(r"'http_reqs\{phase:load\}':\s*\['count>0'\]", script)
    thresholds = script.split("thresholds: {", 1)[1].split("\n  },", 1)[0]
    gated = re.findall(r"^\s*'?([\w{}:]+)'?:\s*\[", thresholds, re.M)
    assert sorted(gated) == [
        "http_req_duration{phase:load}",
        "http_req_failed{phase:load}",
        "http_reqs{phase:load}",
    ]
    assert "tags: { phase: 'load' }" in script.split("const GET_PARAMS", 1)[1].split("\n", 1)[0]
    assert re.search(r"executor:\s*'constant-vus'", script)
    assert re.search(r"vus:\s*5,", script)
    assert re.search(r"duration:\s*'60s'", script)
    assert "sleep" + "(" not in script  # no think time (split: rule-1 scan in test_polling.py)


def test_load_phase_is_read_only(script: str) -> None:
    load = script.split("export default function", 1)[1].split("export function teardown", 1)[0]
    assert set(re.findall(r"http\.(\w+)\(", load)) == {"get"}
    for path in ("/pet/${data.petId}", "/store/order/${data.orderId}", "/store/inventory"):
        assert path in load
    assert "/pet/findByStatus?status=available" in load


def test_runner_guard_lists_the_same_hosts(runner: str) -> None:
    assert "localhost | 127.0.0.1 | petstore)" in runner
    assert '"${ENV:-local}" == "local"' in runner
    # The refusal happens before k6 starts.
    assert runner.index('refuse "host') < runner.index("k6 run")


@pytest.mark.parametrize(
    "url",
    [
        "https://petstore.swagger.io/v2",
        "http://localhost@petstore.swagger.io/v2",
        "http://localhost.evil.example/api",
        "ftp://localhost/api",
    ],
)
def test_runner_refuses_non_local_urls(url: str) -> None:
    # Exits 2 in the guard, before `command -v k6` and before any request.
    proc = subprocess.run(
        [str(RUNNER)],
        env={"PATH": "/usr/bin:/bin", "PETSTORE_BASE_URL": url, "ENV": "local"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2, proc.stderr
    assert "REFUSED" in proc.stderr


def test_runner_refuses_non_local_env() -> None:
    proc = subprocess.run(
        [str(RUNNER)],
        env={"PATH": "/usr/bin:/bin", "PETSTORE_BASE_URL": "http://localhost:1/api", "ENV": "public"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert "ENV='public'" in proc.stderr
