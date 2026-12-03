"""Coverage report (brief M2.4 section 2): metrics from synthetic raw records on the real spec, HTML, CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Set as AbstractSet
from html import escape
from pathlib import Path
from typing import Any

import pytest

from petstore.utils.coverage_recorder import CallRecord, CoverageRecorder, RecordedCall
from petstore.utils.coverage_report import (
    EXIT_NO_RECORDS,
    EXIT_OK,
    EXIT_THRESHOLD,
    SPEC_PATH,
    UNREACHABLE,
    CoverageReport,
    build_report,
    load_spec,
    main,
    render_html,
    render_summary,
    spec_operations,
)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SPEC = load_spec()
OPERATIONS = spec_operations(SPEC)
OP_IDS = {op.key: op.operation_id for op in OPERATIONS}
DEV26 = {("GET", "/user/{username}", "400"), ("DELETE", "/user/{username}", "400")}


def rec(
    method: str,
    template: str,
    status: int,
    *,
    node: str = "tests/x.py::test_a",
    allure_id: str | None = None,
    worker: str = "gw0",
    **params: tuple[str, ...],
) -> RecordedCall:
    call = CallRecord(method, template, OP_IDS.get((method, template), "unknownOp"), status, **params)
    return RecordedCall(call, worker, node, allure_id)


def full_records(*, skip: AbstractSet[tuple[str, str, str]] = frozenset()) -> list[RecordedCall]:
    """One call per documented pair (``default`` via a 200), minus ``skip``."""
    records = []
    for op in OPERATIONS:
        for status in op.statuses:
            if (op.method, op.path, status) in skip:
                continue
            code = 200 if status == "default" else int(status)
            records.append(rec(op.method, op.path, code, node=f"t.py::{op.operation_id}_{status}"))
    return records


def report_of(records: list[RecordedCall]) -> CoverageReport:
    return build_report(records, SPEC)


def response(report: CoverageReport, method: str, path: str, status: str) -> Any:
    return next(r for r in report.responses if (r.method, r.path, r.status) == (method, path, status))


# The spec


def test_spec_has_20_operations_36_documented_responses_25_parameters() -> None:
    assert len(OPERATIONS) == 20
    assert sum(len(op.statuses) for op in OPERATIONS) == 36
    assert sum(len(op.params) for op in OPERATIONS) == 25
    assert {key for key in UNREACHABLE} == DEV26
    defaults = {op.operation_id for op in OPERATIONS if "default" in op.statuses}
    assert defaults == {"createUser", "createUsersWithArrayInput", "createUsersWithListInput", "logoutUser"}


# Metrics


def test_empty_run_covers_nothing() -> None:
    report = report_of([])
    assert (report.operations_covered, report.operations_total) == (0, 20)
    assert (report.responses_covered, report.responses_total) == (0, 36)
    assert (report.reachable_covered, report.reachable_total) == (0, 34)
    assert (report.parameters_covered, report.parameters_total) == (0, 25)
    assert not report.operations_gate_passed
    assert not report.responses_gate_passed


def test_every_pair_covered() -> None:
    report = report_of(full_records())
    assert (report.operations_covered, report.responses_covered, report.reachable_covered) == (20, 36, 34)
    assert report.operations_gate_passed
    assert report.responses_gate_passed
    assert all(row.calls == 1 for row in report.responses)
    # 200 on the four default-only operations is accepted by DEV-08 rows
    assert {(u.operation_id, u.verdict, u.covers_default) for u in report.undocumented} == {
        ("createUser", "accepted (DEV-08)", True),
        ("createUsersWithArrayInput", "accepted (DEV-08)", True),
        ("createUsersWithListInput", "accepted (DEV-08)", True),
        ("logoutUser", "accepted (DEV-08)", True),
    }


def test_an_operation_counts_whatever_the_status() -> None:
    report = report_of([rec("GET", "/pet/{petId}", 500), rec("GET", "/store/inventory", 503)])
    assert report.operations_covered == 2
    assert dict(((op.operation_id, calls) for op, calls in report.operations))["getPetById"] == 1
    assert report.responses_covered == 0  # neither status is documented for those operations


def test_dev26_pairs_are_excluded_from_the_reachable_denominator() -> None:
    report = report_of(full_records(skip=DEV26))
    assert (report.responses_covered, report.responses_total) == (34, 36)
    assert (report.reachable_covered, report.reachable_total) == (34, 34)
    assert report.responses_gate_passed  # 94.4% >= 90%
    for method, path, status in DEV26:
        row = response(report, method, path, status)
        assert row.unreachable == "DEV-26"
        assert not row.covered


def test_response_gate_is_33_of_36() -> None:
    reachable = [(op.method, op.path, s) for op in OPERATIONS for s in op.statuses]
    two_more = set(reachable[:1]) | set(reachable[2:3])  # two ordinary pairs plus DEV-26
    assert not two_more & DEV26
    at_32 = report_of(full_records(skip=DEV26 | two_more))
    assert at_32.responses_covered == 32
    assert not at_32.responses_gate_passed
    at_33 = report_of(full_records(skip=DEV26 | set(reachable[:1])))
    assert at_33.responses_covered == 33
    assert at_33.responses_gate_passed


def test_default_rule() -> None:
    report = report_of(
        [
            rec("POST", "/user", 200),  # any status not listed covers default
            rec("POST", "/user/createWithList", 404),  # also an error status
            rec("GET", "/pet/{petId}", 200),  # explicit statuses never touch default
        ]
    )
    assert response(report, "POST", "/user", "default").covered
    assert response(report, "POST", "/user/createWithList", "default").covered
    assert not response(report, "POST", "/user/createWithArray", "default").covered
    assert not response(report, "GET", "/user/logout", "default").covered
    assert response(report, "GET", "/pet/{petId}", "200").covered
    assert not response(report, "GET", "/pet/{petId}", "404").covered


def test_undocumented_accepted_vs_unexpected() -> None:
    report = report_of(
        [
            rec("POST", "/pet", 200, allure_id="PET-01"),  # DEV-01 row
            rec("POST", "/pet", 200, allure_id="PET-02"),
            rec("POST", "/pet", 415),  # DEV-01 row (observed)
            rec("DELETE", "/pet/{petId}", 200),  # DEV-04 row
            rec("POST", "/pet/{petId}", 404),  # DEV-03 row
            rec("GET", "/pet/{petId}", 500),  # no row: 5xx stay failures
            rec("POST", "/store/order", 415),  # no row
            rec("POST", "/user/createWithArray", 404),  # covers default, but no row
            rec("GET", "/pet/{petId}", 404),  # documented: not listed
            rec("GET", "/not/in/spec", 200),  # unknown operation
        ]
    )
    rows = {(u.method, u.path, u.status): u for u in report.undocumented}
    assert set(rows) == {
        ("POST", "/pet", 200),
        ("POST", "/pet", 415),
        ("DELETE", "/pet/{petId}", 200),
        ("POST", "/pet/{petId}", 404),
        ("GET", "/pet/{petId}", 500),
        ("POST", "/store/order", 415),
        ("POST", "/user/createWithArray", 404),
        ("GET", "/not/in/spec", 200),
    }
    assert rows[("POST", "/pet", 200)].verdict == "accepted (DEV-01)"
    assert rows[("POST", "/pet", 200)].calls == 2
    assert rows[("POST", "/pet", 200)].hits == ("PET-01", "PET-02")
    assert rows[("POST", "/pet", 415)].verdict == "accepted (DEV-01)"
    assert rows[("DELETE", "/pet/{petId}", 200)].verdict == "accepted (DEV-04)"
    assert rows[("POST", "/pet/{petId}", 404)].verdict == "accepted (DEV-03)"
    for key in [("GET", "/pet/{petId}", 500), ("POST", "/store/order", 415), ("GET", "/not/in/spec", 200)]:
        assert rows[key].verdict == "unexpected"
    assert rows[("POST", "/user/createWithArray", 404)].verdict == "unexpected"
    assert rows[("POST", "/user/createWithArray", 404)].covers_default
    assert not rows[("POST", "/pet", 200)].covers_default
    assert rows[("GET", "/not/in/spec", 200)].operation_id == "unknownOp"
    assert (report.accepted_count, report.unexpected_count) == (4, 4)
    assert report.operations_covered == 6  # the unknown path is not a spec operation


def test_parameter_coverage() -> None:
    report = report_of(
        [
            rec("GET", "/pet/{petId}", 200, path=("petId",), header=("api_key",)),
            rec("DELETE", "/pet/{petId}", 200, path=("petId",)),
            rec("POST", "/pet/{petId}/uploadImage", 200, path=("petId",), form_data=("file",)),
            rec("POST", "/pet/{petId}", 200, path=("petId",), form_data=("name",)),
            rec("POST", "/pet/{petId}", 200, path=("petId",), form_data=("status",)),
            rec("GET", "/user/login", 200, query=("username",)),
            rec("POST", "/pet", 200, body=("body",)),
        ]
    )
    rows = {p.operation_id: p for p in report.parameters}
    assert rows["getPetById"].params == (("path", "petId", True),)
    assert rows["getPetById"].extra == (("header", "api_key"),)  # security header, not a spec parameter
    assert rows["deletePet"].params == (("header", "api_key", False), ("path", "petId", True))
    assert rows["uploadFile"].covered == 2
    assert rows["updatePetWithForm"].covered == 3  # names collected across calls
    assert rows["loginUser"].params == (("query", "username", True), ("query", "password", False))
    assert rows["addPet"].params == (("body", "body", True),)
    assert rows["getInventory"].params == ()
    assert rows["getInventory"].calls == 0
    assert (report.parameters_covered, report.parameters_total) == (9, 25)


def test_hits_prefer_allure_id_then_node_id() -> None:
    report = report_of(
        [
            rec("GET", "/store/inventory", 200, allure_id="STO-01", node="t.py::a"),
            rec("GET", "/store/inventory", 200, node="t.py::b"),
            rec("GET", "/store/inventory", 200, node="t.py::b"),
            RecordedCall(CallRecord("GET", "/store/inventory", "getInventory", 200), "main"),
        ]
    )
    row = response(report, "GET", "/store/inventory", "200")
    assert row.calls == 4
    assert row.hits == ("(outside a test)", "STO-01", "t.py::b")


# Rendering


def test_html_has_every_documented_pair_and_labels() -> None:
    report = report_of(full_records(skip=DEV26 | {("PUT", "/pet", "405")}))
    html = render_html(report)
    for op in OPERATIONS:
        for status in op.statuses:
            cells = (
                f"<td>{op.method}</td><td><code>{escape(op.path)}</code></td>"
                f"<td>{op.operation_id}</td><td>{status}</td>"
            )
            assert cells in html, cells
    put_405 = '<tr class="uncovered"><td>PUT</td><td><code>/pet</code></td><td>updatePet</td><td>405</td>'
    assert put_405 + '<td class="state">NO (uncovered)</td>' in html
    assert html.count("NO (uncovered)</td>") == 1
    assert html.count('<td class="state">unreachable, DEV-26</td>') == 2
    assert "33/36 (91.7%)" in html
    assert "33/34 (97.1%)" in html
    assert "<script" not in html.lower()
    assert "<style>" in html
    assert "<link" not in html


def test_html_escapes_every_value() -> None:
    evil = '<script>alert("x")</script>&'
    report = report_of(
        [
            rec("GET", "/store/inventory", 200, node=f"t.py::test[{evil}]"),
            rec("GET", "/evil/<b>", 200, allure_id=evil),
            rec("GET", "/pet/{petId}", 200, path=("petId",), header=(evil,)),
        ]
    )
    html = render_html(report)
    assert "<script" not in html
    assert "<b>" not in html
    assert escape(evil, quote=True) in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;&amp;" in html


def test_hits_are_capped_in_html_but_not_in_json() -> None:
    records = [rec("GET", "/store/inventory", 200, node=f"t.py::test_{i:02}") for i in range(30)]
    report = report_of(records)
    assert "and 5 more (see coverage.json)" in render_html(report)
    data = report.to_json()
    inventory = next(r for r in data["responses"] if r["operation_id"] == "getInventory")
    assert len(inventory["hits"]) == 30


def test_json_and_summary() -> None:
    report = report_of([*full_records(skip=DEV26), rec("GET", "/pet/{petId}", 500)])
    data = report.to_json()
    assert data["summary"]["operations"] == {"covered": 20, "total": 20, "percent": 100.0}
    assert data["summary"]["responses"] == {"covered": 34, "total": 36, "percent": 94.4}
    assert data["summary"]["responses_reachable"] == {"covered": 34, "total": 34, "percent": 100.0}
    assert data["summary"]["undocumented"] == {"accepted": 4, "unexpected": 1}
    assert data["summary"]["gates"]["responses"] == {"percent": 90.0, "passed": True}
    assert len(data["responses"]) == 36
    assert json.loads(json.dumps(data)) == data
    summary = render_summary(report)
    assert "| Operations | 20/20 (100.0%) | 100% pass |" in summary
    assert "| Documented responses | 34/36 (94.4%) | 90% pass |" in summary
    assert "| Reachable responses (without DEV-26) | 34/34 (100.0%) | - |" in summary
    assert "Unexpected undocumented responses: `GET /pet/{petId} 500`" in summary
    assert "Uncovered documented responses" not in summary  # DEV-26 rows are not listed as gaps


# CLI and exit codes


def write_raw(directory: Path, records: list[RecordedCall], worker: str = "gw0") -> None:
    recorder = CoverageRecorder(worker=worker)
    recorder.records.extend(records)
    recorder.write(directory)


def test_exit_2_without_raw_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--input-dir", str(tmp_path / "missing")]) == EXIT_NO_RECORDS
    assert "no raw records" in capsys.readouterr().err
    tmp_path.joinpath("raw-gw0.jsonl").write_text("")
    assert main(["--input-dir", str(tmp_path)]) == EXIT_NO_RECORDS
    assert "file(s) are empty" in capsys.readouterr().err
    assert not (tmp_path / "index.html").exists()


def test_exit_0_writes_three_outputs_from_all_workers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    records = full_records()
    write_raw(tmp_path, records[:10], "gw0")
    write_raw(tmp_path, records[10:], "gw1")
    assert main(["--input-dir", str(tmp_path)]) == EXIT_OK
    assert {p.name for p in tmp_path.iterdir()} >= {"index.html", "coverage.json", "summary.md"}
    data = json.loads((tmp_path / "coverage.json").read_text())
    assert data["summary"]["responses"]["covered"] == 36
    assert len(data["raw_files"]) == 2
    assert "## API coverage" in capsys.readouterr().out


def test_exit_1_when_a_threshold_is_missed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_raw(tmp_path, [rec("GET", "/store/inventory", 200)])
    assert main(["--input-dir", str(tmp_path)]) == EXIT_OK  # defaults are 0
    assert main(["--input-dir", str(tmp_path), "--fail-under-operations", "100"]) == EXIT_THRESHOLD
    assert "operations 5.0% < 100%" in capsys.readouterr().err
    assert main(["--input-dir", str(tmp_path), "--fail-under-responses", "90"]) == EXIT_THRESHOLD
    assert "documented responses 2.8% < 90%" in capsys.readouterr().err
    assert (tmp_path / "index.html").exists()  # the report is still written


def test_gate_values_pass_at_33_of_36(tmp_path: Path) -> None:
    reachable = [(op.method, op.path, s) for op in OPERATIONS for s in op.statuses]
    write_raw(tmp_path, full_records(skip=DEV26 | set(reachable[:1])))
    args = ["--input-dir", str(tmp_path), "--fail-under-operations", "100", "--fail-under-responses", "90"]
    assert main(args) == EXIT_OK


def test_output_dir_option(tmp_path: Path) -> None:
    write_raw(tmp_path / "in", [rec("GET", "/store/inventory", 200)])
    assert main(["--input-dir", str(tmp_path / "in"), "--output-dir", str(tmp_path / "out")]) == EXIT_OK
    assert (tmp_path / "out" / "index.html").exists()


def test_script_entry_point_exit_code(tmp_path: Path) -> None:
    script = ROOT / "scripts" / "coverage_report.py"
    done = subprocess.run(
        [sys.executable, str(script), "--input-dir", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "no raw records" in done.stderr
    assert SPEC_PATH == ROOT / "openapi" / "swagger.json"
