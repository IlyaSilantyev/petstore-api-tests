"""Rule 3 checked at collection (G2 F6) and the ``writes`` skip on read-only environments (decision C8)."""

from __future__ import annotations

import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import allure
import pytest

from petstore.config import REPO_ROOT
from petstore.utils import coverage_recorder, coverage_report, schema
from petstore.utils.collection_rules import (
    ALLURE_ID_PATTERN,
    LOCAL_ONLY_MARKER,
    SUITE_MARKERS,
    WRITE_FIXTURES,
    collection_report,
    rule_violations,
    skip_local_only,
)

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def fake_item(*decorators: Any, fixtures: tuple[str, ...] = (), nodeid: str = "t.py::test_x") -> pytest.Item:
    def test_x() -> None: ...

    for decorate in decorators:
        test_x = decorate(test_x)
    marks = list(getattr(test_x, "pytestmark", []))
    item = SimpleNamespace(
        nodeid=nodeid,
        fixturenames=list(fixtures),
        iter_markers=lambda name=None: [m for m in marks if name is None or m.name == name],
        get_closest_marker=lambda name: next((m for m in marks if m.name == name), None),
    )
    return cast(pytest.Item, item)


@pytest.mark.parametrize("value", ["PET-01", "STO-11", "USR-14", "E2E-02", "NFR-01", "CON-01"])
def test_valid_allure_ids(value: str) -> None:
    assert ALLURE_ID_PATTERN.match(value)


@pytest.mark.parametrize(
    "value", ["PET-1", "PET-001", "pet-01", "NEW-USR-1", "ORD-01", " PET-01", "CON-1", "CON-001"]
)
def test_invalid_allure_ids(value: str) -> None:
    assert not ALLURE_ID_PATTERN.match(value)


def test_the_rule_constants() -> None:
    assert {"smoke", "regression", "negative", "contract", "e2e", "known_issue"} == SUITE_MARKERS
    assert {"pet_factory", "order_factory", "user_factory", "cleanup"} <= WRITE_FIXTURES


def test_a_compliant_item_has_no_violations() -> None:
    item = fake_item(allure.id("PET-01"), pytest.mark.smoke, pytest.mark.writes, fixtures=("pet_factory",))
    assert rule_violations(item) == []
    assert collection_report([item]) == ""


def test_each_violation_is_reported() -> None:
    assert rule_violations(fake_item(pytest.mark.smoke)) == ["needs exactly one @allure.id, has 0: []"]
    two = fake_item(allure.id("PET-01"), allure.id("PET-02"), pytest.mark.smoke)
    assert rule_violations(two) == ["needs exactly one @allure.id, has 2: ['PET-01', 'PET-02']"]
    bad = rule_violations(fake_item(allure.id("PET-1"), pytest.mark.smoke))
    assert bad == ["@allure.id('PET-1') does not match ^(PET|STO|USR|E2E|NFR|CON)-\\d{2}$"]
    assert rule_violations(fake_item(allure.id("PET-01"))) == [
        "needs a suite marker: one of contract, e2e, known_issue, negative, regression, smoke"
    ]
    writes = rule_violations(fake_item(allure.id("PET-01"), pytest.mark.smoke, fixtures=("cleanup", "api")))
    assert writes == ["uses cleanup but is not marked `writes` (decision C8)"]
    report = collection_report([fake_item(nodeid="a.py::t"), fake_item(allure.id("X"), nodeid="b.py::t")])
    assert report.count("a.py::t: ") == 2
    assert report.count("b.py::t: ") == 2


def test_paths_reuse_repo_root() -> None:
    """F14: one repository root for config, spec, schema and coverage paths."""
    assert coverage_recorder.OUTPUT_DIR == REPO_ROOT / "reports" / "coverage"
    assert coverage_report.SPEC_PATH == schema.SPEC_PATH == REPO_ROOT / "openapi" / "swagger.json"
    assert not hasattr(coverage_recorder, "ROOT")


# The real conftest wiring


SUITE_FILE = """
    import allure
    import pytest

    pytestmark = pytest.mark.smoke

    @allure.id("STO-01")
    def test_reads(api):
        assert api.settings.read_only in (True, False)

    @allure.id("PET-01")
    @pytest.mark.writes
    def test_writes(pet_factory):
        raise AssertionError("never runs in these checks")

    @allure.id("PET-14")
    @pytest.mark.writes
    @pytest.mark.parametrize("n", [1, 2])
    def test_writes_param(cleanup, n):
        raise AssertionError("never runs in these checks")
    """


def wired(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, **files: str) -> None:
    monkeypatch.setenv("PETSTORE_COVERAGE", "0")
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    for name, source in files.items():
        path = pytester.path / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source))


def run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:randomly", *args)


def test_rule_violations_fail_collection(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    wired(
        pytester,
        monkeypatch,
        test_bad="""
        import allure
        import pytest

        def test_no_id_no_marker():
            pass

        @allure.id("PET-1")
        @pytest.mark.regression
        def test_bad_id():
            pass

        @allure.id("PET-02")
        @pytest.mark.smoke
        def test_factory_without_writes(user_factory):
            pass
        """,
    )
    result = run(pytester, "--collect-only", "-q")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(
        [
            "*CLAUDE.md rule 3 / decision C8 violations:",
            "*test_bad.py::test_no_id_no_marker: needs exactly one @allure.id, has 0*",
            "*test_bad.py::test_no_id_no_marker: needs a suite marker*",
            "*test_bad.py::test_bad_id: @allure.id('PET-1') does not match*",
            "*::test_factory_without_writes: uses cleanup, resources, user_factory but is not marked*",
        ]
    )


def test_unit_directory_is_exempt(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    wired(pytester, monkeypatch, **{"unit/test_framework": "def test_plain():\n    pass\n"})
    run(pytester).assert_outcomes(passed=1)


def test_public_collection_skips_every_writes_test_without_a_write_call(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    wired(pytester, monkeypatch, test_suite=SUITE_FILE)
    collected = run(pytester, "--env", "public", "-m", "smoke", "--collect-only", "-q")
    assert collected.ret == pytest.ExitCode.OK
    collected.stdout.fnmatch_lines(["*4 tests collected*"])
    # Running only the writes tests on public: all skipped before any fixture (so no network call at all).
    result = run(pytester, "--env", "public", "-m", "writes", "-rs")
    result.assert_outcomes(skipped=3)
    result.stdout.fnmatch_lines(["*writes: environment 'public' is read_only (decision C8)*"])


def test_local_collection_does_not_skip_writes(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    wired(pytester, monkeypatch, test_suite=SUITE_FILE)
    result = run(pytester, "--env", "local", "-m", "writes", "--collect-only", "-q")
    assert result.ret == pytest.ExitCode.OK
    result.stdout.fnmatch_lines(["*3/4 tests collected (1 deselected)*"])


# local_only (M3.1b, Q-02)

LOCAL_ONLY_FILE = """
    import allure
    import pytest

    @allure.id("STO-02")
    @pytest.mark.regression
    @pytest.mark.local_only
    def test_exact_inventory_counts():
        pass

    @allure.id("STO-01")
    @pytest.mark.smoke
    def test_everywhere():
        pass
    """


def test_public_skips_local_only_items(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    wired(pytester, monkeypatch, test_suite=LOCAL_ONLY_FILE)
    result = run(pytester, "--env", "public", "-rs")
    result.assert_outcomes(passed=1, skipped=1)
    result.stdout.fnmatch_lines(
        ["*local_only: needs the local container (seed data or exact shared counts), env is 'public'*"]
    )


def test_local_runs_local_only_items(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    wired(pytester, monkeypatch, test_suite=LOCAL_ONLY_FILE)
    run(pytester, "--env", "local").assert_outcomes(passed=2)


def test_skip_local_only_counts_and_marks(pytester: pytest.Pytester) -> None:
    items = pytester.getitems(
        """
        import pytest

        @pytest.mark.local_only
        def test_a():
            pass

        def test_b():
            pass
        """
    )
    assert [item.name for item in items] == ["test_a", "test_b"]
    assert skip_local_only(items, "local") == 0
    assert all(item.get_closest_marker("skip") is None for item in items)
    assert skip_local_only(items, "public") == 1
    skipped = [item.name for item in items if item.get_closest_marker("skip") is not None]
    assert skipped == ["test_a"]


def test_local_only_is_not_a_suite_marker() -> None:
    assert LOCAL_ONLY_MARKER not in SUITE_MARKERS
    item = fake_item(allure.id("STO-02"), pytest.mark.local_only)
    assert rule_violations(item) == [
        "needs a suite marker: one of contract, e2e, known_issue, negative, regression, smoke"
    ]
