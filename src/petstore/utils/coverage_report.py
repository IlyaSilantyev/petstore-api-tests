"""Coverage report: turn ``reports/coverage/raw-*.jsonl`` into HTML, JSON and a markdown summary (brief M2.4).

Run it with ``make coverage`` (``scripts/coverage_report.py``). Metrics, against the pinned
``openapi/swagger.json``:

Calls tagged ``cleanup`` (teardown deletes of ``CleanupRegistry``) or ``setup`` (factory calls, decision C6)
are left out of every metric; the report only shows how many there were.

- **Operations:** x/20; an operation counts once any call reaches it, whatever the status.
- **Documented responses:** (operation, status) pairs of all 36, two numbers (G4, M4.5):

  - *observed* x/36: a call got that status. ``default`` is observed when the operation answered any status
    it does not list explicitly;
  - *covered* y/36: observed, **or targeted by a known issue**: a ``known_issue`` test whose ``allure.id``
    section 1 of ``docs/traceability-matrix.md`` maps to the pair (:func:`load_response_targets`) called that
    operation in the run (the server answers something else because of the deviation; the report shows the
    DEV-ID). ``GAP`` rows are never targeted.

  The Test Plan target (:data:`RESPONSE_GATE_PERCENT` of all 36, 33/36), ``--fail-under-responses`` and the
  ``*_meets_target`` fields use **covered**. The reachable denominator (34, without the :data:`UNREACHABLE`
  DEV-26 pairs) is shown as information only and never gated.
- **Undocumented responses:** observed (operation, status) pairs that the operation does not document, neither
  explicitly nor through ``default`` (a status on an operation with ``default`` covers ``default`` and is not
  listed here): "accepted (DEV-xx)" when a row in :mod:`petstore.utils.schema_overrides` covers it;
  otherwise "known issue (DEV-xx)" when every call that got it was made by a ``known_issue`` test (the
  recorder stores the test's DEV-ID, M4.3; e.g. the DEV-16 500s, which by design have no override row);
  "unexpected" otherwise.
- **Parameters:** per operation, the spec's parameters (by location and name) against the names sent. A
  header of an ``apiKey`` security scheme the operation uses (``api_key`` on ``getPetById`` /
  ``getInventory``) is security, not a parameter: it neither covers a parameter nor shows as "not in spec".
  Where the spec lists it as a header parameter (``deletePet``) it counts like any parameter.

The Test Plan targets are always shown as information ("meets target" / "below target"). Only the
``--fail-under-*`` thresholds are enforced (default 0 = not enforced). Exit codes: 0 = written and enforced
thresholds met; 1 = an enforced threshold was missed (report still written); 2 = no raw records at all.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any, Final

from petstore.config import REPO_ROOT
from petstore.utils.coverage_recorder import LOCATIONS, RecordedCall, output_dir, read_raw_files
from petstore.utils.schema_overrides import find_override
from petstore.utils.spec import SPEC_PATH as SPEC_PATH

HTTP_METHODS: Final = ("get", "put", "post", "delete", "options", "head", "patch")
DEFAULT: Final = "default"
RESPONSE_GATE_PERCENT: Final = 90.0
"""Test Plan section 10 target: documented status codes covered >= 90% of all 36 (33/36). CI gates on it with
``--fail-under-responses 90``."""
OPERATION_GATE_PERCENT: Final = 100.0
"""Test Plan section 10 target: operations covered 20/20."""
UNREACHABLE: Final[Mapping[tuple[str, str, str], str]] = {
    ("GET", "/user/{username}", "400"): "DEV-26",
    ("DELETE", "/user/{username}", "400"): "DEV-26",
}
"""Documented pairs the server cannot produce (``docs/known-deviations.md``); left out of the reachable
denominator."""
TRACEABILITY_PATH: Final = REPO_ROOT / "docs" / "traceability-matrix.md"
"""Section 1 (the response matrix) maps each documented pair to the scenario IDs that target it."""
TARGETS_SECTION: Final = "## 1."
_SCENARIO_ID: Final = re.compile(r"^[A-Z0-9]{3}-\d{2}$")
MAX_HITS_SHOWN: Final = 25
"""HTML cells list at most this many scenarios; ``coverage.json`` keeps all of them."""

EXIT_OK: Final = 0
EXIT_THRESHOLD: Final = 1
EXIT_NO_RECORDS: Final = 2


@dataclass(frozen=True, slots=True)
class SpecOperation:
    """One spec operation: its documented statuses (``"200"``, ``"default"``, ...) and parameters."""

    method: str
    path: str
    operation_id: str
    statuses: tuple[str, ...]
    params: tuple[tuple[str, str], ...]
    """``(location, name)`` pairs, in spec order."""
    security_headers: frozenset[str] = frozenset()
    """Lower-case header names of the ``apiKey`` security schemes this operation uses."""

    @property
    def key(self) -> tuple[str, str]:
        return self.method, self.path

    @property
    def explicit_statuses(self) -> frozenset[int]:
        return frozenset(int(status) for status in self.statuses if status != DEFAULT)


def load_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    """The pinned spec as a dict."""
    spec: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return spec


ResponseTargets = Mapping[tuple[str, str, str], frozenset[str]]
"""(method, path template, status) -> the scenario IDs section 1 of the matrix lists for it."""


def parse_response_targets(markdown: str) -> dict[tuple[str, str, str], frozenset[str]]:
    """Section 1 of the traceability matrix as :data:`ResponseTargets` (``GAP`` rows map to no ID).

    Raises:
        ValueError: the section or its rows are missing, or a scenario cell holds something that is not an ID.
    """
    start = markdown.find(TARGETS_SECTION)
    if start == -1:
        raise ValueError(f"traceability matrix: no section starting with {TARGETS_SECTION!r}")
    end = markdown.find("\n## ", start + 1)
    section = markdown[start : end if end != -1 else len(markdown)]
    targets: dict[tuple[str, str, str], frozenset[str]] = {}
    for line in section.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("Method", "---"):
            continue
        method, path, status, scenarios = cells[:4]
        ids: frozenset[str] = (
            frozenset() if scenarios == "GAP" else frozenset(i.strip() for i in scenarios.split(","))
        )
        bad = sorted(i for i in ids if not _SCENARIO_ID.match(i))
        if bad:
            raise ValueError(f"traceability matrix: {method} {path} {status}: not scenario IDs: {bad}")
        targets[(method.upper(), path, status)] = ids
    if not targets:
        raise ValueError("traceability matrix: section 1 has no response rows")
    return targets


def load_response_targets(path: Path = TRACEABILITY_PATH) -> dict[tuple[str, str, str], frozenset[str]]:
    """:func:`parse_response_targets` of ``docs/traceability-matrix.md``."""
    return parse_response_targets(path.read_text(encoding="utf-8"))


def _security_headers(
    requirements: Iterable[Mapping[str, Any]], definitions: Mapping[str, Mapping[str, Any]]
) -> frozenset[str]:
    """Lower-case header names of the ``apiKey``/``in: header`` schemes named in ``requirements``."""
    names: set[str] = set()
    for requirement in requirements:
        for scheme in requirement:
            definition = definitions.get(scheme, {})
            if definition.get("type") == "apiKey" and definition.get("in") == "header":
                names.add(str(definition["name"]).lower())
    return frozenset(names)


def spec_operations(spec: Mapping[str, Any]) -> list[SpecOperation]:
    """Every operation of a Swagger 2.0 spec, in spec order (path-level parameters included)."""
    definitions: Mapping[str, Mapping[str, Any]] = spec.get("securityDefinitions", {})
    global_security: list[Mapping[str, Any]] = spec.get("security", [])
    operations: list[SpecOperation] = []
    for path, item in spec["paths"].items():
        shared = item.get("parameters", [])
        for method in HTTP_METHODS:
            if method not in item:
                continue
            operation = item[method]
            params = tuple((p["in"], p["name"]) for p in [*shared, *operation.get("parameters", [])])
            operations.append(
                SpecOperation(
                    method=method.upper(),
                    path=path,
                    operation_id=str(operation.get("operationId", "")),
                    statuses=tuple(str(status) for status in operation["responses"]),
                    params=params,
                    security_headers=_security_headers(
                        operation.get("security", global_security), definitions
                    ),
                )
            )
    return operations


_LOCATION_RANK: Final[dict[str, int]] = {location: rank for rank, location in enumerate(LOCATIONS)}


def _location_order(pair: tuple[str, str]) -> tuple[int, str]:
    return _LOCATION_RANK.get(pair[0], len(_LOCATION_RANK)), pair[1]


def _hit_label(record: RecordedCall) -> str:
    """The scenario ID when the test has one, else its node ID."""
    return record.allure_id or record.node_id or "(outside a test)"


def _hits(records: Iterable[RecordedCall]) -> tuple[str, ...]:
    return tuple(sorted({_hit_label(record) for record in records}))


@dataclass(frozen=True, slots=True)
class ResponseRow:
    """One documented (operation, status) pair."""

    method: str
    path: str
    operation_id: str
    status: str
    calls: int
    hits: tuple[str, ...]
    unreachable: str | None = None
    """The DEV-ID when the pair cannot be produced (left out of the reachable denominator)."""
    targeted: tuple[str, ...] = ()
    """The DEV-IDs of the ``known_issue`` tests that target this pair (section 1 of the matrix) and called the
    operation in the run; empty when none did."""
    targeted_by: tuple[str, ...] = ()
    """The scenario IDs of those tests."""

    @property
    def observed(self) -> bool:
        """A call got this status."""
        return self.calls > 0

    @property
    def covered(self) -> bool:
        """Observed, or targeted by a known issue (G4): what the gate counts."""
        return self.observed or bool(self.targeted)

    @property
    def state(self) -> str:
        """``observed``, ``targeted`` or ``uncovered``."""
        if self.observed:
            return "observed"
        return "targeted" if self.targeted else "uncovered"


@dataclass(frozen=True, slots=True)
class UndocumentedRow:
    """An observed (operation, status) pair the operation does not document (no explicit status, no
    ``default``), or any call to a path that is not in the spec."""

    method: str
    path: str
    operation_id: str
    status: int
    calls: int
    hits: tuple[str, ...]
    dev_id: str | None
    """The override row's DEV-ID (accepted), or ``None``."""
    known_issues: tuple[str, ...] = ()
    """Without an override: the DEV-IDs of the ``known_issue`` tests that got it, when **every** call did
    (known issue); empty otherwise."""

    @property
    def category(self) -> str:
        """``accepted``, ``known_issue`` or ``unexpected``."""
        if self.dev_id:
            return "accepted"
        return "known_issue" if self.known_issues else "unexpected"

    @property
    def verdict(self) -> str:
        if self.dev_id:
            return f"accepted ({self.dev_id})"
        if self.known_issues:
            return f"known issue ({', '.join(self.known_issues)})"
        return "unexpected"


@dataclass(frozen=True, slots=True)
class ParameterRow:
    """The spec's parameters of one operation against the names the tests sent."""

    method: str
    path: str
    operation_id: str
    calls: int
    params: tuple[tuple[str, str, bool], ...]
    """``(location, name, seen)`` per spec parameter."""
    extra: tuple[tuple[str, str], ...]
    """``(location, name)`` sent but neither a spec parameter nor a security header of the operation."""

    @property
    def covered(self) -> int:
        return sum(seen for _, _, seen in self.params)


def _percent(covered: int, total: int) -> float:
    return 100.0 * covered / total if total else 100.0


def target_count(percent: float, total: int) -> int:
    """The smallest count that reaches ``percent`` of ``total`` (90% of 36 is 33)."""
    return min(total, math.ceil(percent * total / 100 - 1e-9))


@dataclass(frozen=True, slots=True)
class Thresholds:
    """The ``--fail-under-*`` values; ``0`` means not enforced."""

    operations: float = 0.0
    responses: float = 0.0
    """Against all 36 documented responses (the Test Plan denominator), never the reachable 34."""

    @property
    def any_enforced(self) -> bool:
        return self.operations > 0 or self.responses > 0


@dataclass(frozen=True, slots=True)
class GateLine:
    """One gated metric: the Test Plan target (information) and the enforced CLI threshold."""

    name: str
    covered: int
    total: int
    target_percent: float
    threshold: float

    @property
    def percent(self) -> float:
        return _percent(self.covered, self.total)

    @property
    def target_covered(self) -> int:
        return target_count(self.target_percent, self.total)

    @property
    def meets_target(self) -> bool:
        return self.percent >= self.target_percent

    @property
    def enforced(self) -> bool:
        return self.threshold > 0

    @property
    def passed(self) -> bool:
        """Whether the enforced threshold is met (always ``True`` when not enforced)."""
        return self.percent >= self.threshold

    @property
    def target_text(self) -> str:
        return f"{self.target_percent:g}% ({self.target_covered}/{self.total})"

    @property
    def versus_target(self) -> str:
        return "meets target" if self.meets_target else "below target"

    @property
    def enforced_text(self) -> str:
        if not self.enforced:
            return "no (threshold 0)"
        verdict = "pass" if self.passed else "FAIL (exit 1)"
        return f"yes (threshold {self.threshold:g}%): {verdict}"

    def to_json(self) -> dict[str, Any]:
        return {
            "target_percent": self.target_percent,
            "target_covered": self.target_covered,
            "total": self.total,
            "meets_target": self.meets_target,
            "enforced": self.enforced,
            "threshold": self.threshold,
            "passed": self.passed,
        }


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Every metric of the report; built by :func:`build_report`."""

    operations: tuple[tuple[SpecOperation, int], ...]
    """Each spec operation with its call count."""
    responses: tuple[ResponseRow, ...]
    undocumented: tuple[UndocumentedRow, ...]
    parameters: tuple[ParameterRow, ...]
    record_count: int
    """Calls counted (cleanup and setup calls excluded)."""
    raw_files: tuple[str, ...] = ()
    cleanup_count: int = 0
    """Calls tagged ``cleanup`` (teardown deletes), excluded from every metric."""
    setup_count: int = 0
    """Calls tagged ``setup`` (factory calls), excluded from every metric."""
    thresholds: Thresholds = Thresholds()
    generated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    @property
    def operations_total(self) -> int:
        return len(self.operations)

    @property
    def operations_covered(self) -> int:
        return sum(calls > 0 for _, calls in self.operations)

    @property
    def operations_percent(self) -> float:
        return _percent(self.operations_covered, self.operations_total)

    @property
    def responses_total(self) -> int:
        return len(self.responses)

    @property
    def responses_observed(self) -> int:
        """Pairs a call got (information)."""
        return sum(row.observed for row in self.responses)

    @property
    def responses_targeted(self) -> int:
        """Pairs not observed but targeted by a known issue."""
        return sum(row.state == "targeted" for row in self.responses)

    @property
    def responses_covered(self) -> int:
        """Observed or targeted by a known issue: the gated number (G4)."""
        return sum(row.covered for row in self.responses)

    @property
    def responses_percent(self) -> float:
        return _percent(self.responses_covered, self.responses_total)

    @property
    def reachable_total(self) -> int:
        return sum(row.unreachable is None for row in self.responses)

    @property
    def reachable_covered(self) -> int:
        return sum(row.covered and row.unreachable is None for row in self.responses)

    @property
    def reachable_percent(self) -> float:
        return _percent(self.reachable_covered, self.reachable_total)

    @property
    def parameters_total(self) -> int:
        return sum(len(row.params) for row in self.parameters)

    @property
    def parameters_covered(self) -> int:
        return sum(row.covered for row in self.parameters)

    @property
    def parameters_percent(self) -> float:
        return _percent(self.parameters_covered, self.parameters_total)

    @property
    def accepted_count(self) -> int:
        return sum(row.dev_id is not None for row in self.undocumented)

    @property
    def known_issue_count(self) -> int:
        return sum(row.category == "known_issue" for row in self.undocumented)

    @property
    def unexpected_count(self) -> int:
        return sum(row.category == "unexpected" for row in self.undocumented)

    @property
    def undocumented_text(self) -> str:
        return (
            f"{self.accepted_count} accepted, {self.known_issue_count} known issue, "
            f"{self.unexpected_count} unexpected"
        )

    @property
    def operations_gate(self) -> GateLine:
        return GateLine(
            "Operations",
            self.operations_covered,
            self.operations_total,
            OPERATION_GATE_PERCENT,
            self.thresholds.operations,
        )

    @property
    def responses_gate(self) -> GateLine:
        """Gated on all 36 documented responses, counted as covered (observed or targeted by a known issue;
        Test Plan: 33/36 = 90%)."""
        return GateLine(
            "Documented responses",
            self.responses_covered,
            self.responses_total,
            RESPONSE_GATE_PERCENT,
            self.thresholds.responses,
        )

    @property
    def operations_meets_target(self) -> bool:
        """Whether the Test Plan target is met (information; see :attr:`GateLine.passed` for enforcement)."""
        return self.operations_gate.meets_target

    @property
    def responses_meets_target(self) -> bool:
        """Whether the Test Plan target (33/36) is met (information)."""
        return self.responses_gate.meets_target

    @property
    def threshold_failures(self) -> list[str]:
        """One message per enforced threshold that was missed."""
        return [
            f"{gate.name.lower()} {gate.percent:.1f}% < {gate.threshold:g}%"
            for gate in (self.operations_gate, self.responses_gate)
            if not gate.passed
        ]

    def to_json(self) -> dict[str, Any]:
        """The ``coverage.json`` document."""
        return {
            "generated_at": self.generated_at,
            "records": self.record_count,
            "cleanup_records_excluded": self.cleanup_count,
            "setup_records_excluded": self.setup_count,
            "raw_files": list(self.raw_files),
            "summary": {
                "operations": _metric(self.operations_covered, self.operations_total),
                "responses": {
                    **_metric(self.responses_covered, self.responses_total),
                    "definition": "observed or targeted by a known issue (gated)",
                },
                "responses_observed": {
                    **_metric(self.responses_observed, self.responses_total),
                    "gated": False,
                },
                "responses_targeted": self.responses_targeted,
                "responses_reachable": {
                    **_metric(self.reachable_covered, self.reachable_total),
                    "gated": False,
                },
                "parameters": _metric(self.parameters_covered, self.parameters_total),
                "undocumented": {
                    "accepted": self.accepted_count,
                    "known_issue": self.known_issue_count,
                    "unexpected": self.unexpected_count,
                },
                "gates": {
                    "operations": self.operations_gate.to_json(),
                    "responses": self.responses_gate.to_json(),
                },
            },
            "operations": [
                {"method": op.method, "path": op.path, "operation_id": op.operation_id, "calls": calls}
                for op, calls in self.operations
            ],
            "responses": [
                {
                    "method": row.method,
                    "path": row.path,
                    "operation_id": row.operation_id,
                    "status": row.status,
                    "covered": row.covered,
                    "observed": row.observed,
                    "state": row.state,
                    "calls": row.calls,
                    "hits": list(row.hits),
                    "unreachable": row.unreachable,
                    "targeted": list(row.targeted),
                    "targeted_by": list(row.targeted_by),
                }
                for row in self.responses
            ],
            "undocumented": [
                {
                    "method": row.method,
                    "path": row.path,
                    "operation_id": row.operation_id,
                    "status": row.status,
                    "calls": row.calls,
                    "hits": list(row.hits),
                    "verdict": row.verdict,
                    "category": row.category,
                    "dev_id": row.dev_id,
                    "known_issues": list(row.known_issues),
                }
                for row in self.undocumented
            ],
            "parameters": [
                {
                    "method": row.method,
                    "path": row.path,
                    "operation_id": row.operation_id,
                    "calls": row.calls,
                    "params": [{"in": loc, "name": name, "seen": seen} for loc, name, seen in row.params],
                    "extra": [{"in": loc, "name": name} for loc, name in row.extra],
                }
                for row in self.parameters
            ],
        }


def _metric(covered: int, total: int) -> dict[str, Any]:
    return {"covered": covered, "total": total, "percent": round(_percent(covered, total), 1)}


def build_report(
    records: Sequence[RecordedCall],
    spec: Mapping[str, Any],
    *,
    raw_files: Sequence[str] = (),
    thresholds: Thresholds = Thresholds(),
    targets: ResponseTargets | None = None,
) -> CoverageReport:
    """Compute every metric from the raw records against ``spec`` (cleanup and setup calls are left out).

    ``targets`` is section 1 of the traceability matrix (default: :func:`load_response_targets`)."""
    if targets is None:
        targets = load_response_targets()
    cleanup_count = sum(record.cleanup for record in records)
    setup_count = sum(record.setup and not record.cleanup for record in records)
    records = [record for record in records if not record.cleanup and not record.setup]
    operations = spec_operations(spec)
    by_key = {op.key: op for op in operations}
    calls: dict[tuple[str, str], list[RecordedCall]] = defaultdict(list)
    for record in records:
        calls[(record.call.method, record.call.path_template)].append(record)

    responses: list[ResponseRow] = []
    parameters: list[ParameterRow] = []
    for op in operations:
        op_calls = calls.get(op.key, [])
        explicit = op.explicit_statuses
        for documented in op.statuses:
            hits = [
                r
                for r in op_calls
                if (
                    r.call.status not in explicit
                    if documented == DEFAULT
                    else r.call.status == int(documented)
                )
            ]
            scenario_ids = targets.get((op.method, op.path, documented), frozenset())
            targeting = [r for r in op_calls if r.known_issue and r.allure_id in scenario_ids]
            responses.append(
                ResponseRow(
                    op.method,
                    op.path,
                    op.operation_id,
                    documented,
                    len(hits),
                    _hits(hits),
                    UNREACHABLE.get((op.method, op.path, documented)),
                    tuple(sorted({r.known_issue for r in targeting if r.known_issue})),
                    tuple(sorted({r.allure_id for r in targeting if r.allure_id})),
                )
            )
        seen = {
            (loc, name)
            for r in op_calls
            for loc, names in r.call.params().items()
            for name in names
            if (loc, name) in op.params or not (loc == "header" and name.lower() in op.security_headers)
        }
        spec_params = tuple((loc, name, (loc, name) in seen) for loc, name in op.params)
        extra = tuple(sorted(seen - set(op.params), key=_location_order))
        parameters.append(
            ParameterRow(op.method, op.path, op.operation_id, len(op_calls), spec_params, extra)
        )

    undocumented: list[UndocumentedRow] = []
    for (method, path), op_calls in calls.items():
        op_or_none = by_key.get((method, path))
        if op_or_none is not None and DEFAULT in op_or_none.statuses:
            continue  # every status is documented: explicitly or through ``default``
        explicit = op_or_none.explicit_statuses if op_or_none else frozenset()
        by_status: dict[int, list[RecordedCall]] = defaultdict(list)
        for record in op_calls:
            if record.call.status not in explicit:
                by_status[record.call.status].append(record)
        for status, hits in by_status.items():
            override = find_override(method, path, status) if op_or_none else None
            operation_id = op_or_none.operation_id if op_or_none else hits[0].call.operation_id
            known = (
                tuple(sorted({h.known_issue for h in hits if h.known_issue}))
                if all(h.known_issue for h in hits)
                else ()
            )
            undocumented.append(
                UndocumentedRow(
                    method,
                    path,
                    operation_id,
                    status,
                    len(hits),
                    _hits(hits),
                    override.dev_id if override else None,
                    known,
                )
            )
    order = {op.key: index for index, op in enumerate(operations)}
    undocumented.sort(key=lambda row: (order.get((row.method, row.path), len(order)), row.path, row.status))

    op_counts = Counter((r.call.method, r.call.path_template) for r in records)
    return CoverageReport(
        operations=tuple((op, op_counts[op.key]) for op in operations),
        responses=tuple(responses),
        undocumented=tuple(undocumented),
        parameters=tuple(parameters),
        record_count=len(records),
        raw_files=tuple(raw_files),
        cleanup_count=cleanup_count,
        setup_count=setup_count,
        thresholds=thresholds,
    )


_GATE_NOTE: Final = (
    "Test Plan targets are information; only CLI thresholds (--fail-under-operations, "
    "--fail-under-responses) are enforced and change the exit code. Documented responses are gated on all "
    "36 (33/36 = 90%), counted as covered: observed, or targeted by a known issue (a known_issue test that "
    "docs/traceability-matrix.md section 1 maps to the pair called the operation). The observed number and "
    "the reachable 34 (without DEV-26) are information only."
)

# Rendering. Every value is escaped with html.escape (quote=True); no JavaScript, inline CSS only.

_CSS: Final = """
body { font-family: system-ui, sans-serif; margin: 2rem; color: #1b1f23; }
h1 { font-size: 1.5rem; } h2 { font-size: 1.15rem; margin-top: 2rem; }
table { border-collapse: collapse; width: 100%; font-size: 0.85rem; }
th, td { border: 1px solid #d0d7de; padding: 0.3rem 0.5rem; text-align: left; vertical-align: top; }
th { background: #f6f8fa; }
code { font-size: 0.85rem; }
tr.covered td.state { background: #dafbe1; }
tr.uncovered td { background: #ffebe9; }
tr.uncovered td.state { font-weight: bold; color: #a40e26; }
tr.unreachable td { background: #f6f8fa; color: #57606a; }
tr.unexpected td { background: #fff8c5; }
tr.known_issue td { background: #ddf4ff; }
tr.targeted td { background: #ddf4ff; }
.pass { color: #116329; font-weight: bold; } .fail { color: #a40e26; font-weight: bold; }
.below { color: #9a6700; font-weight: bold; } .info { color: #57606a; }
.miss { color: #a40e26; font-weight: bold; } .seen { color: #116329; }
"""


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _versus_target(gate: GateLine) -> str:
    css = "pass" if gate.meets_target else "below"
    return f'<span class="{css}">{_e(gate.versus_target)}</span>'


def _enforced(gate: GateLine) -> str:
    css = "info" if not gate.enforced else "pass" if gate.passed else "fail"
    return f'<span class="{css}">{_e(gate.enforced_text)}</span>'


def _hits_cell(hits: Sequence[str]) -> str:
    shown = "<br>".join(f"<code>{_e(hit)}</code>" for hit in hits[:MAX_HITS_SHOWN])
    if len(hits) > MAX_HITS_SHOWN:
        shown += f"<br>... and {len(hits) - MAX_HITS_SHOWN} more (see coverage.json)"
    return shown or "&mdash;"


def _row(cells: Iterable[str], css_class: str = "") -> str:
    attr = f' class="{_e(css_class)}"' if css_class else ""
    return f"<tr{attr}>" + "".join(cells) + "</tr>"


def _td(content: str, css_class: str = "") -> str:
    attr = f' class="{_e(css_class)}"' if css_class else ""
    return f"<td{attr}>{content}</td>"


def _table(headers: Sequence[str], rows: Sequence[str]) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "\n".join(rows) if rows else f'<tr><td colspan="{len(headers)}">none</td></tr>'
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table>"


def _ratio(covered: int, total: int) -> str:
    return f"{covered}/{total} ({_percent(covered, total):.1f}%)"


def render_html(report: CoverageReport) -> str:
    """``index.html``: summary, documented responses, undocumented responses, parameters."""
    ops_gate, resp_gate = report.operations_gate, report.responses_gate
    dash = _td("&mdash;")
    summary_rows = [
        _row(
            [
                _td("Operations covered"),
                _td(_e(_ratio(ops_gate.covered, ops_gate.total))),
                _td(_e(ops_gate.target_text)),
                _td(_versus_target(ops_gate)),
                _td(_enforced(ops_gate)),
            ]
        ),
        _row(
            [
                _td("Documented responses observed"),
                _td(_e(_ratio(report.responses_observed, resp_gate.total))),
                _td("information only"),
                dash,
                _td('<span class="info">no (never gated)</span>'),
            ]
        ),
        _row(
            [
                _td(
                    "Documented responses covered (observed or targeted by a known issue; gate denominator: "
                    f"all {_e(resp_gate.total)})"
                ),
                _td(_e(_ratio(resp_gate.covered, resp_gate.total))),
                _td(_e(resp_gate.target_text)),
                _td(_versus_target(resp_gate)),
                _td(_enforced(resp_gate)),
            ]
        ),
        _row(
            [
                _td("Reachable documented responses (without DEV-26)"),
                _td(_e(_ratio(report.reachable_covered, report.reachable_total))),
                _td("information only"),
                dash,
                _td('<span class="info">no (never gated)</span>'),
            ]
        ),
        _row(
            [
                _td("Spec parameters sent"),
                _td(_e(_ratio(report.parameters_covered, report.parameters_total))),
                _td("information only"),
                dash,
                dash,
            ]
        ),
        _row(
            [
                _td("Undocumented responses observed"),
                _td(_e(report.undocumented_text)),
                _td("information only"),
                dash,
                dash,
            ]
        ),
    ]

    response_rows = []
    for r in report.responses:
        if r.unreachable and not r.covered:
            css, state = "unreachable", f"unreachable, {r.unreachable}"
        elif r.observed:
            css, state = "covered", "yes"
        elif r.targeted:
            css = "targeted"
            state = f"targeted by a known issue ({', '.join(r.targeted)}: {', '.join(r.targeted_by)})"
        else:
            css, state = "uncovered", "NO (uncovered)"
        response_rows.append(
            _row(
                [
                    _td(_e(r.method)),
                    _td(f"<code>{_e(r.path)}</code>"),
                    _td(_e(r.operation_id)),
                    _td(_e(r.status)),
                    _td(_e(state), "state"),
                    _td(_e(r.calls)),
                    _td(_hits_cell(r.hits)),
                ],
                css,
            )
        )

    undocumented_rows = [
        _row(
            [
                _td(_e(u.method)),
                _td(f"<code>{_e(u.path)}</code>"),
                _td(_e(u.operation_id)),
                _td(_e(u.status)),
                _td(_e(u.verdict), "state"),
                _td(_e(u.calls)),
                _td(_hits_cell(u.hits)),
            ],
            {"accepted": "covered"}.get(u.category, u.category),
        )
        for u in report.undocumented
    ]

    parameter_rows = []
    for p in report.parameters:
        spec_cell = (
            "<br>".join(
                f'<span class="{"seen" if seen else "miss"}">{_e(loc)}: {_e(name)} '
                f"({'sent' if seen else 'NOT SENT'})</span>"
                for loc, name, seen in p.params
            )
            or "(none in spec)"
        )
        extra_cell = "<br>".join(f"{_e(loc)}: {_e(name)}" for loc, name in p.extra) or "&mdash;"
        complete = p.covered == len(p.params)
        parameter_rows.append(
            _row(
                [
                    _td(_e(p.method)),
                    _td(f"<code>{_e(p.path)}</code>"),
                    _td(_e(p.operation_id)),
                    _td(_e(p.calls)),
                    _td(_e(f"{p.covered}/{len(p.params)}"), "state"),
                    _td(spec_cell),
                    _td(extra_cell),
                ],
                "covered" if complete and p.calls else "uncovered",
            )
        )

    sources = ", ".join(Path(f).name for f in report.raw_files) or "none"
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            '<head><meta charset="utf-8"><title>Petstore API coverage</title>',
            f"<style>{_CSS}</style></head>",
            "<body>",
            "<h1>Petstore API coverage</h1>",
            f"<p>Generated {_e(report.generated_at)} from {_e(report.record_count)} recorded calls "
            f"({_e(sources)}) against <code>openapi/swagger.json</code>; "
            f"{_e(report.cleanup_count)} cleanup calls (teardown deletes) and {_e(report.setup_count)} setup "
            "calls (factories) excluded from every metric.</p>",
            "<h2>Summary</h2>",
            f"<p>{_e(_GATE_NOTE)}</p>",
            _table(
                ["Metric", "Covered", "Test Plan target", "Versus target", "Enforced (CLI threshold)"],
                summary_rows,
            ),
            "<h2>Documented responses</h2>",
            "<p><code>default</code> is covered by any status the operation does not list. "
            "<em>Targeted by a known issue (DEV-xx)</em>: not observed, but a <code>known_issue</code> test "
            "that "
            "section 1 of <code>docs/traceability-matrix.md</code> maps to the pair called the operation; it "
            "counts as covered. Uncovered rows are marked <strong>NO (uncovered)</strong>; "
            "DEV-26 rows cannot be produced by the server.</p>",
            _table(
                ["Method", "Path", "Operation", "Status", "Covered", "Calls", "Scenarios / node IDs"],
                response_rows,
            ),
            "<h2>Undocumented responses observed</h2>",
            "<p>Statuses the operation does not document (no explicit status and no <code>default</code>; "
            "on an operation with <code>default</code> they cover <code>default</code> instead): "
            "<em>accepted (DEV-xx)</em> when a row in <code>schema_overrides.py</code> covers it; otherwise "
            "<em>known issue (DEV-xx)</em> when only <code>known_issue</code> tests got it; otherwise "
            "<em>unexpected</em>.</p>",
            _table(
                ["Method", "Path", "Operation", "Status", "Verdict", "Calls", "Scenarios / node IDs"],
                undocumented_rows,
            ),
            "<h2>Parameters</h2>",
            "<p>A security header the operation uses (<code>api_key</code> on getPetById / getInventory) is "
            "not a parameter and is not listed; it counts only where the spec lists it as a header "
            "parameter (deletePet).</p>",
            _table(
                ["Method", "Path", "Operation", "Calls", "Sent", "Spec parameters", "Sent, not in spec"],
                parameter_rows,
            ),
            "</body>",
            "</html>",
            "",
        ]
    )


def render_summary(report: CoverageReport) -> str:
    """``summary.md``: the headline numbers (CI appends it to the GitHub job summary, M5.1)."""

    def gate_row(gate: GateLine, label: str) -> str:
        enforced = gate.enforced_text if gate.passed else f"**{gate.enforced_text}**"
        return (
            f"| {label} | {_ratio(gate.covered, gate.total)} | {gate.target_text} | "
            f"{gate.versus_target} | {enforced} |"
        )

    resp = report.responses_gate
    lines = [
        "## API coverage",
        "",
        "| Metric | Covered | Test Plan target | Versus target | Enforced (CLI threshold) |",
        "| --- | --- | --- | --- | --- |",
        gate_row(report.operations_gate, "Operations"),
        f"| Documented responses observed | {_ratio(report.responses_observed, resp.total)} | "
        "information only | - | no (never gated) |",
        gate_row(
            resp,
            "Documented responses covered (observed or targeted by a known issue; gate denominator: all "
            f"{resp.total})",
        ),
        "| Reachable responses (without DEV-26) | "
        f"{_ratio(report.reachable_covered, report.reachable_total)} | information only | - | "
        "no (never gated) |",
        f"| Spec parameters sent | {_ratio(report.parameters_covered, report.parameters_total)} | "
        "information only | - | - |",
        f"| Undocumented responses | {report.undocumented_text} | information only | - | - |",
        "",
        _GATE_NOTE,
        "",
        f"{report.record_count} recorded calls ({report.cleanup_count} cleanup and "
        f"{report.setup_count} setup calls excluded).",
    ]
    targeted = [r for r in report.responses if r.state == "targeted"]
    if targeted:
        lines += [
            "",
            "Targeted by a known issue (covered, not observed): "
            + ", ".join(f"`{r.method} {r.path} {r.status}` ({', '.join(r.targeted)})" for r in targeted),
        ]
    uncovered = [r for r in report.responses if not r.covered and not r.unreachable]
    if uncovered:
        lines += [
            "",
            "Uncovered documented responses: "
            + ", ".join(f"`{r.method} {r.path} {r.status}`" for r in uncovered),
        ]
    known = [u for u in report.undocumented if u.category == "known_issue"]
    if known:
        lines += [
            "",
            "Known-issue undocumented responses: "
            + ", ".join(f"`{u.method} {u.path} {u.status}` ({', '.join(u.known_issues)})" for u in known),
        ]
    unexpected = [u for u in report.undocumented if u.category == "unexpected"]
    if unexpected:
        lines += [
            "",
            "Unexpected undocumented responses: "
            + ", ".join(f"`{u.method} {u.path} {u.status}`" for u in unexpected),
        ]
    return "\n".join(lines) + "\n"


def write_outputs(report: CoverageReport, directory: Path) -> tuple[Path, Path, Path]:
    """Write ``index.html``, ``coverage.json`` and ``summary.md`` into ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    html_path, json_path, md_path = (
        directory / "index.html",
        directory / "coverage.json",
        directory / "summary.md",
    )
    html_path.write_text(render_html(report), encoding="utf-8")
    json_path.write_text(json.dumps(report.to_json(), indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_summary(report), encoding="utf-8")
    return html_path, json_path, md_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coverage_report.py",
        description="Build the API coverage report from reports/coverage/raw-*.jsonl.",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="where the raw-*.jsonl files are (default: $PETSTORE_COVERAGE_DIR or reports/coverage)",
    )
    parser.add_argument("--output-dir", type=Path, default=None, help="default: the input directory")
    parser.add_argument("--spec", type=Path, default=SPEC_PATH, help="the pinned Swagger 2.0 spec")
    parser.add_argument(
        "--fail-under-operations",
        type=float,
        default=0.0,
        metavar="PCT",
        help="exit 1 when operations (of 20) are below this %% (0..100; default 0 = not enforced)",
    )
    parser.add_argument(
        "--fail-under-responses",
        type=float,
        default=0.0,
        metavar="PCT",
        help="exit 1 when documented responses covered (observed or targeted by a known issue; of all 36, "
        "not the reachable 34) are below this %% (0..100; default 0 = not enforced)",
    )
    parser.add_argument(
        "--traceability",
        type=Path,
        default=TRACEABILITY_PATH,
        help="the traceability matrix whose section 1 maps pairs to scenario IDs",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the exit code (0 ok, 1 threshold missed, 2 no raw records)."""
    args = _parser().parse_args(argv)
    input_dir: Path = args.input_dir or output_dir()
    files, records = read_raw_files(input_dir)
    if not records:
        print(
            f"coverage: no raw records in {input_dir} (no raw-*.jsonl file holds a record). "
            "Run a suite first (e.g. `make smoke`) with PETSTORE_COVERAGE unset or 1.",
            file=sys.stderr,
        )
        return EXIT_NO_RECORDS
    thresholds = Thresholds(args.fail_under_operations, args.fail_under_responses)
    report = build_report(
        records,
        load_spec(args.spec),
        raw_files=[str(f) for f in files],
        thresholds=thresholds,
        targets=load_response_targets(args.traceability),
    )
    html_path, _, md_path = write_outputs(report, args.output_dir or input_dir)
    print(md_path.read_text(encoding="utf-8"))
    print(f"coverage: report written to {html_path}")
    failures = report.threshold_failures
    if failures:
        print("coverage: threshold missed: " + "; ".join(failures), file=sys.stderr)
        return EXIT_THRESHOLD
    return EXIT_OK
