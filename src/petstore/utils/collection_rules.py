"""Mechanical checks of CLAUDE.md rule 3 at collection time (G2 F6), plus the ``writes`` skip (decision C8)
and the ``local_only`` skip (M3.1b, Q-02).

``tests/conftest.py`` calls :func:`rule_violations` for every collected item outside ``tests/unit`` and fails
the collection when any item breaks a rule:

- exactly one ``@allure.id``, matching :data:`ALLURE_ID_PATTERN` (``PET-01``, ``STO-09``, ``E2E-01``, ...);
- at least one suite marker from :data:`SUITE_MARKERS`;
- an item that uses a factory or the ``cleanup`` fixture (:data:`WRITE_FIXTURES`) is marked ``writes``, so
  it is skipped on a ``read_only`` environment instead of failing there.

:func:`skip_writes` adds the skip mark to every ``writes`` item on a read-only environment.
:func:`skip_local_only` adds it to every ``local_only`` item on any environment other than ``local``.
``local_only`` is not a suite marker: an item still needs one of :data:`SUITE_MARKERS`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Final

import pytest

ALLURE_ID_PATTERN: Final = re.compile(r"^(PET|STO|USR|E2E|NFR|CON)-\d{2}$")
SUITE_MARKERS: Final = frozenset({"smoke", "regression", "negative", "contract", "e2e", "known_issue"})
WRITES_MARKER: Final = "writes"
LOCAL_ONLY_MARKER: Final = "local_only"
LOCAL_ENV: Final = "local"
"""The environment name (``config/local.yaml``) of the local container, where ``local_only`` items run."""
WRITE_FIXTURES: Final = frozenset({"pet_factory", "order_factory", "user_factory", "resources", "cleanup"})
"""Fixtures that create resources, or register what the test itself creates (``cleanup``)."""
_ALLURE_LABEL: Final = "allure_label"
_AS_ID: Final = "as_id"


def allure_ids(item: pytest.Item) -> list[str]:
    """Every ``@allure.id`` value on ``item`` (allure-pytest stores them as ``allure_label`` marks)."""
    return [
        str(mark.args[0])
        for mark in item.iter_markers(name=_ALLURE_LABEL)
        if mark.kwargs.get("label_type") == _AS_ID and mark.args
    ]


def rule_violations(item: pytest.Item) -> list[str]:
    """The rule-3 problems of one test item (empty when it is fine)."""
    problems: list[str] = []
    ids = allure_ids(item)
    if len(ids) != 1:
        problems.append(f"needs exactly one @allure.id, has {len(ids)}: {ids}")
    elif not ALLURE_ID_PATTERN.match(ids[0]):
        problems.append(f"@allure.id({ids[0]!r}) does not match {ALLURE_ID_PATTERN.pattern}")
    if not SUITE_MARKERS & {mark.name for mark in item.iter_markers()}:
        problems.append(f"needs a suite marker: one of {', '.join(sorted(SUITE_MARKERS))}")
    fixtures = set(getattr(item, "fixturenames", ()))
    if fixtures & WRITE_FIXTURES and item.get_closest_marker(WRITES_MARKER) is None:
        used = ", ".join(sorted(fixtures & WRITE_FIXTURES))
        problems.append(f"uses {used} but is not marked `writes` (decision C8)")
    return problems


def collection_report(items: Iterable[pytest.Item]) -> str:
    """One line per broken item, or ``""`` when every item follows the rules."""
    lines = [f"{item.nodeid}: {problem}" for item in items for problem in rule_violations(item)]
    return "\n".join(lines)


def skip_writes(items: Iterable[pytest.Item], env_name: str) -> int:
    """Skip every item marked ``writes`` (read-only environment); return how many were skipped."""
    skipped = 0
    marker = pytest.mark.skip(reason=f"writes: environment {env_name!r} is read_only (decision C8)")
    for item in items:
        if item.get_closest_marker(WRITES_MARKER) is not None:
            item.add_marker(marker)
            skipped += 1
    return skipped


def skip_local_only(items: Iterable[pytest.Item], env_name: str) -> int:
    """Skip every item marked ``local_only`` unless ``env_name`` is ``local``; return how many were skipped.

    The signal is the environment name (``Settings.name``, i.e. ``--env``), not the base URL's host: the
    compose ``tests`` runner reaches the same local container at ``http://petstore:8080/api`` through
    ``PETSTORE_BASE_URL``, and ``read_only`` means something else (no writes), so neither fits.
    """
    if env_name == LOCAL_ENV:
        return 0
    skipped = 0
    reason = f"local_only: needs the local container (seed data or exact shared counts), env is {env_name!r}"
    marker = pytest.mark.skip(reason=reason)
    for item in items:
        if item.get_closest_marker(LOCAL_ONLY_MARKER) is not None:
            item.add_marker(marker)
            skipped += 1
    return skipped
