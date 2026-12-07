"""``docs/known-deviations.md`` scenario IDs against the collected marks (M6.2 MIN-2)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from petstore.config import REPO_ROOT
from petstore.utils.deviation_marks import (
    UNMARKED,
    Documented,
    MarkCollector,
    compare,
    documented,
    scenario_ids,
)

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]

SCRIPT = REPO_ROOT / "scripts" / "deviation_marks.py"


def test_the_document_matches_the_collected_marks() -> None:
    """The drift guard: every DEV's scenario IDs, in the summary table and in its entry, are exactly the
    scenarios whose tests carry its ``known_issue`` or ``deviation_link`` mark (plus :data:`UNMARKED`)."""
    env = {k: v for k, v in os.environ.items() if k not in ("PETSTORE_BASE_URL", "CONTRACT_MODE", "RUN_ID")}
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 difference(s)" in done.stdout


def test_scenario_ids_expand_ranges_and_ignore_other_tokens() -> None:
    text = "PET-01..03, E2E-01 (and every pet write); NEW-USR-1/3 dropped; CON-01, DEV-09, USR-02..04"
    assert scenario_ids(text) == {
        "PET-01",
        "PET-02",
        "PET-03",
        "E2E-01",
        "CON-01",
        "USR-02",
        "USR-03",
        "USR-04",
    }
    assert scenario_ids("none") == set()


DOC = """
| ID | Title | Class | Scenario IDs | Ticket |
| --- | --- | --- | --- | --- |
| DEV-01 | One | spec defect | PET-01..02 | [#4](https://example.com/4) |
| DEV-02 | Two | spec defect | none | [#5](https://example.com/5) |
| DEV-03 | Three | spec defect | USR-01, E2E-01 | [#6](https://example.com/6) |

### DEV-01: One
- Operation: POST /pet        - Scenario IDs: PET-01, PET-02
- Spec says: PET-09 is prose here, not a scenario list

### DEV-02: Two
- Operation: see elsewhere        - Scenario IDs: none

### DEV-03: Three
- Operation: GET /user/login (seen once on POST /user and a
  cleanup DELETE)        - Scenario IDs: USR-01 (cleanup), E2E-01 (and
  more notes)   - Spec says: STO-01 is another field
- Class: STO-02 is not in the scenario part
"""


def test_documented_reads_the_summary_and_each_entry(tmp_path: Path) -> None:
    path = tmp_path / "known-deviations.md"
    path.write_text(textwrap.dedent(DOC), encoding="utf-8")
    assert documented(path) == {
        "DEV-01": Documented(frozenset({"PET-01", "PET-02"}), frozenset({"PET-01", "PET-02"})),
        "DEV-02": Documented(frozenset(), frozenset()),
        "DEV-03": Documented(frozenset({"USR-01", "E2E-01"}), frozenset({"USR-01", "E2E-01"})),
    }


def test_compare_reports_missing_and_extra_ids_in_both_places() -> None:
    docs = {
        "DEV-01": Documented(frozenset({"PET-01", "PET-24"}), frozenset({"PET-01"})),
        "DEV-02": Documented(frozenset(), frozenset()),
    }
    marks = {"DEV-01": {"PET-01", "E2E-01"}, "DEV-05": {"STO-09"}}
    assert compare(docs, marks) == [
        "DEV-01 summary table: tests link ['E2E-01'], not listed",
        "DEV-01 summary table: lists ['PET-24'], no test links DEV-01",
        "DEV-01 entry: tests link ['E2E-01'], not listed",
        "DEV-05 summary table: tests link ['STO-09'], not listed",
        "DEV-05 entry: tests link ['STO-09'], not listed",
    ]


def test_compare_allows_the_unmarked_ids_and_flags_them_once_marked() -> None:
    listed = frozenset(UNMARKED["DEV-27"])
    docs = {"DEV-27": Documented(listed, listed)}
    assert compare(docs, {}) == []
    problems = compare(docs, {"DEV-27": {"PET-10"}})
    assert problems == ["DEV-27: ['PET-10'] carry a mark now; remove them from UNMARKED"]


MARKED_MODULE = """
import allure
import pytest

from petstore.utils.known_issues import deviation_link, known_issue


@allure.id("PET-11")
@known_issue("DEV-20")
def test_known():
    pass


@allure.id("STO-08")
@pytest.mark.parametrize(
    "row",
    [
        pytest.param(0, marks=known_issue("DEV-13").marks),
        pytest.param(11, marks=deviation_link("DEV-13")),
        12,
    ],
)
def test_rows(row):
    pass


@allure.id("E2E-01")
@deviation_link("DEV-04")
@deviation_link("DEV-05")
@allure.issue("https://example.com/other", name="#99 not a DEV")
def test_links():
    pass


@known_issue("DEV-15")
def test_without_id():
    pass
"""


def test_marks_by_deviation_reads_known_issue_and_links(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_marked=MARKED_MODULE)
    collector = MarkCollector()
    result = pytester.inline_run("--collect-only", "-p", "no:randomly", plugins=[collector])
    assert result.ret == 0
    assert collector.marks == {
        "DEV-20": {"PET-11"},
        "DEV-13": {"STO-08"},
        "DEV-04": {"E2E-01"},
        "DEV-05": {"E2E-01"},
    }
