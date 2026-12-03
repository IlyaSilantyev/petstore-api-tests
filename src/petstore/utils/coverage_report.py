"""Coverage report: turn ``reports/coverage/raw-*.jsonl`` into HTML, JSON and a markdown summary (brief M2.4).

Run it with ``make coverage`` (``scripts/coverage_report.py``). Metrics, against the pinned
``openapi/swagger.json``:

- **Operations:** x/20; an operation counts once any call reaches it, whatever the status.
- **Documented responses:** x/36 (operation, status) pairs. ``default`` is covered when the operation answered
  any status it does not list explicitly. Gate: :data:`RESPONSE_GATE_PERCENT` (at least 33/36). Also shown
  against the reachable denominator, without the :data:`UNREACHABLE` pairs (DEV-26).
- **Undocumented responses:** observed (operation, status) pairs that are not an explicit status of the
  operation: "accepted (DEV-xx)" when a row in :mod:`petstore.utils.schema_overrides` covers it, "unexpected"
  otherwise. On a ``default``-only operation such a status also covers ``default``.
- **Parameters:** per operation, the spec's parameters (by location and name) against the names sent.

Exit codes: 0 = written and thresholds met; 1 = a ``--fail-under-*`` threshold was missed; 2 = no raw records.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any, Final

from petstore.utils.coverage_recorder import LOCATIONS, ROOT, RecordedCall, output_dir, read_raw_files
from petstore.utils.schema_overrides import find_override

SPEC_PATH: Final = ROOT / "openapi" / "swagger.json"
HTTP_METHODS: Final = ("get", "put", "post", "delete", "options", "head", "patch")
DEFAULT: Final = "default"
RESPONSE_GATE_PERCENT: Final = 90.0
"""Test Plan section 10: documented status codes covered >= 90% (33 of 36)."""
OPERATION_GATE_PERCENT: Final = 100.0
"""Test Plan section 10: operations covered 20/20."""
UNREACHABLE: Final[Mapping[tuple[str, str, str], str]] = {
    ("GET", "/user/{username}", "400"): "DEV-26",
    ("DELETE", "/user/{username}", "400"): "DEV-26",
}
"""Documented pairs the server cannot produce (``docs/known-deviations.md``); left out of the reachable
denominator."""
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


def spec_operations(spec: Mapping[str, Any]) -> list[SpecOperation]:
    """Every operation of a Swagger 2.0 spec, in spec order (path-level parameters included)."""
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

    @property
    def covered(self) -> bool:
        return self.calls > 0


@dataclass(frozen=True, slots=True)
class UndocumentedRow:
    """An observed (operation, status) pair that is not an explicit status of the operation."""

    method: str
    path: str
    operation_id: str
    status: int
    calls: int
    hits: tuple[str, ...]
    dev_id: str | None
    """The override row's DEV-ID (accepted), or ``None`` (unexpected)."""
    covers_default: bool

    @property
    def verdict(self) -> str:
        return f"accepted ({self.dev_id})" if self.dev_id else "unexpected"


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
    """``(location, name)`` sent but not a spec parameter (e.g. the ``api_key`` security header)."""

    @property
    def covered(self) -> int:
        return sum(seen for _, _, seen in self.params)


def _percent(covered: int, total: int) -> float:
    return 100.0 * covered / total if total else 100.0


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Every metric of the report; built by :func:`build_report`."""

    operations: tuple[tuple[SpecOperation, int], ...]
    """Each spec operation with its call count."""
    responses: tuple[ResponseRow, ...]
    undocumented: tuple[UndocumentedRow, ...]
    parameters: tuple[ParameterRow, ...]
    record_count: int
    raw_files: tuple[str, ...] = ()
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
    def responses_covered(self) -> int:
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
    def unexpected_count(self) -> int:
        return sum(row.dev_id is None for row in self.undocumented)

    @property
    def operations_gate_passed(self) -> bool:
        return self.operations_percent >= OPERATION_GATE_PERCENT

    @property
    def responses_gate_passed(self) -> bool:
        return self.responses_percent >= RESPONSE_GATE_PERCENT

    def to_json(self) -> dict[str, Any]:
        """The ``coverage.json`` document."""
        return {
            "generated_at": self.generated_at,
            "records": self.record_count,
            "raw_files": list(self.raw_files),
            "summary": {
                "operations": _metric(self.operations_covered, self.operations_total),
                "responses": _metric(self.responses_covered, self.responses_total),
                "responses_reachable": _metric(self.reachable_covered, self.reachable_total),
                "parameters": _metric(self.parameters_covered, self.parameters_total),
                "undocumented": {"accepted": self.accepted_count, "unexpected": self.unexpected_count},
                "gates": {
                    "operations": {"percent": OPERATION_GATE_PERCENT, "passed": self.operations_gate_passed},
                    "responses": {"percent": RESPONSE_GATE_PERCENT, "passed": self.responses_gate_passed},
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
                    "calls": row.calls,
                    "hits": list(row.hits),
                    "unreachable": row.unreachable,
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
                    "dev_id": row.dev_id,
                    "covers_default": row.covers_default,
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
    records: Sequence[RecordedCall], spec: Mapping[str, Any], *, raw_files: Sequence[str] = ()
) -> CoverageReport:
    """Compute every metric from the raw records against ``spec``."""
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
            responses.append(
                ResponseRow(
                    op.method,
                    op.path,
                    op.operation_id,
                    documented,
                    len(hits),
                    _hits(hits),
                    UNREACHABLE.get((op.method, op.path, documented)),
                )
            )
        seen = {(loc, name) for r in op_calls for loc, names in r.call.params().items() for name in names}
        spec_params = tuple((loc, name, (loc, name) in seen) for loc, name in op.params)
        extra = tuple(sorted(seen - set(op.params), key=_location_order))
        parameters.append(
            ParameterRow(op.method, op.path, op.operation_id, len(op_calls), spec_params, extra)
        )

    undocumented: list[UndocumentedRow] = []
    for (method, path), op_calls in calls.items():
        op_or_none = by_key.get((method, path))
        explicit = op_or_none.explicit_statuses if op_or_none else frozenset()
        has_default = op_or_none is not None and DEFAULT in op_or_none.statuses
        by_status: dict[int, list[RecordedCall]] = defaultdict(list)
        for record in op_calls:
            if record.call.status not in explicit:
                by_status[record.call.status].append(record)
        for status, hits in by_status.items():
            override = find_override(method, path, status) if op_or_none else None
            operation_id = op_or_none.operation_id if op_or_none else hits[0].call.operation_id
            undocumented.append(
                UndocumentedRow(
                    method,
                    path,
                    operation_id,
                    status,
                    len(hits),
                    _hits(hits),
                    override.dev_id if override else None,
                    has_default,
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
.pass { color: #116329; font-weight: bold; } .fail { color: #a40e26; font-weight: bold; }
.miss { color: #a40e26; font-weight: bold; } .seen { color: #116329; }
"""


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _gate(passed: bool) -> str:
    return '<span class="pass">PASS</span>' if passed else '<span class="fail">FAIL</span>'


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
    summary_rows = [
        _row(
            [
                _td("Operations covered"),
                _td(_e(_ratio(report.operations_covered, report.operations_total))),
                _td(f"{OPERATION_GATE_PERCENT:.0f}% {_gate(report.operations_gate_passed)}"),
            ]
        ),
        _row(
            [
                _td("Documented responses covered"),
                _td(_e(_ratio(report.responses_covered, report.responses_total))),
                _td(f"{RESPONSE_GATE_PERCENT:.0f}% {_gate(report.responses_gate_passed)}"),
            ]
        ),
        _row(
            [
                _td("Reachable documented responses (without DEV-26)"),
                _td(_e(_ratio(report.reachable_covered, report.reachable_total))),
                _td("&mdash;"),
            ]
        ),
        _row(
            [
                _td("Spec parameters sent"),
                _td(_e(_ratio(report.parameters_covered, report.parameters_total))),
                _td("&mdash;"),
            ]
        ),
        _row(
            [
                _td("Undocumented responses observed"),
                _td(_e(f"{report.accepted_count} accepted, {report.unexpected_count} unexpected")),
                _td("&mdash;"),
            ]
        ),
    ]

    response_rows = []
    for r in report.responses:
        if r.unreachable and not r.covered:
            css, state = "unreachable", f"unreachable, {r.unreachable}"
        elif r.covered:
            css, state = "covered", "yes"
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
                _td(_e(u.verdict + (" (counts for default)" if u.covers_default else "")), "state"),
                _td(_e(u.calls)),
                _td(_hits_cell(u.hits)),
            ],
            "covered" if u.dev_id else "unexpected",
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
            f"({_e(sources)}) against <code>openapi/swagger.json</code>.</p>",
            "<h2>Summary</h2>",
            _table(["Metric", "Covered", "Gate"], summary_rows),
            "<h2>Documented responses</h2>",
            "<p><code>default</code> is covered by any status the operation does not list. "
            "Uncovered rows are marked <strong>NO (uncovered)</strong>; "
            "DEV-26 rows cannot be produced by the server.</p>",
            _table(
                ["Method", "Path", "Operation", "Status", "Covered", "Calls", "Scenarios / node IDs"],
                response_rows,
            ),
            "<h2>Undocumented responses observed</h2>",
            "<p>Statuses the operation does not list explicitly: <em>accepted (DEV-xx)</em> when a row in "
            "<code>schema_overrides.py</code> covers it, otherwise <em>unexpected</em>.</p>",
            _table(
                ["Method", "Path", "Operation", "Status", "Verdict", "Calls", "Scenarios / node IDs"],
                undocumented_rows,
            ),
            "<h2>Parameters</h2>",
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

    def gate(passed: bool) -> str:
        return "pass" if passed else "**FAIL**"

    lines = [
        "## API coverage",
        "",
        "| Metric | Covered | Gate |",
        "| --- | --- | --- |",
        f"| Operations | {_ratio(report.operations_covered, report.operations_total)} | "
        f"{OPERATION_GATE_PERCENT:.0f}% {gate(report.operations_gate_passed)} |",
        f"| Documented responses | {_ratio(report.responses_covered, report.responses_total)} | "
        f"{RESPONSE_GATE_PERCENT:.0f}% {gate(report.responses_gate_passed)} |",
        "| Reachable responses (without DEV-26) | "
        f"{_ratio(report.reachable_covered, report.reachable_total)} | - |",
        f"| Spec parameters sent | {_ratio(report.parameters_covered, report.parameters_total)} | - |",
        f"| Undocumented responses | {report.accepted_count} accepted, "
        f"{report.unexpected_count} unexpected | - |",
        "",
        f"{report.record_count} recorded calls.",
    ]
    uncovered = [r for r in report.responses if not r.covered and not r.unreachable]
    if uncovered:
        lines += [
            "",
            "Uncovered documented responses: "
            + ", ".join(f"`{r.method} {r.path} {r.status}`" for r in uncovered),
        ]
    unexpected = [u for u in report.undocumented if u.dev_id is None]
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
        help="exit 1 below this %% (0..100)",
    )
    parser.add_argument(
        "--fail-under-responses",
        type=float,
        default=0.0,
        metavar="PCT",
        help="exit 1 when documented responses (of all 36) are below this %% (0..100)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the exit code (0 ok, 1 threshold missed, 2 no raw records)."""
    args = _parser().parse_args(argv)
    input_dir: Path = args.input_dir or output_dir()
    files, records = read_raw_files(input_dir)
    if not records:
        reason = "no raw-*.jsonl files" if not files else f"the {len(files)} raw-*.jsonl file(s) are empty"
        print(
            f"coverage: no raw records in {input_dir} ({reason}). Run a suite first "
            "(e.g. `make smoke`) with PETSTORE_COVERAGE unset or 1.",
            file=sys.stderr,
        )
        return EXIT_NO_RECORDS
    report = build_report(records, load_spec(args.spec), raw_files=[str(f) for f in files])
    html_path, _, md_path = write_outputs(report, args.output_dir or input_dir)
    print(md_path.read_text(encoding="utf-8"))
    print(f"coverage: report written to {html_path}")
    failures = []
    if report.operations_percent < args.fail_under_operations:
        failures.append(f"operations {report.operations_percent:.1f}% < {args.fail_under_operations:g}%")
    if report.responses_percent < args.fail_under_responses:
        failures.append(
            f"documented responses {report.responses_percent:.1f}% < {args.fail_under_responses:g}%"
        )
    if failures:
        print("coverage: threshold missed: " + "; ".join(failures), file=sys.stderr)
        return EXIT_THRESHOLD
    return EXIT_OK
