"""Known deviations the fixed-seed stage reproduces deterministically, per operation (rule 7).

``tests/contract/conftest.py`` marks these items ``known_issue(DEV)`` (a strict xfail) in the fixed stage
only; the explore stage never marks anything (a random seed may or may not hit a deviation, so a strict xfail
would flake). Instead, an explore item whose findings are all classified DEVs is reported as xfailed after it
ran (:func:`petstore.contract.runner.explored_known_issue`).

An operation is listed only when the fixed seed fails on it in every run, with that DEV and nothing else:
:func:`petstore.contract.runner.call_and_check` turns any other failure on a listed operation into a
non-assertion error, so the strict xfail cannot absorb something new.
"""

from __future__ import annotations

from typing import Final

FIXED_KNOWN_ISSUES: Final[dict[str, str]] = {
    "GET /user/login": "DEV-23",
}
"""Schemathesis operation label -> the DEV-ID it reproduces under the fixed seed."""


def operation_label(item_name: str) -> str | None:
    """The operation label in a parametrised item name: ``test_x[GET /user/login]`` -> ``GET /user/login``."""
    start, end = item_name.find("["), item_name.rfind("]")
    if start == -1 or end <= start:
        return None
    return item_name[start + 1 : end]
