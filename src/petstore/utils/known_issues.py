r"""``known_issue("DEV-15")``: the marks for a test that hits a documented spec deviation (CLAUDE.md rule 7).

Usage::

    @known_issue("DEV-15")
    def test_put_unknown_pet_returns_404(...): ...

    pytest.param(0, marks=known_issue("DEV-13").marks)  # one parametrised case

It applies three marks:

- ``pytest.mark.known_issue`` (the suite marker, with the DEV-ID as its argument);
- a **strict** ``xfail`` (``raises=AssertionError``) whose reason holds the DEV title and ticket link. When
  the deviation is fixed the test passes and the strict xfail fails the run (the Test Plan's quarantine
  policy); an infrastructure error (e.g. ``httpx.ConnectError``), a factory's ``PreconditionFailed`` and an
  ``UndocumentedResponse`` from ``validate()`` (a ``petstore.errors.ContractError``, M3.1b) are not
  assertion errors, so they fail the test instead of being counted as the known issue. A
  ``SchemaViolation`` is an ``AssertionError`` and does count. So a known-issue test asserts the status first,
  then calls ``validate()``; a precondition before the deviation step uses
  :func:`petstore.utils.preconditions.expect_status`, never a plain ``assert`` (M6.2 MAJ-2);
- an Allure ``issue`` link to the ticket.

``deviation_link("DEV-01")`` is the link-only variant: just the Allure ``issue`` link, with no marker and
no xfail. Use it where a DEV "Test impact" line says to assert the real behaviour and link the ticket (for
example the undocumented 200 of POST /pet, DEV-01)::

    @deviation_link("DEV-01")
    def test_create_pet_with_required_fields(...): ...

DEV-ID → title and ticket come from the summary table in ``docs/known-deviations.md``. An unknown DEV-ID
raises :class:`UnknownDeviationError` when the decorator is evaluated, i.e. at collection time.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

from petstore.config import REPO_ROOT

DEVIATIONS_PATH: Final = REPO_ROOT / "docs" / "known-deviations.md"
ALLURE_LINK_MARK: Final = "allure_link"
"""The mark ``allure.issue(...)`` produces under allure-pytest (``allure_pytest.utils.ALLURE_LINK_MARK``)."""

_ROW: Final = re.compile(
    r"^\|\s*(?P<id>DEV-\d+)\s*\|\s*(?P<title>.+?)\s*\|.*\|\s*\[(?P<name>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)\s*\|\s*$"
)


class UnknownDeviationError(LookupError):
    """The DEV-ID is not in the summary table of ``docs/known-deviations.md``."""


@dataclass(frozen=True, slots=True)
class Deviation:
    """One row of the known-deviations summary table."""

    dev_id: str
    title: str
    ticket_name: str
    """The link text, e.g. ``#18``."""
    ticket_url: str


@dataclass(frozen=True, slots=True)
class KnownIssue:
    """The marks for one deviation; call it to decorate a test, or use :attr:`marks` in ``pytest.param``."""

    deviation: Deviation
    marks: tuple[pytest.MarkDecorator, ...]

    def __call__[F: Callable[..., object]](self, test: F) -> F:
        for mark in self.marks:
            test = mark(test)
        return test


def known_issue(dev_id: str, *, path: Path = DEVIATIONS_PATH) -> KnownIssue:
    """The marks for ``dev_id`` (e.g. ``"DEV-15"``).

    Raises :class:`UnknownDeviationError` if the DEV-ID is not in the summary table.
    """
    deviation = _lookup(dev_id, path)
    reason = f"{deviation.dev_id}: {deviation.title} ({deviation.ticket_url})"
    return KnownIssue(
        deviation,
        (
            pytest.mark.known_issue(deviation.dev_id),
            pytest.mark.xfail(reason=reason, strict=True, raises=AssertionError),
            _issue_link(deviation),
        ),
    )


def deviation_link(dev_id: str, *, path: Path = DEVIATIONS_PATH) -> pytest.MarkDecorator:
    """Only an Allure ``issue`` link to ``dev_id``'s ticket: no ``known_issue`` marker and no xfail.

    For a passing test that touches a deviation whose "Test impact" line says "link, not known_issue".
    Works as a test decorator and in ``pytest.param(..., marks=...)``.
    Raises :class:`UnknownDeviationError` if the DEV-ID is not in the summary table.
    """
    return _issue_link(_lookup(dev_id, path))


def _lookup(dev_id: str, path: Path) -> Deviation:
    deviation = load_deviations(path).get(dev_id)
    if deviation is None:
        raise UnknownDeviationError(
            f"{dev_id!r} is not in the summary table of {path.name}; add the deviation there first (rule 7)"
        )
    return deviation


def _issue_link(deviation: Deviation) -> pytest.MarkDecorator:
    mark: pytest.MarkDecorator = getattr(pytest.mark, ALLURE_LINK_MARK)(
        deviation.ticket_url, link_type="issue", name=f"{deviation.dev_id} {deviation.ticket_name}"
    )
    return mark


@functools.cache
def load_deviations(path: Path = DEVIATIONS_PATH) -> dict[str, Deviation]:
    """Parse the summary table: DEV-ID → :class:`Deviation`. Rows without a ticket link are skipped."""
    deviations: dict[str, Deviation] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if match:
            deviations[match["id"]] = Deviation(match["id"], match["title"], match["name"], match["url"])
    return deviations
