"""NFR-01 (brief M4.3 item 3, ``docs/test-cases/e2e-nfr.md``): population, nearest-rank p95, verdicts,
soft reporting, merged across xdist workers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from petstore.utils import nfr
from petstore.utils.allure_report import CATEGORIES_PATH, categorize
from petstore.utils.coverage_recorder import CallRecord, RecordedCall

pytestmark = pytest.mark.unit

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def rec(
    ms: float | list[tuple[int, float]],
    *,
    node: str | None = "t.py::test",
    setup: bool = False,
    cleanup: bool = False,
    path: str = "/pet/{petId}",
) -> RecordedCall:
    attempts = [(200, ms)] if isinstance(ms, int | float) else ms
    call = CallRecord("GET", path, "getPetById", attempts[-1][0], attempts=tuple(attempts))
    return RecordedCall(call, "gw0", node, None, cleanup, setup)


def test_nearest_rank() -> None:
    values = [float(v) for v in range(1, 21)]  # 1..20
    assert nfr.nearest_rank(values, 95) == 19  # ceil(0.95 * 20) = 19
    assert nfr.nearest_rank(values, 50) == 10
    assert nfr.nearest_rank(values, 100) == 20
    assert nfr.nearest_rank([5.0], 95) == 5
    assert nfr.nearest_rank([3.0, 1.0, 2.0], 1) == 1  # rank ceil(0.03) = 1
    with pytest.raises(ValueError, match="no values"):
        nfr.nearest_rank([], 95)
    with pytest.raises(ValueError, match="percentile"):
        nfr.nearest_rank([1.0], 0)


def test_population_excludes_setup_cleanup_and_calls_outside_tests_and_counts_retries() -> None:
    records = [
        rec(10),
        rec([(503, 7.0), (200, 11.0)]),  # a retried attempt is its own sample
        rec(900, setup=True),
        rec(900, cleanup=True),
        rec(900, node=None),
    ]
    samples = nfr.samples_from(records)
    assert [(s.status, s.ms) for s in samples] == [(200, 10), (503, 7.0), (200, 11.0)]
    assert samples[1].label == "GET /pet/{petId} -> 503 (7 ms)"


def test_verdicts() -> None:
    twenty = [rec(float(ms)) for ms in range(1, 21)]
    assert nfr.build_report(twenty, "local").verdict == nfr.PASS
    assert nfr.MIN_SAMPLES == 10  # G4 (M4.5): lowered from 20
    assert nfr.build_report(twenty[:10], "local").verdict == nfr.PASS
    assert nfr.build_report(twenty[:9], "local").verdict == nfr.INSUFFICIENT
    assert nfr.build_report(twenty, "public").verdict == nfr.NOT_APPLICABLE
    assert nfr.build_report([], "local").verdict == nfr.INSUFFICIENT
    # p95 is the 19th of 20: 18 fast + 2 slow -> p95 slow -> breach
    slow = [rec(10.0)] * 18 + [rec(800.0), rec(2000.0)]
    assert nfr.build_report(slow, "local").p95 == 800.0
    assert nfr.build_report(slow, "local").verdict == nfr.BREACH  # 800 is not < 800
    one_slow = [rec(10.0)] * 19 + [rec(5000.0)]
    assert nfr.build_report(one_slow, "local").verdict == nfr.PASS  # p95 ignores the single outlier


def test_report_contents_and_allure_mapping() -> None:
    slow = [rec(10.0, path=f"/p{i}") for i in range(18)] + [rec(950.0), rec(1200.0)]
    report = nfr.build_report(slow, "local", "run1")
    data = report.to_json()
    assert data["id"] == "NFR-01"
    assert data["verdict"] == "breach"
    assert (data["samples"], data["p50_ms"], data["p95_ms"], data["max_ms"]) == (20, 10.0, 950.0, 1200.0)
    assert data["slowest"][:2] == ["GET /pet/{petId} -> 200 (1200 ms)", "GET /pet/{petId} -> 200 (950 ms)"]
    assert len(data["slowest"]) == 5
    assert data["soft"] is True
    assert report.allure_status == "failed"
    assert report.message.startswith("NFR-01 soft breach: p95 950 ms >= 800 ms")
    assert categorize("failed", report.message) == ["Soft NFR breach (does not fail the run)"]
    text = report.render_text()
    assert "samples: 20   p50: 10 ms   p95: 950 ms   max: 1200 ms" in text
    assert nfr.build_report(slow[:9], "local").allure_status == "skipped"
    assert nfr.build_report(slow[:9], "local").message.startswith("NFR-01 insufficient samples: 9 < 10")
    assert nfr.build_report(slow[:10], "local").allure_status == "passed"  # 10 fast samples: a verdict
    assert nfr.build_report(slow, "public").message.startswith("NFR-01 not applicable: env 'public'")
    assert nfr.build_report([rec(1.0)] * 20, "local").allure_status == "passed"
    assert "(none)" in nfr.build_report([], "local").render_text()


def test_write_report_replaces_report_and_appends_history(tmp_path: Path) -> None:
    for ms in (10.0, 20.0):
        nfr.write_report(nfr.build_report([rec(ms)] * 20, "local"), tmp_path)
    assert json.loads((tmp_path / "nfr-01.json").read_text())["p95_ms"] == 20.0
    history = (tmp_path / "history.jsonl").read_text().splitlines()
    assert [json.loads(line)["p95_ms"] for line in history] == [10.0, 20.0]


def test_is_smoke_run() -> None:
    assert nfr.is_smoke_run("smoke")
    assert nfr.is_smoke_run(" smoke ")
    assert not nfr.is_smoke_run("not unit and not contract")
    assert not nfr.is_smoke_run("")
    assert not nfr.is_smoke_run(None)


# Wired: the real conftest, -m smoke under xdist, a mock transport

SMOKE_MODULE = """
import allure
import httpx
import pytest

from petstore.client import PetstoreClient


@pytest.fixture(scope="session")
def api(settings, coverage_recorder):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    callbacks = [coverage_recorder] if coverage_recorder else []
    with PetstoreClient(settings, transport=transport, response_callbacks=callbacks) as client:
        yield client


@pytest.mark.smoke
@pytest.mark.parametrize("n", range(CASES))
def test_smoke_calls(api, cleanup, coverage_recorder, n):
    with coverage_recorder.setup_phase():
        api.store.get_inventory()  # setup: excluded
    cleanup.register_user("qa_x_1")  # its delete is cleanup: excluded
    api.user.logout_user()
    api.store.get_inventory()


def test_not_smoke(api):
    api.user.logout_user()
"""


def run_smoke(
    tmp_path: Path, cases: int, *args: str, run_id: str | None = None
) -> subprocess.CompletedProcess[str]:
    (tmp_path / "conftest.py").write_text(ROOT_CONFTEST.read_text())
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    smoke\n")
    (tmp_path / "unit").mkdir(exist_ok=True)  # the rule-3 check skips unit/
    (tmp_path / "unit" / "test_smoke.py").write_text(
        textwrap.dedent(SMOKE_MODULE).replace("CASES", str(cases))
    )
    env = {
        **os.environ,
        "PETSTORE_COVERAGE_DIR": str(tmp_path / "cov"),
        "PETSTORE_NFR_DIR": str(tmp_path / "nfr"),
    }
    env.pop("PETSTORE_COVERAGE", None)
    env.pop("PETSTORE_BASE_URL", None)
    if run_id is not None:
        env["RUN_ID"] = run_id
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--alluredir={tmp_path / 'ar'}", *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_wired_smoke_run_merges_workers(tmp_path: Path) -> None:
    done = run_smoke(tmp_path, 12, "-m", "smoke", "-n", "2")
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads((tmp_path / "nfr" / "nfr-01.json").read_text())
    assert report["id"] == "NFR-01"
    assert report["samples"] == 24  # 12 tests x 2 own calls; setup and cleanup calls left out
    assert report["verdict"] == "pass"
    assert "NFR-01 response times" in done.stdout
    assert "verdict: pass" in done.stdout
    assert {p.name for p in (tmp_path / "cov").iterdir()} == {"raw-gw0.jsonl", "raw-gw1.jsonl"}
    session = [
        json.loads(p.read_text())
        for p in (tmp_path / "ar").glob("*-result.json")
        if "session-report" in p.read_text()
    ]
    assert len(session) == 1
    assert session[0]["status"] == "passed"
    assert {"name": "as_id", "value": "NFR-01"} in session[0]["labels"]
    assert {"name": "severity", "value": "minor"} in session[0]["labels"]
    assert session[0]["attachments"][0]["name"] == "NFR-01 response times"
    attachment = (tmp_path / "ar" / session[0]["attachments"][0]["source"]).read_text()
    assert "samples: 24" in attachment


def test_wired_smoke_run_with_few_samples_and_non_smoke_runs(tmp_path: Path) -> None:
    done = run_smoke(tmp_path, 3, "-m", "smoke", "-p", "no:xdist")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "NFR-01 insufficient samples: 6 < 10" in done.stdout
    (tmp_path / "nfr" / "nfr-01.json").unlink()
    done = run_smoke(tmp_path, 3, "-p", "no:xdist")  # not a -m smoke run: no report
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (tmp_path / "nfr" / "nfr-01.json").exists()
    assert "NFR-01" not in done.stdout


def test_nfr_01_result_survives_a_later_stage_in_the_same_alluredir(tmp_path: Path) -> None:
    """CI's smoke-then-regression sequence in one job (M6.2 MAJ-1): both stages write to one
    ``allure-results/`` without ``--clean-alluredir``. The smoke stage's NFR-01 session result must reach the
    published report; each session re-writes ``environment.properties`` and ``categories.json`` (M5.3), so the
    last stage's values win."""
    results = tmp_path / "ar"
    done = run_smoke(tmp_path, 12, "-m", "smoke", "-n", "1", run_id="smokerun")
    assert done.returncode == 0, done.stdout + done.stderr
    done = run_smoke(tmp_path, 12, "-n", "1", run_id="regrrun")  # the regression stage: not a smoke run
    assert done.returncode == 0, done.stdout + done.stderr
    texts = [p.read_text() for p in results.glob("*-result.json")]
    session = [json.loads(text) for text in texts if "session-report" in text]
    assert len(session) == 1
    assert {"name": "as_id", "value": "NFR-01"} in session[0]["labels"]
    assert (results / session[0]["attachments"][0]["source"]).is_file()
    # 12 smoke cases from each stage plus test_not_smoke from the second, plus the session result.
    assert len(texts) == 12 + 13 + 1
    props = (results / "environment.properties").read_text()
    assert "run.id=regrrun\n" in props
    assert "workers=1\n" in props
    assert (results / "categories.json").read_text() == CATEGORIES_PATH.read_text()
