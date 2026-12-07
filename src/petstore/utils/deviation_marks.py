"""The scenario IDs of each deviation, from the collected test marks and from ``docs/known-deviations.md``
(M6.2 MIN-2): the two must match, so the document cannot drift from the tests again.

**Collected:** every suite item with an ``@allure.id`` and a ``known_issue("DEV-xx")`` or
``deviation_link("DEV-xx")`` mark (both add an Allure ``issue`` link named ``"DEV-xx #n"``). The contract
items are collected in the fixed stage, where ``tests/contract/conftest.py`` adds the ``known_issue`` marks of
:data:`petstore.contract.known.FIXED_KNOWN_ISSUES`.

**Documented:** the "Scenario IDs" cell of the summary table, and the ``Scenario IDs:`` part of each entry
(up to the next ``   - `` field or ``- `` line). ``PET-01..06`` is a range. Text in parentheses counts too,
so a note must not name a scenario that has no mark, except those in :data:`UNMARKED`.

``scripts/deviation_marks.py`` prints the collected table or, with ``--check``, the differences (exit 1).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import pytest

from petstore.config import REPO_ROOT
from petstore.utils.coverage_recorder import allure_id_of
from petstore.utils.known_issues import ALLURE_LINK_MARK, DEVIATIONS_PATH

TESTS_DIR: Final = REPO_ROOT / "tests"

UNMARKED: Final[Mapping[str, frozenset[str]]] = {
    # uploadImage's 400 is accepted by an override row in the contract stage; no CON-01 item carries a mark.
    "DEV-09": frozenset({"CON-01"}),
    # Seen under parallel workers (WORKERS=1 since M2.5); no test asserts it, by design.
    "DEV-27": frozenset({"PET-10", "PET-13", "STO-01", "USR-01", "USR-10"}),
}
"""Scenario IDs the document names for a deviation although no test of theirs carries its mark, and why."""

_SCENARIO: Final = re.compile(r"\b(PET|STO|USR|E2E|CON|NFR)-(\d{2})(?:\.\.(\d{2}))?\b")
_SUMMARY_ROW: Final = re.compile(r"^\|\s*(DEV-\d+)\s*\|")
_ENTRY: Final = re.compile(r"^### (DEV-\d+):")
_FIELD_SEPARATOR: Final = re.compile(r"\s{3,}- ")


def scenario_ids(text: str) -> set[str]:
    """Every scenario ID in ``text``; ``PET-01..06`` expands to PET-01 to PET-06."""
    found: set[str] = set()
    for match in _SCENARIO.finditer(text):
        prefix, first, last = match.group(1), int(match.group(2)), match.group(3)
        for number in range(first, int(last) + 1 if last else first + 1):
            found.add(f"{prefix}-{number:02d}")
    return found


@dataclass(frozen=True, slots=True)
class Documented:
    """One deviation's scenario IDs as ``docs/known-deviations.md`` lists them."""

    summary: frozenset[str]
    entry: frozenset[str]


def documented(path: Path = DEVIATIONS_PATH) -> dict[str, Documented]:
    """DEV-ID -> its scenario IDs in the summary table and in its entry."""
    lines = path.read_text(encoding="utf-8").splitlines()
    summary: dict[str, set[str]] = {}
    entries: dict[str, set[str]] = {}
    current: str | None = None
    capturing = False
    for line in lines:
        row = _SUMMARY_ROW.match(line)
        if row:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            summary[row.group(1)] = scenario_ids(cells[3])
            continue
        entry = _ENTRY.match(line)
        if entry:
            current, capturing = entry.group(1), False
            entries[current] = set()
            continue
        if current is None:
            continue
        if capturing and line.startswith("  ") and not line.lstrip().startswith("- "):
            entries[current] |= scenario_ids(_FIELD_SEPARATOR.split(line)[0])
            continue
        capturing = False
        if "Scenario IDs:" in line:
            rest = line.split("Scenario IDs:", 1)[1]
            entries[current] |= scenario_ids(_FIELD_SEPARATOR.split(rest)[0])
            capturing = _FIELD_SEPARATOR.search(rest) is None
    return {
        dev: Documented(frozenset(summary.get(dev, set())), frozenset(entries.get(dev, set())))
        for dev in sorted(set(summary) | set(entries))
    }


def deviations_of(item: pytest.Item) -> set[str]:
    """The DEV-IDs an item links: its ``known_issue`` markers and its Allure ``issue`` links to a DEV."""
    devs = {str(mark.args[0]) for mark in item.iter_markers(name="known_issue") if mark.args}
    for mark in item.iter_markers(name=ALLURE_LINK_MARK):
        name = str(mark.kwargs.get("name", ""))
        if mark.kwargs.get("link_type") == "issue" and name.startswith("DEV-"):
            devs.add(name.split()[0])
    return devs


def marks_by_deviation(items: Iterable[pytest.Item]) -> dict[str, set[str]]:
    """DEV-ID -> the scenario IDs (``@allure.id``) of the items that link it."""
    found: dict[str, set[str]] = {}
    for item in items:
        scenario = allure_id_of(item)
        if scenario is None:
            continue
        for dev in deviations_of(item):
            found.setdefault(dev, set()).add(scenario)
    return found


@dataclass
class MarkCollector:
    """A pytest plugin: after collection, :attr:`marks` holds :func:`marks_by_deviation` of every item."""

    marks: dict[str, set[str]] = field(default_factory=dict)

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.marks = marks_by_deviation(session.items)


def collect_marks(tests_dir: Path = TESTS_DIR) -> dict[str, set[str]]:
    """Collect the suites (``--collect-only``, no SUT needed) in the fixed contract stage and return
    :func:`marks_by_deviation`. Raises ``RuntimeError`` when the collection fails."""
    os.environ["CONTRACT_MODE"] = "fixed"
    os.environ["PETSTORE_COVERAGE"] = "0"
    os.environ.pop("PETSTORE_BASE_URL", None)
    collector = MarkCollector()
    code = pytest.main(
        [
            str(tests_dir),
            "--env",
            "local",
            "--collect-only",
            "-q",
            "-m",
            "not unit",
            "-p",
            "no:randomly",
            "-p",
            "no:cacheprovider",
        ],
        plugins=[collector],
    )
    if code not in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        raise RuntimeError(f"collection failed: pytest exit code {code}")
    return collector.marks


def compare(docs: Mapping[str, Documented], marks: Mapping[str, set[str]]) -> list[str]:
    """Every difference between the document and the marks, one line each (empty when they match)."""
    problems: list[str] = []
    for dev in sorted(set(docs) | set(marks)):
        doc = docs.get(dev, Documented(frozenset(), frozenset()))
        marked = marks.get(dev, set())
        unmarked = UNMARKED.get(dev, frozenset())
        if marked & unmarked:
            problems.append(f"{dev}: {sorted(marked & unmarked)} carry a mark now; remove them from UNMARKED")
        expected = marked | unmarked
        for where, listed in (("summary table", doc.summary), ("entry", doc.entry)):
            if missing := expected - listed:
                problems.append(f"{dev} {where}: tests link {sorted(missing)}, not listed")
            if extra := listed - expected:
                problems.append(f"{dev} {where}: lists {sorted(extra)}, no test links {dev}")
    return problems


def render(marks: Mapping[str, set[str]]) -> str:
    """The collected table as Markdown: DEV-ID and its scenario IDs."""
    rows = [f"| {dev} | {', '.join(sorted(ids))} |" for dev, ids in sorted(marks.items())]
    return "\n".join(["| DEV | Scenario IDs (collected marks) |", "| --- | --- |", *rows])
