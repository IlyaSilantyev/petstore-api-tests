"""The schema, the stage profile and the per-example step of the contract stage (CON-01).

:data:`SCHEMA` is the pinned ``openapi/swagger.json`` (never the server's copy), positive generation only.
:func:`call_and_check` sends one example to the guarded base URL, registers what it created, runs
:data:`petstore.contract.checks.CHECKS`, and turns failed checks into one of three exceptions that carry the
:class:`~petstore.contract.findings.Finding` list (read by ``tests/contract/conftest.py`` for the report):

- :class:`ContractViolation` (``AssertionError``): an operation with no expected deviation failed a check;
- :class:`KnownDeviationReproduced` (``AssertionError``): every failure is the operation's expected DEV,
  so the item's strict ``known_issue`` xfail counts it;
- :class:`UnexpectedFinding` (``ContractError``, not an assertion): an operation with an expected DEV
  failed in another way, so the strict xfail does **not** absorb it and the item fails.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Final

import schemathesis
from schemathesis import GenerationMode
from schemathesis.core.failures import Failure, FailureGroup

from petstore.contract.checks import CHECKS
from petstore.contract.created import Created, created_resources
from petstore.contract.findings import NEW, Finding
from petstore.contract.guard import ensure_fuzzing_target
from petstore.contract.known import FIXED_KNOWN_ISSUES
from petstore.contract.profile import load_profile
from petstore.errors import ContractError
from petstore.utils.attachments import mask_body
from petstore.utils.known_issues import load_deviations
from petstore.utils.spec import SPEC_PATH

if TYPE_CHECKING:
    from schemathesis import Case as AnyCase
    from schemathesis import Response
    from schemathesis.schemas import BaseSchema

    from petstore.config import Settings

    Case = AnyCase[Any]

Register = Callable[..., None]
"""``CleanupRegistry.register(kind, key)``."""

PROFILE: Final = load_profile()
_BODY_CHARS: Final = 300


def load_schema() -> BaseSchema:
    """The pinned spec as a Schemathesis schema, positive data only."""
    schema = schemathesis.openapi.from_path(SPEC_PATH)
    schema.config.generation.update(modes=[GenerationMode.POSITIVE])
    return schema


SCHEMA: Final = load_schema()


class _Findings:
    findings: tuple[Finding, ...]

    def _init_findings(self, findings: Sequence[Finding]) -> None:
        self.findings = tuple(findings)


class ContractViolation(_Findings, AssertionError):
    """Failed checks on an operation that has no expected deviation."""

    def __init__(self, message: str, findings: Sequence[Finding]) -> None:
        super().__init__(message)
        self._init_findings(findings)


class KnownDeviationReproduced(_Findings, AssertionError):
    """Every failed check is the operation's expected DEV (the strict xfail counts it)."""

    def __init__(self, message: str, findings: Sequence[Finding]) -> None:
        super().__init__(message)
        self._init_findings(findings)


class UnexpectedFinding(_Findings, ContractError):
    """An operation with an expected DEV failed in another way (not an assertion: no xfail applies)."""

    def __init__(self, message: str, findings: Sequence[Finding]) -> None:
        super().__init__(message)
        self._init_findings(findings)


def call_and_check(
    case: Case, target: Settings, *, register: Register, expected_dev: str | None = None
) -> Response:
    """Send ``case`` to ``target.base_url``, register what it created, then run the contract checks.

    The guard runs again here, so no request reaches a public host even if the fixture was bypassed.
    """
    ensure_fuzzing_target(target)
    response = case.call(base_url=target.base_url, timeout=target.timeout_s)
    for kind, key in created_by(case, response):
        register(kind, key)
    try:
        case.validate_response(response, checks=list(CHECKS))
    except FailureGroup as group:
        findings = [to_finding(case, response, failure, target.base_url) for failure in group.exceptions]
        raise_findings(str(group), findings, expected_dev)
    return response


def expected_deviation(case: Case) -> str | None:
    """The DEV-ID the fixed stage expects here (:data:`FIXED_KNOWN_ISSUES`); always ``None`` in explore."""
    return FIXED_KNOWN_ISSUES.get(case.operation.label) if PROFILE.gating else None


def raise_findings(message: str, findings: Sequence[Finding], expected_dev: str | None) -> None:
    """Raise the exception that matches ``findings`` and the operation's expected DEV (see the module doc)."""
    if expected_dev is None:
        raise ContractViolation(message, findings)
    unexpected = [finding for finding in findings if finding.classification != expected_dev]
    if not unexpected:
        raise KnownDeviationReproduced(f"{expected_dev} reproduced:\n{message}", findings)
    names = ", ".join(sorted({f"{f.check} -> {f.classification}" for f in unexpected}))
    raise UnexpectedFinding(f"expected only {expected_dev}, also found: {names}\n{message}", findings)


def findings_of(error: BaseException) -> list[Finding]:
    """Every :class:`Finding` in ``error``: one of this module's exceptions, or Hypothesis' group of them
    (``report_multiple_bugs``: one per distinct failure)."""
    if isinstance(error, _Findings):
        return list(error.findings)
    if isinstance(error, BaseExceptionGroup):
        return [finding for inner in error.exceptions for finding in findings_of(inner)]
    return []


def explored_known_issue(error: BaseException) -> str | None:
    """The xfail reason for an explore failure that only reproduces documented deviations, else ``None``.

    Explore never marks items ``known_issue`` (a random seed may or may not hit a deviation, so a strict xfail
    would flake); ``tests/contract/conftest.py`` instead reports such an item as xfailed **after** it ran, so
    Allure files it under "Known issue" rather than as a failure. It qualifies only when every exception in
    ``error`` (one, or Hypothesis' group) carries findings and every finding is classified as a DEV: a ``NEW``
    finding, or any other error, returns ``None`` and the item stays failed. The reason starts with
    ``DEV-nn: <title> (<ticket>)``, the form the "Known issue" category and ``known_issue()`` use.
    """
    leaves = _leaves(error)
    if not leaves or not all(isinstance(leaf, _Findings) and leaf.findings for leaf in leaves):
        return None
    dev_ids = sorted({finding.classification for finding in findings_of(error)})
    if NEW in dev_ids:
        return None
    deviations = load_deviations()
    if not all(dev_id in deviations for dev_id in dev_ids):
        return None
    return "; ".join(
        f"{dev_id}: {deviations[dev_id].title} ({deviations[dev_id].ticket_url})" for dev_id in dev_ids
    )


def _leaves(error: BaseException) -> list[BaseException]:
    if isinstance(error, BaseExceptionGroup):
        return [leaf for inner in error.exceptions for leaf in _leaves(inner)]
    return [error]


def to_finding(case: Case, response: Response, failure: Failure, base_url: str) -> Finding:
    """One failed check as a :class:`Finding` (curl and body masked as Schemathesis and the suites do)."""
    detail = (failure.message or failure.title).strip().splitlines()
    body = mask_body(response.content, _content_type(response)) if response.content else ""
    return Finding(
        operation=case.operation.label,
        operation_id=_operation_id(case),
        check=f"{failure.code} {failure.title}",
        status=response.status_code,
        detail=detail[0] if detail else "",
        curl=case.as_curl_command(base_url=base_url),
        body=" ".join(body.split())[:_BODY_CHARS],
    )


def created_by(case: Case, response: Response) -> list[Created]:
    """The resources ``case`` created (see :func:`petstore.contract.created.created_resources`)."""
    return created_resources(
        _operation_id(case),
        response.status_code,
        request_body=case.body,
        response_body=_json_or_none(response.content),
        path_parameters=case.path_parameters,
    )


def _operation_id(case: Case) -> str:
    return str(case.operation.definition.raw.get("operationId", ""))


def _content_type(response: Response) -> str | None:
    values = response.headers.get("content-type")
    return values[0] if values else None


def _json_or_none(content: bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError:
        return None
