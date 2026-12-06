"""Allure labels added at collection time (brief M4.3 item 2); test modules are not edited.

- ``severity`` from the scenario's catalogue priority: P1 → ``critical``, P2 → ``normal``, P3 → ``minor``.
  Priorities are read once from the scenario catalogue in ``docs/test-plan-catalogue.md`` (rows
  ``| <ID> | ... | P<n> |``). An ``@allure.id`` that is not in the catalogue is an error
  (:class:`UnknownScenarioError`), raised at collection.
- ``tag`` for every suite marker. allure-pytest already turns a marker *without* arguments into a tag
  (``smoke``, ``regression``, ...); ``known_issue("DEV-15")`` has an argument, so its tag is added here
  (plus a ``DEV-15`` tag), and nothing is added twice.

The catalogue severity is placed first, so it wins over an ``@allure.severity`` written on a test (there is
none today).
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Final

import pytest

from petstore.config import REPO_ROOT
from petstore.utils.collection_rules import SUITE_MARKERS, allure_ids

CATALOGUE_PATH: Final = REPO_ROOT / "docs" / "test-plan-catalogue.md"
SEVERITY_BY_PRIORITY: Final[Mapping[str, str]] = {"P1": "critical", "P2": "normal", "P3": "minor"}
ALLURE_LABEL_MARK: Final = "allure_label"
_ROW: Final = re.compile(r"^\|\s*(?P<id>[A-Z0-9]+-\d{2})\s*\|.*\|\s*(?P<priority>P\d)\s*\|\s*$")


class UnknownScenarioError(LookupError):
    """An ``@allure.id`` is not in the scenario catalogue, or the catalogue is inconsistent."""


@functools.cache
def load_priorities(path: Path = CATALOGUE_PATH) -> dict[str, str]:
    """Scenario ID → priority (``P1``..``P3``) from the catalogue tables. Raises
    :class:`UnknownScenarioError` when an ID has two different priorities or an unknown priority."""
    priorities: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if not match:
            continue
        scenario, priority = match["id"], match["priority"]
        if priority not in SEVERITY_BY_PRIORITY:
            raise UnknownScenarioError(f"{path.name}: {scenario} has unknown priority {priority!r}")
        if priorities.setdefault(scenario, priority) != priority:
            raise UnknownScenarioError(
                f"{path.name}: {scenario} has two priorities ({priorities[scenario]}, {priority})"
            )
    return priorities


def severity_of(scenario: str, priorities: Mapping[str, str] | None = None) -> str:
    """The Allure severity of ``scenario``; :class:`UnknownScenarioError` if it is not in the catalogue."""
    table = load_priorities() if priorities is None else priorities
    priority = table.get(scenario)
    if priority is None:
        raise UnknownScenarioError(
            f"@allure.id({scenario!r}) is not in the scenario catalogue (docs/test-plan-catalogue.md)"
        )
    return SEVERITY_BY_PRIORITY[priority]


def _label(value: str, label_type: str) -> pytest.MarkDecorator:
    mark: pytest.MarkDecorator = getattr(pytest.mark, ALLURE_LABEL_MARK)(value, label_type=label_type)
    return mark


def extra_tags(item: pytest.Item) -> list[str]:
    """Suite markers allure-pytest does not turn into tags (every use carries arguments), plus the DEV-ID of
    ``known_issue``; sorted, no duplicates."""
    tags: set[str] = set()
    for name in SUITE_MARKERS:
        marks = list(item.iter_markers(name=name))
        if marks and all(mark.args or mark.kwargs for mark in marks):
            tags.add(name)
    known = item.get_closest_marker("known_issue")
    if known is not None and known.args:
        tags.add(str(known.args[0]))
    return sorted(tags)


def apply_labels(items: Iterable[pytest.Item], priorities: Mapping[str, str] | None = None) -> int:
    """Add the severity and tag labels to every item with an ``@allure.id``; return how many were labelled.

    Raises :class:`UnknownScenarioError` listing every item whose ID is not in the catalogue (nothing is
    labelled then)."""
    table = load_priorities() if priorities is None else priorities
    plan: list[tuple[pytest.Item, str]] = []
    unknown: list[str] = []
    for item in items:
        ids = allure_ids(item)
        if not ids:
            continue
        try:
            plan.append((item, severity_of(ids[0], table)))
        except UnknownScenarioError:
            unknown.append(f"{item.nodeid}: @allure.id({ids[0]!r})")
    if unknown:
        raise UnknownScenarioError(
            "not in the scenario catalogue (docs/test-plan-catalogue.md):\n" + "\n".join(unknown)
        )
    for item, severity in plan:
        item.add_marker(_label(severity, "severity"), append=False)
        for tag in extra_tags(item):
            item.add_marker(_label(tag, "tag"))
    return len(plan)
