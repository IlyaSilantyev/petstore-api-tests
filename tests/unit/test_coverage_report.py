"""Coverage report (brief M2.4 section 2): metrics from synthetic raw records on the real spec, HTML, CLI.

Includes the five G2 pre-review decisions: ``default``-only statuses are not undocumented (1), cleanup calls
are excluded (2), the gate denominator is 36 with 34 as information (3), security headers are not
parameters (4), empty raw files are skipped (5); plus the target / enforced wording."""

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
    Thresholds,
    build_report,
    load_response_targets,
    load_spec,
    main,
    parse_response_targets,
    render_html,
    render_summary,
    spec_operations,
    target_count,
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
    cleanup: bool = False,
    setup: bool = False,
    known_issue: str | None = None,
    **params: tuple[str, ...],
) -> RecordedCall:
    call = CallRecord(method, template, OP_IDS.get((method, template), "unknownOp"), status, **params)
    return RecordedCall(call, worker, node, allure_id, cleanup, setup, known_issue)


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


def report_of(records: list[RecordedCall], thresholds: Thresholds | None = None) -> CoverageReport:
    return build_report(records, SPEC, thresholds=thresholds or Thresholds())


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
    assert not report.operations_meets_target
    assert not report.responses_meets_target


def test_every_pair_covered() -> None:
    report = report_of(full_records())
    assert (report.operations_covered, report.responses_covered, report.reachable_covered) == (20, 36, 34)
    assert report.operations_meets_target
    assert report.responses_meets_target
    assert all(row.calls == 1 for row in report.responses)
    # 200 on the four default-only operations covers default and is not undocumented (G2 decision 1)
    assert report.undocumented == ()


def test_an_operation_counts_whatever_the_status() -> None:
    report = report_of([rec("GET", "/pet/{petId}", 500), rec("GET", "/store/inventory", 503)])
    assert report.operations_covered == 2
    assert dict(((op.operation_id, calls) for op, calls in report.operations))["getPetById"] == 1
    assert report.responses_covered == 0  # neither status is documented for those operations


def test_dev26_pairs_are_excluded_from_the_reachable_denominator() -> None:
    report = report_of(full_records(skip=DEV26))
    assert (report.responses_covered, report.responses_total) == (34, 36)
    assert (report.reachable_covered, report.reachable_total) == (34, 34)
    assert report.responses_meets_target  # 94.4% >= 90%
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
    assert not at_32.responses_meets_target
    at_33 = report_of(full_records(skip=DEV26 | set(reachable[:1])))
    assert at_33.responses_covered == 33
    assert at_33.responses_meets_target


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
            rec("GET", "/store/inventory", 406),  # Accept: application/xml; DEV-09 row since M3.1b
            rec("POST", "/user/createWithArray", 404),  # covers default: not listed
            rec("POST", "/user", 200),  # covers default: not listed (DEV-08 row not needed)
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
        ("GET", "/store/inventory", 406),
        ("GET", "/not/in/spec", 200),
    }
    assert rows[("POST", "/pet", 200)].verdict == "accepted (DEV-01)"
    assert rows[("POST", "/pet", 200)].calls == 2
    assert rows[("POST", "/pet", 200)].hits == ("PET-01", "PET-02")
    assert rows[("POST", "/pet", 415)].verdict == "accepted (DEV-01)"
    assert rows[("DELETE", "/pet/{petId}", 200)].verdict == "accepted (DEV-04)"
    assert rows[("POST", "/pet/{petId}", 404)].verdict == "accepted (DEV-03)"
    assert rows[("GET", "/store/inventory", 406)].verdict == "accepted (DEV-09)"
    for key in [("GET", "/pet/{petId}", 500), ("GET", "/not/in/spec", 200)]:
        assert rows[key].verdict == "unexpected"
    assert rows[("GET", "/not/in/spec", 200)].operation_id == "unknownOp"
    assert (report.accepted_count, report.unexpected_count) == (5, 2)
    assert response(report, "POST", "/user/createWithArray", "default").covered
    assert response(report, "POST", "/user", "default").covered
    assert report.operations_covered == 7  # the unknown path is not a spec operation


def test_undocumented_responses_of_known_issue_tests_are_their_own_category() -> None:
    """M4.3 (M3.2..M3.4 open question): a status seen only in known_issue tests is "known issue (DEV-xx)"."""
    report = report_of(
        [
            rec("PUT", "/pet", 500, allure_id="PET-08", known_issue="DEV-16"),
            rec("PUT", "/pet", 500, allure_id="PET-09", known_issue="DEV-16"),
            rec("POST", "/store/order", 500, allure_id="STO-02", known_issue="DEV-16"),
            rec("POST", "/store/order", 500, allure_id="STO-03", known_issue="DEV-21"),
            rec("PUT", "/user/{username}", 500, allure_id="USR-14", known_issue="DEV-16"),
            rec("PUT", "/user/{username}", 500, allure_id="USR-08"),  # a normal test got it too
            rec("POST", "/pet", 200, allure_id="PET-01", known_issue="DEV-99"),  # override row wins
            rec("GET", "/pet/{petId}", 500, known_issue="DEV-16", setup=True),  # setup: not counted
        ]
    )
    rows = {(u.method, u.path, u.status): u for u in report.undocumented}
    assert rows[("PUT", "/pet", 500)].verdict == "known issue (DEV-16)"
    assert rows[("PUT", "/pet", 500)].category == "known_issue"
    assert rows[("POST", "/store/order", 500)].verdict == "known issue (DEV-16, DEV-21)"
    assert rows[("PUT", "/user/{username}", 500)].verdict == "unexpected"
    assert rows[("POST", "/pet", 200)].verdict == "accepted (DEV-01)"
    assert ("GET", "/pet/{petId}", 500) not in rows
    assert (report.accepted_count, report.known_issue_count, report.unexpected_count) == (1, 2, 1)
    data = report.to_json()
    assert data["summary"]["undocumented"] == {"accepted": 1, "known_issue": 2, "unexpected": 1}
    put_pet = next(u for u in data["undocumented"] if u["path"] == "/pet" and u["status"] == 500)
    assert put_pet["category"] == "known_issue"
    assert put_pet["known_issues"] == ["DEV-16"]
    summary = render_summary(report)
    assert "| Undocumented responses | 1 accepted, 2 known issue, 1 unexpected |" in summary
    assert "Known-issue undocumented responses: `PUT /pet 500` (DEV-16), " in summary
    assert "Unexpected undocumented responses: `PUT /user/{username} 500`" in summary
    html = render_html(report)
    assert '<tr class="known_issue">' in html
    assert "known issue (DEV-16, DEV-21)" in html


def test_default_only_statuses_are_never_undocumented() -> None:
    """G2 decision 1: on an operation with ``default`` every status is documented."""
    records = [
        rec(method, path, status)
        for method, path in [
            ("POST", "/user"),
            ("POST", "/user/createWithArray"),
            ("POST", "/user/createWithList"),
            ("GET", "/user/logout"),
        ]
        for status in (200, 404, 500)
    ]
    report = report_of(records)
    assert report.undocumented == ()
    assert (report.accepted_count, report.unexpected_count) == (0, 0)
    assert all(response(report, r.call.method, r.call.path_template, "default").covered for r in records)
    assert (
        "createUser"
        not in render_html(report).split("Undocumented responses observed</h2>")[1].split("<h2>")[0]
    )
    assert "counts for default" not in render_html(report)


def test_cleanup_calls_are_excluded_from_every_metric() -> None:
    """G2 decision 2: teardown deletes never count (operations, responses, parameters, undocumented)."""
    cleanup = [
        rec("DELETE", "/pet/{petId}", 200, cleanup=True, path=("petId",), header=("api_key",)),
        rec("DELETE", "/pet/{petId}", 404, cleanup=True, path=("petId",)),
        rec("DELETE", "/user/{username}", 200, cleanup=True, path=("username",)),
        rec("DELETE", "/store/order/{orderId}", 500, cleanup=True, path=("orderId",)),
        rec("GET", "/not/in/spec", 200, cleanup=True),
    ]
    only_cleanup = report_of(cleanup)
    assert only_cleanup.operations_covered == 0
    assert only_cleanup.responses_covered == 0
    assert only_cleanup.parameters_covered == 0
    assert only_cleanup.undocumented == ()
    assert all(p.extra == () for p in only_cleanup.parameters)
    assert (only_cleanup.record_count, only_cleanup.cleanup_count) == (0, 5)

    mixed = report_of([*cleanup, rec("DELETE", "/pet/{petId}", 404, path=("petId",))])
    row = response(mixed, "DELETE", "/pet/{petId}", "404")
    assert (row.calls, row.covered) == (1, True)
    assert dict((op.operation_id, calls) for op, calls in mixed.operations)["deletePet"] == 1
    params = {p.operation_id: p for p in mixed.parameters}["deletePet"].params
    assert params == (("header", "api_key", False), ("path", "petId", True))
    assert (mixed.record_count, mixed.cleanup_count) == (1, 5)
    assert mixed.to_json()["cleanup_records_excluded"] == 5
    assert "(5 cleanup and 0 setup calls excluded)" in render_summary(mixed)
    assert "5 cleanup calls (teardown deletes) and 0 setup calls (factories) excluded" in render_html(mixed)


def test_setup_calls_are_excluded_from_every_metric_and_counted() -> None:
    """G2 decision C6: factory calls never count; the report shows how many there were."""
    setup = [
        rec("POST", "/pet", 200, setup=True, body=("body",)),
        rec("POST", "/store/order", 200, setup=True, body=("body",)),
        rec("POST", "/user", 200, setup=True, body=("body",)),
        rec("GET", "/pet/{petId}", 200, setup=True, path=("petId",)),
    ]
    only_setup = report_of(setup)
    assert only_setup.operations_covered == 0
    assert only_setup.responses_covered == 0
    assert only_setup.parameters_covered == 0
    assert only_setup.undocumented == ()
    assert (only_setup.record_count, only_setup.setup_count, only_setup.cleanup_count) == (0, 4, 0)

    mixed = report_of([*setup, rec("GET", "/pet/{petId}", 200, path=("petId",))])
    assert response(mixed, "GET", "/pet/{petId}", "200").calls == 1
    assert dict((op.operation_id, calls) for op, calls in mixed.operations)["addPet"] == 0
    assert mixed.to_json()["setup_records_excluded"] == 4
    assert "(0 cleanup and 4 setup calls excluded)" in render_summary(mixed)
    assert "4 setup calls (factories) excluded from every metric" in render_html(mixed)


def test_target_properties_are_named_meets_target() -> None:
    """G2 decision C4: ``*_meets_target`` (information), never ``*_gate_passed``."""
    report = report_of([])
    assert not hasattr(report, "operations_gate_passed")
    assert not hasattr(report, "responses_gate_passed")
    assert "meets_target" in report.to_json()["summary"]["gates"]["responses"]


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
    assert rows["getPetById"].extra == ()  # the security header is neither a parameter nor unknown
    assert rows["deletePet"].params == (("header", "api_key", False), ("path", "petId", True))
    assert rows["uploadFile"].covered == 2
    assert rows["updatePetWithForm"].covered == 3  # names collected across calls
    assert rows["loginUser"].params == (("query", "username", True), ("query", "password", False))
    assert rows["addPet"].params == (("body", "body", True),)
    assert rows["getInventory"].params == ()
    assert rows["getInventory"].calls == 0
    assert (report.parameters_covered, report.parameters_total) == (9, 25)


def test_security_header_is_a_parameter_only_where_the_spec_lists_it() -> None:
    """G2 decision 4: ``api_key`` counts on deletePet (header parameter), not on getPetById/getInventory."""
    security = {op.operation_id: op.security_headers for op in OPERATIONS}
    assert security["getPetById"] == security["getInventory"] == frozenset({"api_key"})
    assert security["deletePet"] == frozenset()  # petstore_auth (oauth2) only

    secured = report_of(
        [
            rec("GET", "/pet/{petId}", 200, path=("petId",), header=("api_key",)),
            rec("GET", "/store/inventory", 200, header=("API_KEY",)),  # header names are case-insensitive
            rec("GET", "/pet/findByStatus", 200, query=("status",), header=("api_key", "X-Other")),
        ]
    )
    rows = {p.operation_id: p for p in secured.parameters}
    assert rows["getPetById"].extra == rows["getInventory"].extra == ()
    assert secured.parameters_covered == 2  # petId and status; api_key never counts there
    # findByStatus does not use the api_key scheme: a header sent there is an unknown parameter
    assert rows["findPetsByStatus"].extra == (("header", "X-Other"), ("header", "api_key"))
    assert rows["deletePet"].params[0] == ("header", "api_key", False)

    deleted = report_of([rec("DELETE", "/pet/{petId}", 200, path=("petId",), header=("api_key",))])
    row = {p.operation_id: p for p in deleted.parameters}["deletePet"]
    assert row.params == (("header", "api_key", True), ("path", "petId", True))
    assert row.extra == ()
    assert deleted.parameters_covered == 2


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
    assert data["summary"]["responses"] == {
        "covered": 34,
        "total": 36,
        "percent": 94.4,
        "definition": "observed or targeted by a known issue (gated)",
    }
    assert data["summary"]["responses_observed"] == {
        "covered": 34,
        "total": 36,
        "percent": 94.4,
        "gated": False,
    }
    assert data["summary"]["responses_targeted"] == 0
    assert data["summary"]["responses_reachable"] == {
        "covered": 34,
        "total": 34,
        "percent": 100.0,
        "gated": False,
    }
    assert data["summary"]["undocumented"] == {"accepted": 0, "known_issue": 0, "unexpected": 1}
    assert data["summary"]["gates"]["responses"] == {
        "target_percent": 90.0,
        "target_covered": 33,
        "total": 36,
        "meets_target": True,
        "enforced": False,
        "threshold": 0.0,
        "passed": True,
    }
    assert len(data["responses"]) == 36
    assert json.loads(json.dumps(data)) == data
    summary = render_summary(report)
    assert "| Operations | 20/20 (100.0%) | 100% (20/20) | meets target | no (threshold 0) |" in summary
    assert (
        "| Documented responses covered (observed or targeted by a known issue; gate denominator: all 36) "
        "| 34/36 (94.4%) | 90% (33/36) | meets target | no (threshold 0) |"
    ) in summary
    assert (
        "| Documented responses observed | 34/36 (94.4%) | information only | - | no (never gated) |"
    ) in summary
    assert (
        "| Reachable responses (without DEV-26) | 34/34 (100.0%) | information only | - | no (never gated) |"
    ) in summary
    assert "Unexpected undocumented responses: `GET /pet/{petId} 500`" in summary
    assert "Uncovered documented responses" not in summary  # DEV-26 rows are not listed as gaps


def test_target_count() -> None:
    assert target_count(90, 36) == 33
    assert target_count(100, 20) == 20
    assert target_count(90, 34) == 31
    assert target_count(0, 36) == 0


def test_gate_wording_without_and_with_enforced_thresholds() -> None:
    """G2 decision 3 and the wording fix: targets are information, only CLI thresholds are enforced."""
    low = [rec("GET", "/store/inventory", 200)]
    info = render_summary(report_of(low))
    assert "FAIL" not in info
    assert "| Operations | 1/20 (5.0%) | 100% (20/20) | below target | no (threshold 0) |" in info
    assert "| 1/36 (2.8%) | 90% (33/36) | below target | no (threshold 0) |" in info
    assert "gated on all 36 (33/36 = 90%), counted as covered: observed, or targeted by a known issue" in info
    assert "the reachable 34 (without DEV-26) are information only" in info
    html = render_html(report_of(low))
    assert "FAIL" not in html
    assert "gate denominator: all 36" in html
    assert '<span class="below">below target</span>' in html
    assert "no (never gated)" in html

    enforced = report_of(low, Thresholds(operations=100, responses=90))
    summary = render_summary(enforced)
    assert "| below target | **yes (threshold 100%): FAIL (exit 1)** |" in summary
    assert "| below target | **yes (threshold 90%): FAIL (exit 1)** |" in summary
    assert enforced.threshold_failures == ["operations 5.0% < 100%", "documented responses 2.8% < 90%"]
    assert '<span class="fail">yes (threshold 90%): FAIL (exit 1)</span>' in render_html(enforced)

    passing = report_of(full_records(skip=DEV26), Thresholds(operations=100, responses=90))
    summary = render_summary(passing)
    assert "| meets target | yes (threshold 100%): pass |" in summary
    assert "| meets target | yes (threshold 90%): pass |" in summary
    assert passing.threshold_failures == []
    gates = passing.to_json()["summary"]["gates"]
    assert gates["responses"]["enforced"]
    assert gates["responses"]["passed"]
    assert gates["responses"]["total"] == 36  # never the reachable 34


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
    assert "no raw records" in capsys.readouterr().err
    assert not (tmp_path / "index.html").exists()


def test_empty_raw_files_next_to_records_are_skipped_silently(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """G2 decision 5: exit 2 only without any record; empty files (older runs) are ignored."""
    tmp_path.joinpath("raw-gw0.jsonl").write_text("")
    tmp_path.joinpath("raw-gw2.jsonl").write_text("\n")
    write_raw(tmp_path, [rec("GET", "/store/inventory", 200)], "gw1")
    assert main(["--input-dir", str(tmp_path)]) == EXIT_OK
    captured = capsys.readouterr()
    assert captured.err == ""
    data = json.loads((tmp_path / "coverage.json").read_text())
    assert [Path(f).name for f in data["raw_files"]] == ["raw-gw1.jsonl"]


def test_only_cleanup_records_still_write_a_report(tmp_path: Path) -> None:
    write_raw(tmp_path, [rec("DELETE", "/pet/{petId}", 200, cleanup=True)])
    assert main(["--input-dir", str(tmp_path)]) == EXIT_OK
    data = json.loads((tmp_path / "coverage.json").read_text())
    assert (data["records"], data["cleanup_records_excluded"]) == (0, 1)
    assert data["summary"]["operations"]["covered"] == 0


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
    assert "no (threshold 0)" in (tmp_path / "summary.md").read_text()
    assert "FAIL" not in (tmp_path / "summary.md").read_text()
    capsys.readouterr()
    assert main(["--input-dir", str(tmp_path), "--fail-under-operations", "100"]) == EXIT_THRESHOLD
    assert "operations 5.0% < 100%" in capsys.readouterr().err
    assert "yes (threshold 100%): FAIL (exit 1)" in (tmp_path / "summary.md").read_text()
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


# G4 (M4.5) item 1: targeted coverage. A documented pair counts as covered when a known_issue test that
# section 1 of the traceability matrix maps to it called the operation.

MATRIX = """# Matrix

## 1. Response matrix

| Method | Path | Status | Scenario IDs | Notes |
| --- | --- | --- | --- | --- |
| PUT | /pet | 404 | PET-08 | updatePet |
| GET | /user/{username} | 400 | GAP | DEV-26 |
| GET | /pet/findByStatus | 200 | PET-10, E2E-02 | |

## 2. Undocumented responses

| Method | Path | Status | Scenario IDs | Notes |
| --- | --- | --- | --- | --- |
| POST | /pet | 200 | PET-01 | not section 1 |
"""


def test_parse_response_targets_reads_section_1_only() -> None:
    targets = parse_response_targets(MATRIX)
    assert targets == {
        ("PUT", "/pet", "404"): frozenset({"PET-08"}),
        ("GET", "/user/{username}", "400"): frozenset(),
        ("GET", "/pet/findByStatus", "200"): frozenset({"PET-10", "E2E-02"}),
    }


@pytest.mark.parametrize(
    ("markdown", "message"),
    [
        ("# no section", "no section"),
        ("## 1. Response matrix\n\nno table\n", "no response rows"),
        (
            "## 1. R\n| Method | Path | Status | Scenario IDs |\n| GET | /x | 200 | PET-1 |\n",
            "not scenario IDs",
        ),
    ],
)
def test_parse_response_targets_rejects_a_broken_matrix(markdown: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_response_targets(markdown)


def test_the_repository_matrix_maps_all_36_documented_pairs() -> None:
    targets = load_response_targets()
    documented = {(op.method, op.path, status) for op in OPERATIONS for status in op.statuses}
    assert set(targets) == documented
    assert {key for key, ids in targets.items() if not ids} == DEV26  # the only GAP rows
    assert targets[("PUT", "/pet", "404")] == frozenset({"PET-08"})
    assert all("CON-01" not in ids for ids in targets.values())  # CON-01 targets no response


def test_a_known_issue_test_mapped_to_the_pair_covers_it() -> None:
    """PET-08 (known_issue DEV-15) gets a 200 instead of the documented 404: covered, not observed."""
    targeted = rec("PUT", "/pet", 200, allure_id="PET-08", known_issue="DEV-15", node="t.py::test_pet08")
    report = report_of([targeted])
    row = response(report, "PUT", "/pet", "404")
    assert (row.observed, row.covered, row.state) == (False, True, "targeted")
    assert (row.targeted, row.targeted_by) == (("DEV-15",), ("PET-08",))
    assert (report.responses_observed, report.responses_covered, report.responses_targeted) == (0, 1, 1)
    assert report.responses_gate.covered == 1  # the gate counts covered
    data = report.to_json()
    put404 = next(
        r for r in data["responses"] if (r["method"], r["path"], r["status"]) == ("PUT", "/pet", "404")
    )
    assert put404["hits"] == []  # no observed hit
    assert (put404["state"], put404["targeted"], put404["targeted_by"]) == (
        "targeted",
        ["DEV-15"],
        ["PET-08"],
    )
    assert data["summary"]["responses"]["covered"] == 1
    assert data["summary"]["responses_observed"]["covered"] == 0
    html = render_html(report)
    assert escape("targeted by a known issue (DEV-15: PET-08)") in html
    assert '<tr class="targeted">' in html
    assert "Targeted by a known issue (covered, not observed): `PUT /pet 404` (DEV-15)" in render_summary(
        report
    )


@pytest.mark.parametrize(
    "record",
    [
        rec("PUT", "/pet", 200, allure_id="PET-08"),  # mapped, but not a known_issue test
        rec("PUT", "/pet", 200, allure_id="PET-07", known_issue="DEV-02"),  # known issue, not mapped to 404
        rec("POST", "/pet", 200, allure_id="PET-08", known_issue="DEV-15"),  # mapped test, other operation
        rec("PUT", "/pet", 200, allure_id="PET-08", known_issue="DEV-15", cleanup=True),  # cleanup call
        rec("PUT", "/pet", 200, known_issue="DEV-15"),  # no allure.id
    ],
)
def test_targeting_needs_a_mapped_known_issue_test_calling_the_operation(record: RecordedCall) -> None:
    row = response(report_of([record]), "PUT", "/pet", "404")
    assert (row.covered, row.state, row.targeted) == (False, "uncovered", ())


def test_gap_rows_are_never_targeted() -> None:
    record = rec("GET", "/user/{username}", 404, allure_id="USR-07", known_issue="DEV-26")
    report = report_of([record])
    row = response(report, "GET", "/user/{username}", "400")
    assert (row.covered, row.targeted, row.unreachable) == (False, (), "DEV-26")
    assert response(report, "GET", "/user/{username}", "404").state == "observed"


def test_observed_wins_over_targeted_and_both_numbers_reach_the_gate() -> None:
    """Full observed coverage minus PUT /pet 404 and the DEV-26 pairs: 33 observed, 34 covered with PET-08."""
    skip = DEV26 | {("PUT", "/pet", "404")}
    targeted = rec("PUT", "/pet", 200, allure_id="PET-08", known_issue="DEV-15")
    report = report_of([*full_records(skip=skip), targeted], Thresholds(responses=94))
    assert (report.responses_observed, report.responses_covered) == (33, 34)
    assert report.responses_meets_target
    assert report.threshold_failures == []  # 94.4% covered >= 94%; observed would be 91.7%
    observed_only = report_of(full_records(skip=skip), Thresholds(responses=94))
    assert observed_only.threshold_failures == ["documented responses 91.7% < 94%"]
    both = report_of(
        [*full_records(skip=DEV26), rec("PUT", "/pet", 200, allure_id="PET-08", known_issue="DEV-15")]
    )
    assert response(both, "PUT", "/pet", "404").state == "observed"
    assert both.responses_targeted == 0


def test_main_reads_the_traceability_argument(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_raw(tmp_path, [rec("PUT", "/pet", 200, allure_id="PET-08", known_issue="DEV-15")])
    matrix = tmp_path / "matrix.md"
    matrix.write_text(MATRIX, encoding="utf-8")
    assert main(["--input-dir", str(tmp_path), "--traceability", str(matrix)]) == EXIT_OK
    data = json.loads((tmp_path / "coverage.json").read_text(encoding="utf-8"))
    assert (data["summary"]["responses"]["covered"], data["summary"]["responses_observed"]["covered"]) == (
        1,
        0,
    )
    capsys.readouterr()
