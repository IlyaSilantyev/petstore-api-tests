"""Contract-stage wiring (CON-01). Logic lives in :mod:`petstore.contract` (unit-tested there).

- Collection: every ``contract`` item is skipped unless ``allow_fuzzing`` (rule 2, G2 F18); the session
  refuses to start when the base URL is a public host, whatever the config says. In the fixed stage the
  operations of :data:`~petstore.contract.known.FIXED_KNOWN_ISSUES` get their ``known_issue(DEV)`` marks.
- ``fuzz_target``: the guarded settings every request goes to.
- Explore: an item whose findings are all classified DEVs is reported as xfailed (Allure "Known issue");
  a ``NEW`` finding or an error stays a failure.
- Report: each item's findings travel in ``report.user_properties``; at session end they are written to
  ``reports/contract/findings.md`` (explore) or ``findings-fixed.md`` (fixed). Run the stage on one process
  (``make contract`` uses ``-n 0``): under xdist the report covers the last worker only.
"""

import json
from collections.abc import Iterator

import pytest

from petstore.config import Settings, load_settings
from petstore.contract.findings import Finding, render_markdown
from petstore.contract.guard import CONTRACT_MARKER, FuzzingRefused, ensure_fuzzing_target, skip_contract
from petstore.contract.known import FIXED_KNOWN_ISSUES, operation_label
from petstore.contract.profile import REPORT_DIR
from petstore.contract.runner import PROFILE, explored_known_issue, findings_of
from petstore.utils.known_issues import known_issue

_FINDING = "contract_finding"
_findings: list[Finding] = []
_operations: set[str] = set()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    contract_items = [item for item in items if item.get_closest_marker(CONTRACT_MARKER) is not None]
    if not contract_items:
        return
    settings = load_settings(config.getoption("--env"))
    if skip_contract(contract_items, settings):
        return
    try:
        ensure_fuzzing_target(settings)
    except FuzzingRefused as refused:
        raise pytest.UsageError(str(refused)) from None
    if not PROFILE.gating:
        return
    for item in contract_items:
        dev_id = FIXED_KNOWN_ISSUES.get(operation_label(item.name) or "")
        if dev_id is not None:
            for mark in known_issue(dev_id).marks:
                item.add_marker(mark)


@pytest.fixture(scope="session")
def fuzz_target(settings: Settings) -> Settings:
    """``settings`` after the guard: never a public host (checked again before every request)."""
    ensure_fuzzing_target(settings)
    return settings


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    """Carry each item's findings to the report; in explore, report all-known findings as xfailed.

    ``trylast`` makes this the innermost wrapper, so allure-pytest's (outer) wrapper sees the xfail and files
    the result under "Known issue" with the DEV reason (``runner.explored_known_issue``).
    ``NEW`` findings and errors stay failures. The findings still go to ``findings.md`` either way.
    """
    report: pytest.TestReport = yield
    if call.when == "call" and item.get_closest_marker(CONTRACT_MARKER) is not None:
        label = operation_label(item.name)
        if label:
            report.user_properties.append(("contract_operation", label))
        if call.excinfo is not None:
            for finding in findings_of(call.excinfo.value):
                report.user_properties.append((_FINDING, json.dumps(finding.to_dict())))
            reason = None if PROFILE.gating or not report.failed else explored_known_issue(call.excinfo.value)
            if reason is not None:
                report.outcome = "skipped"
                report.wasxfail = reason  # pytest's own xfail attribute
    return report


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    for name, value in report.user_properties:
        if name == "contract_operation":
            _operations.add(str(value))
        elif name == _FINDING:
            _findings.append(Finding.from_dict(json.loads(str(value))))


def pytest_sessionfinish(session: pytest.Session) -> None:
    if not _operations:
        return
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    name = "findings-fixed.md" if PROFILE.gating else "findings.md"
    header = f"{PROFILE.describe()}\n\nTarget: `--env {session.config.getoption('--env')}`."
    (REPORT_DIR / name).write_text(
        render_markdown(_findings, header=header, operations_run=sorted(_operations)), encoding="utf-8"
    )


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if _operations:
        name = "findings-fixed.md" if PROFILE.gating else "findings.md"
        terminalreporter.write_line(
            f"{PROFILE.describe()}; {len(_operations)} operations fuzzed; findings: {REPORT_DIR / name}"
        )
