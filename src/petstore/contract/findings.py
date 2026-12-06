"""Contract findings: what a failing example found, its classification, and the markdown report.

A :class:`Finding` is one failed check on one (minimal) example: the operation, the check, the status, the
first line of the failure, and a curl command that replays the request. :func:`classify` matches it, by
description, against :data:`RULES`, one row per known deviation a fuzzer can meet: the result is that
DEV-ID, or ``NEW`` (a candidate deviation for the owner; this module never adds DEV entries).

:func:`render_markdown` writes ``reports/contract/findings.md`` (explore) or ``findings-fixed.md`` (fixed):
findings grouped by operation and check, each with its classification and reproduction.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Final

NEW: Final = "NEW"


@dataclass(frozen=True, slots=True)
class Finding:
    """One failed check on one example."""

    operation: str
    """The Schemathesis label, e.g. ``GET /user/login``."""
    operation_id: str
    check: str
    """``<code> <title>``, e.g. ``ST108 Response header does not conform to the schema``."""
    status: int
    detail: str
    """The first line of the failure message."""
    curl: str
    body: str = ""
    """The start of the response body (for the evidence)."""

    @property
    def classification(self) -> str:
        """The DEV-ID this finding reproduces, or ``NEW``."""
        return classify(self).dev_id

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Finding:
        return cls(**data)


@dataclass(frozen=True, slots=True)
class Rule:
    """A known deviation, as a fuzzer meets it: the operations, statuses and text it shows."""

    dev_id: str
    operations: frozenset[str]
    """operationIds; empty = any."""
    statuses: frozenset[int]
    """HTTP statuses; empty = any."""
    pattern: re.Pattern[str] = field(default=re.compile(""))
    """Searched in ``check + detail + body``."""
    note: str = ""

    def matches(self, finding: Finding) -> bool:
        if self.operations and finding.operation_id not in self.operations:
            return False
        if self.statuses and finding.status not in self.statuses:
            return False
        return bool(self.pattern.search(f"{finding.check}\n{finding.detail}\n{finding.body}"))


@dataclass(frozen=True, slots=True)
class Classification:
    dev_id: str
    note: str


def _ops(*names: str) -> frozenset[str]:
    return frozenset(names)


RULES: Final[tuple[Rule, ...]] = (
    Rule(
        "DEV-23",
        _ops("loginUser"),
        frozenset({200}),
        re.compile(r"X-Expires-After|Response header does not conform|is not of type 'string'"),
        "login body is an object (spec: string); X-Expires-After is not RFC 3339",
    ),
    Rule(
        "DEV-28",
        _ops("createUsersWithArrayInput", "createUsersWithListInput"),
        frozenset({500}),
        note="createWithArray/List answer 500 where POST /user answers 400",
    ),
    Rule(
        "DEV-16",
        _ops("addPet", "updatePet", "placeOrder", "createUser", "updateUser"),
        frozenset({500}),
        note="a field the server cannot bind (wrong type, overflow) returns 500",
    ),
    Rule(
        "DEV-27",
        _ops("findPetsByStatus", "findPetsByTags", "getInventory"),
        frozenset({500}),
        note="collection read during concurrent writes",
    ),
    Rule(
        "DEV-14",
        _ops("getPetById", "updatePetWithForm", "deletePet", "getOrderById", "deleteOrder"),
        frozenset(),
        re.compile(r"NumberFormatException"),
        "path id not parsed: Java exception in the body",
    ),
)
"""Known deviations by description. Order matters: the first matching row wins."""


def classify(finding: Finding, rules: Sequence[Rule] = RULES) -> Classification:
    """The first rule that matches, else ``NEW``."""
    for rule in rules:
        if rule.matches(finding):
            return Classification(rule.dev_id, rule.note)
    return Classification(NEW, "no known deviation describes it: candidate for the owner")


def render_markdown(
    findings: Iterable[Finding],
    *,
    header: str,
    operations_run: Sequence[str] = (),
) -> str:
    """The findings report: a summary table, then each (operation, check) group with its reproduction."""
    unique = _dedupe(findings)
    lines = ["# Contract findings", "", header, ""]
    if operations_run:
        lines += [f"Operations fuzzed: {len(operations_run)}.", ""]
    if not unique:
        return "\n".join([*lines, "No findings: every example passed every check.", ""])
    lines += [
        f"Findings: {len(unique)} (by operation and check). NEW = candidate deviation for the owner.",
        "",
        "| Operation | Check | Status | Classification |",
        "| --- | --- | --- | --- |",
    ]
    for finding in unique:
        cells = [f"`{finding.operation}`", _cell(finding.check), str(finding.status), finding.classification]
        lines.append(f"| {' | '.join(cells)} |")
    lines.append("")
    for finding in unique:
        verdict = classify(finding)
        lines += [
            f"## {finding.operation}: {finding.check}",
            "",
            f"- Classification: **{verdict.dev_id}** ({verdict.note})",
            f"- Status: {finding.status}",
            f"- Detail: {_cell(finding.detail)}",
        ]
        if finding.body:
            lines.append(f"- Body: `{_cell(finding.body)}`")
        lines += ["", "```", finding.curl, "```", ""]
    return "\n".join(lines)


def _dedupe(findings: Iterable[Finding]) -> list[Finding]:
    """One finding per (operation, check, status), in order of operation then check."""
    seen: dict[tuple[str, str, int], Finding] = {}
    for finding in findings:
        seen.setdefault((finding.operation, finding.check, finding.status), finding)
    return sorted(seen.values(), key=lambda f: (f.operation, f.check, f.status))


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").replace("`", "'")
