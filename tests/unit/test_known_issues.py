"""``known_issue`` marks (brief M2.3 section 4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from petstore.utils.known_issues import (
    ALLURE_LINK_MARK,
    KnownIssue,
    UnknownDeviationError,
    deviation_link,
    known_issue,
    load_deviations,
)

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]


def marks_by_name(issue: KnownIssue) -> dict[str, pytest.Mark]:
    return {decorator.mark.name: decorator.mark for decorator in issue.marks}


def test_all_28_deviations_are_parsed_from_the_summary_table() -> None:
    deviations = load_deviations()
    assert sorted(deviations) == sorted(f"DEV-{n:02d}" for n in range(1, 29))
    assert deviations["DEV-28"].ticket_name == "#37"
    assert all(d.ticket_url.startswith("https://github.com/") for d in deviations.values())


def test_dev15_mark_parts() -> None:
    issue = known_issue("DEV-15")
    marks = marks_by_name(issue)
    assert set(marks) == {"known_issue", "xfail", ALLURE_LINK_MARK}
    assert marks["known_issue"].args == ("DEV-15",)
    xfail = marks["xfail"]
    assert xfail.kwargs["strict"] is True
    assert xfail.kwargs["raises"] is AssertionError
    assert xfail.kwargs["reason"] == (
        "DEV-15: PUT /pet creates the pet when it does not exist (no 404) "
        "(https://github.com/IlyaSilantyev/petstore-api-tests/issues/18)"
    )
    link = marks[ALLURE_LINK_MARK]
    assert link.args == ("https://github.com/IlyaSilantyev/petstore-api-tests/issues/18",)
    assert link.kwargs == {"link_type": "issue", "name": "DEV-15 #18"}


def test_title_with_backticks_and_colons_is_kept() -> None:
    deviation = known_issue("DEV-20").deviation
    assert deviation.title.endswith("(spec: `collectionFormat: multi`)")
    assert deviation.ticket_name == "#23"


def test_decorator_applies_every_mark() -> None:
    def test_something() -> None: ...

    decorated = known_issue("DEV-23")(test_something)
    names = sorted(mark.name for mark in getattr(decorated, "pytestmark", []))
    assert names == sorted(["known_issue", "xfail", ALLURE_LINK_MARK])


def test_unknown_dev_id_raises() -> None:
    with pytest.raises(UnknownDeviationError, match="'DEV-99' is not in the summary table"):
        known_issue("DEV-99")


def test_rows_without_a_ticket_are_ignored(tmp_path: Path) -> None:
    table = tmp_path / "known-deviations.md"
    table.write_text(
        "| ID | Title | Class | Scenario IDs | Ticket |\n| --- | --- | --- | --- | --- |\n"
        "| DEV-01 | One | spec defect | PET-01 | [#4](https://example.test/4) |\n"
        "| DEV-02 | Two | spec defect | PET-02 | TBD |\n",
        encoding="utf-8",
    )
    assert list(load_deviations(table)) == ["DEV-01"]
    with pytest.raises(UnknownDeviationError):
        known_issue("DEV-02", path=table)


def test_strict_xfail_behaviour_in_a_real_run(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\nmarkers =\n    known_issue: x\n")
    pytester.makepyfile(
        """
        import httpx
        from petstore.utils.known_issues import known_issue

        @known_issue("DEV-15")
        def test_still_broken():
            assert 200 == 404

        @known_issue("DEV-15")
        def test_fixed_now():
            assert 404 == 404

        @known_issue("DEV-15")
        def test_infrastructure_error():
            raise httpx.ConnectError("down")
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist")
    result.assert_outcomes(xfailed=1, failed=2)
    result.stdout.fnmatch_lines(["*XPASS(strict)*DEV-15*"])


KNOWN_ISSUE_VALIDATION = """
    from typing import Any

    import httpx
    from pydantic import TypeAdapter

    from petstore.client import Result
    from petstore.utils.known_issues import known_issue

    def answer(status: int, body: bytes) -> Result[Any]:
        request = httpx.Request("GET", "http://sut.test/api/pet/abc")
        headers = {"Content-Type": "application/json"}
        response = httpx.Response(status, headers=headers, content=body, request=request)
        return Result(
            response, adapter=TypeAdapter(Any), operation_id="getPetById", path_template="/pet/{petId}"
        )

    @known_issue("DEV-14")
    def test_undocumented_status_after_a_fix():
        # The server now answers 418, which neither the spec nor an override documents: new behaviour.
        answer(418, b'{"code": 418}').validate()

    @known_issue("DEV-14")
    def test_still_the_known_status():
        result = answer(404, b'{"code": 404, "type": "error", "message": "x"}')
        assert result.status == 400, result
        result.validate()

    @known_issue("DEV-14")
    def test_schema_violation():
        answer(200, b'{"id": "abc", "name": "x", "photoUrls": []}').validate()

    def test_undocumented_outside_a_known_issue():
        answer(418, b'{"code": 418}').validate()
"""


def test_undocumented_response_fails_a_known_issue_test(pytester: pytest.Pytester) -> None:
    """M3.1b item 1 (Q-17): ``UndocumentedResponse`` is not the expected failure; the other two still are."""
    pytester.makeini("[pytest]\nmarkers =\n    known_issue: x\n")
    pytester.makepyfile(KNOWN_ISSUE_VALIDATION)
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:randomly", "-rfx")
    result.assert_outcomes(failed=2, xfailed=2)
    result.stdout.fnmatch_lines(
        [
            "E *.UndocumentedResponse: GET /pet/{petId} -> 418 is not documented in the spec*",
            "FAILED *::test_undocumented_status_after_a_fix*",
            "FAILED *::test_undocumented_outside_a_known_issue*",
            "XFAIL *::test_still_the_known_status - DEV-14:*",
            "XFAIL *::test_schema_violation - DEV-14:*",
        ]
    )


def test_dev27_row_is_parsed() -> None:
    deviation = load_deviations()["DEV-27"]
    assert deviation.title == "Collection reads return 500 while pets are written concurrently"
    assert deviation.ticket_name == "#35"
    assert deviation.ticket_url == "https://github.com/IlyaSilantyev/petstore-api-tests/issues/35"


def test_deviation_link_is_only_the_allure_issue_link() -> None:
    mark = deviation_link("DEV-01").mark
    assert mark.name == ALLURE_LINK_MARK
    assert mark.args == ("https://github.com/IlyaSilantyev/petstore-api-tests/issues/4",)
    assert mark.kwargs == {"link_type": "issue", "name": "DEV-01 #4"}


def test_deviation_link_matches_the_known_issue_link() -> None:
    link = deviation_link("DEV-15").mark
    assert marks_by_name(known_issue("DEV-15"))[ALLURE_LINK_MARK] == link


def test_deviation_link_decorator_adds_no_xfail_or_marker() -> None:
    def test_something() -> None: ...

    decorated = deviation_link("DEV-08")(test_something)
    names = [mark.name for mark in getattr(decorated, "pytestmark", [])]
    assert names == [ALLURE_LINK_MARK]


def test_deviation_link_unknown_dev_id_raises(tmp_path: Path) -> None:
    with pytest.raises(UnknownDeviationError, match="'DEV-99' is not in the summary table"):
        deviation_link("DEV-99")
    table = tmp_path / "known-deviations.md"
    table.write_text(
        "| ID | Title | Class | Scenario IDs | Ticket |\n| --- | --- | --- | --- | --- |\n"
        "| DEV-01 | One | spec defect | PET-01 | [#4](https://example.test/4) |\n"
        "| DEV-02 | Two | spec defect | PET-02 | TBD |\n",
        encoding="utf-8",
    )
    assert deviation_link("DEV-01", path=table).mark.args == ("https://example.test/4",)
    with pytest.raises(UnknownDeviationError, match="'DEV-02'"):
        deviation_link("DEV-02", path=table)


def test_deviation_link_in_a_real_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest
        from petstore.utils.known_issues import deviation_link

        @deviation_link("DEV-01")
        def test_passes():
            assert 200 == 200

        @deviation_link("DEV-01")
        def test_fails():
            assert 200 == 405

        @pytest.mark.parametrize("x", [pytest.param(1, marks=deviation_link("DEV-04"))])
        def test_param(x):
            assert x == 1
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist")
    result.assert_outcomes(passed=2, failed=1)


def test_unknown_deviation_link_is_a_collection_error(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        from petstore.utils.known_issues import deviation_link

        @deviation_link("DEV-404")
        def test_x():
            pass
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*UnknownDeviationError*DEV-404*"])


def test_unknown_dev_id_is_a_collection_error(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        from petstore.utils.known_issues import known_issue

        @known_issue("DEV-404")
        def test_x():
            pass
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*UnknownDeviationError*DEV-404*"])
