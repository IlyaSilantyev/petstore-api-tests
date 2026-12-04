"""Allure links to deviations that a passing test touches but does not mark ``known_issue``.

The DEV "Test impact" lines for DEV-01, DEV-04, DEV-05, DEV-07 and DEV-08 say: assert the real 200 and link
the ticket so the missing documented response stays visible. ``known_issue`` would also add a strict xfail,
which is wrong here; this adds only the link. Title and ticket come from ``docs/known-deviations.md``.
"""

import allure
import pytest

from petstore.utils.known_issues import UnknownDeviationError, load_deviations


def deviation_link(dev_id: str) -> pytest.MarkDecorator:
    """An Allure ``issue`` link to ``dev_id``'s ticket (no xfail, no ``known_issue`` marker)."""
    deviation = load_deviations().get(dev_id)
    if deviation is None:
        raise UnknownDeviationError(f"{dev_id!r} is not in the summary table of known-deviations.md")
    link: pytest.MarkDecorator = allure.issue(
        deviation.ticket_url, name=f"{deviation.dev_id} {deviation.ticket_name}"
    )
    return link
