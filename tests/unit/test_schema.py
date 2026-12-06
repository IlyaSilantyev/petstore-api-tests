"""Schema validation (brief M2.3 section 3) on real bodies from ``docs/evidence/M1.4/``."""

from __future__ import annotations

import json
from typing import Any

import allure
import httpx
import pytest
from evidence import Exchange, evidence_path, exchanges, find
from mock_sut import MockSut
from pydantic import TypeAdapter

from petstore.client import PetstoreClient, Result
from petstore.errors import ContractError
from petstore.models import Pet
from petstore.utils.attachments import MASK
from petstore.utils.schema import (
    SchemaViolation,
    UndocumentedResponse,
    expected_body,
    format_checker,
    is_rfc3339_date_time,
    response_schema_ref,
    spec,
    validate_response,
)
from petstore.utils.schema_overrides import API_RESPONSE, ERROR_BODY_RULE, OVERRIDES, Override, find_override

pytestmark = pytest.mark.unit

_ANY: TypeAdapter[Any] = TypeAdapter(Any)


def make_result(
    method: str, path: str, status: int, body: Any = None, *, content: bytes | None = None
) -> Result[Any]:
    raw = content if content is not None else (b"" if body is None else json.dumps(body).encode())
    headers = {"Content-Type": "application/json"} if raw else {}
    request = httpx.Request(method, "http://sut.test/api" + path)
    response = httpx.Response(status, headers=headers, content=raw, request=request)
    return Result(response, adapter=_ANY, operation_id="op", path_template=path)


def violation(result: Result[Any]) -> SchemaViolation:
    with pytest.raises(SchemaViolation) as caught:
        validate_response(result)
    return caught.value


# Valid evidence bodies pass

VALID = [
    ("Q1-local.txt", "POST", "/pet", 200, "/pet"),  # DEV-01
    ("Q1-local.txt", "GET", "/pet/3542537115762287941", 200, "/pet/{petId}"),
    ("Q2-local.txt", "PUT", "/pet", 200, "/pet"),  # DEV-02
    ("PET-17-18-formupdate-local.txt", "POST", "/pet/2066342685348729223", 200, "/pet/{petId}"),  # DEV-03
    ("PET-17-18-formupdate-local.txt", "POST", "/pet/1083025092866339427", 404, "/pet/{petId}"),  # DEV-03
    ("Q2-local.txt", "DELETE", "/pet/1656998646683093352", 200, "/pet/{petId}"),  # DEV-04
    ("PET-19-20-delete-local.txt", "DELETE", "/pet/3542537115762287941", 404, "/pet/{petId}"),  # empty body
    ("STO-09-10-delete-order-local.txt", "DELETE", "/store/order/2397", 200, "/store/order/{orderId}"),
    ("STO-09-10-delete-order-local.txt", "DELETE", "/store/order/2397", 404, "/store/order/{orderId}"),
    ("Q2-user-local.txt", "PUT", "/user/qa_m14_044d330a", 200, "/user/{username}"),  # DEV-06
    ("Q2-user-local.txt", "DELETE", "/user/qa_m14_044d330a", 200, "/user/{username}"),  # DEV-07
    ("Q2-user-local.txt", "DELETE", "/user/qa_m14_044d330a", 404, "/user/{username}"),  # empty body
    ("Q2-user-local.txt", "POST", "/user", 200, "/user"),  # DEV-08
    ("Q2-user-local.txt", "POST", "/user/createWithArray", 200, "/user/createWithArray"),
    ("Q2-user-local.txt", "POST", "/user/createWithList", 200, "/user/createWithList"),
    ("USR-13-logout-local.txt", "GET", "/user/logout", 200, "/user/logout"),
    ("Q2-user-local.txt", "GET", "/user/qa_m14_044d330a", 200, "/user/{username}"),
    ("Q2-user-local.txt", "GET", "/user/qa_m14_044d330a", 404, "/user/{username}"),  # DEV-09 error body
    ("PET-15-local.txt", "GET", "/pet/", 404, "/pet/{petId}"),  # DEV-09
    ("PET-16-getpet-ids-local.txt", "GET", "/pet/abc", 404, "/pet/{petId}"),  # DEV-14 body shape is fine
    ("Q6-local.txt", "GET", "/store/order/1", 200, "/store/order/{orderId}"),
    ("Q6-local.txt", "GET", "/store/order/11", 404, "/store/order/{orderId}"),
    ("Q6-local.txt", "POST", "/store/order", 200, "/store/order"),
    ("Q7-local.txt", "GET", "/store/inventory", 200, "/store/inventory"),
    ("PET-11-multistatus-local.txt", "GET", "/pet/findByStatus", 200, "/pet/findByStatus"),
    ("PET-22-23-upload-local.txt", "POST", "/uploadImage", 200, "/pet/{petId}/uploadImage"),
    ("PET-09-putpet-invalid-local.txt", "PUT", "/pet", 400, "/pet"),  # documented 400, DEV-09
    ("STO-05-06-order-invalid-local.txt", "POST", "/store/order", 400, "/store/order"),  # documented 400
    ("Q5-local.txt", "POST", "/pet", 400, "/pet"),  # DEV-01 row (G2 item 4)
    ("PET-04-local.txt", "POST", "/pet", 415, "/pet"),  # DEV-01 row (G2 item 4)
    ("USR-02-local.txt", "POST", "/user", 400, "/user"),  # DEV-16 row (G2 item 4)
]


@pytest.mark.parametrize(("name", "method", "url", "status", "template"), VALID)
def test_valid_evidence_bodies_pass(name: str, method: str, url: str, status: int, template: str) -> None:
    result = find(name, method, url, status).result(template)
    validate_response(result)
    assert result.validate() is result
    assert result.validated is True


# Invalid bodies fail with a useful path, schema fragment and masked body


def test_wrong_type_reports_json_path_and_expected_fragment() -> None:
    error = violation(make_result("GET", "/pet/{petId}", 200, {"id": "abc", "name": "x", "photoUrls": []}))
    assert error.json_path == "$.id"
    assert error.expected == {"type": "integer", "format": "int64"}
    assert "'abc' is not of type 'integer'" in str(error)
    assert '"id": "abc"' in error.body


def test_nested_wrong_type_has_the_nested_path() -> None:
    body = {"id": 1, "name": "x", "photoUrls": [], "tags": [{"id": 1, "name": 2}]}
    assert violation(make_result("POST", "/pet", 200, body)).json_path == "$.tags[0].name"


def test_missing_required_field_is_reported_at_the_object() -> None:
    error = violation(find("Q5-local.txt", "POST", "/pet", 200).result("/pet"))  # DEV-17: no name
    assert error.json_path == "$"
    assert "'name' is a required property" in str(error)


def test_dev17_bogus_status_in_find_by_status_fails_the_enum() -> None:
    error = violation(find("Q4-local.txt", "GET", "status=bogus", 200).result("/pet/findByStatus"))
    assert error.json_path == "$[0].status"


def test_dev17_bogus_status_in_find_by_tags_fails_the_enum() -> None:
    error = violation(find("PET-13-findByTags-local.txt", "GET", "tags=qa", 200).result("/pet/findByTags"))
    assert error.json_path == "$[0].status"


def test_dev18_order_status_enum_fails() -> None:
    error = violation(
        find("STO-05-06-order-invalid-local.txt", "POST", "/store/order", 200).result("/store/order")
    )
    assert error.json_path == "$.status"


def test_dev23_login_object_body_fails_the_spec_string() -> None:
    error = violation(find("Q3-local.txt", "GET", "/user/login", 200).result("/user/login"))
    assert error.json_path == "$"
    assert error.expected == {"type": "string"}


def test_inventory_values_must_be_int32() -> None:
    assert violation(make_result("GET", "/store/inventory", 200, {"a": 2**31})).json_path == "$.a"
    validate_response(make_result("GET", "/store/inventory", 200, {"a": 2**31 - 1}))


def test_int64_range_is_checked() -> None:
    body = {"id": 2**63, "name": "x", "photoUrls": []}
    assert violation(make_result("GET", "/pet/{petId}", 200, body)).json_path == "$.id"


def test_ship_date_must_be_rfc3339() -> None:
    error = violation(make_result("POST", "/store/order", 200, {"shipDate": "2026-12-02T10:00:00.000+0000"}))
    assert error.json_path == "$.shipDate"


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("2026-12-02T10:00:00.000+00:00", True),
        ("2026-12-02T10:00:00Z", True),
        ("2026-12-02t10:00:00.5-05:30", True),
        (12, True),  # `type` reports non-strings
        ("2026-12-02T10:00:00.000+0000", False),  # Java offset
        ("Wed Dec 02 17:03:39 UTC 2026", False),  # DEV-23 header format
        ("2026-12-02T10:00:00", False),  # no offset
        ("2026-12-02", False),
        ("2026-13-02T10:00:00Z", False),  # month 13
        ("2026-12-02T25:00:00Z", False),
    ],
)
def test_rfc3339_date_time(value: object, valid: bool) -> None:
    assert is_rfc3339_date_time(value) is valid


def test_format_checker_covers_date_time_and_integer_formats() -> None:
    checker = format_checker()
    assert {"date-time", "email", "int32", "int64"} <= set(checker.checkers)


def test_empty_body_where_a_schema_is_required_fails() -> None:
    assert "empty" in str(violation(make_result("GET", "/pet/{petId}", 200)))


def test_non_json_body_fails() -> None:
    text = make_result("GET", "/pet/{petId}", 200, content=b"<html>oops</html>")  # Content-Type: JSON
    assert "not JSON" in str(violation(text))


def test_malformed_xml_body_fails() -> None:
    request = httpx.Request("GET", "http://sut.test/api/pet/1")
    raw = httpx.Response(
        200, headers={"Content-Type": "application/xml"}, content=b"<Pet><id>1", request=request
    )
    result = Result(raw, adapter=_ANY, operation_id="getPetById", path_template="/pet/{petId}")
    assert "not well-formed XML" in str(violation(result))


def test_password_is_masked_in_the_violation() -> None:
    body = {"id": "x", "username": "u", "password": "s3cret"}
    error = violation(make_result("GET", "/user/{username}", 200, body))
    assert "s3cret" not in str(error)
    assert MASK in error.body


def test_violation_is_an_assertion_error_and_is_attached(monkeypatch: pytest.MonkeyPatch) -> None:
    attached: list[str] = []
    monkeypatch.setattr(allure, "attach", lambda body, name=None, **_: attached.append(name or ""))
    error = violation(make_result("GET", "/pet/{petId}", 200, {"id": "abc"}))
    assert isinstance(error, AssertionError)
    assert attached == ["schema violation: op GET /pet/{petId} -> 200"]


# Override rows (DEV-01..08) and the DEV-09 error rule


@pytest.mark.parametrize(
    "row", OVERRIDES, ids=lambda row: f"{row.dev_id}-{row.method}-{row.path}-{row.status}"
)
def test_every_override_row_accepts_its_schema_and_rejects_a_wrong_body(row: Any) -> None:
    good: Any = {"id": 1, "name": "x", "photoUrls": []} if row.schema_ref.endswith("Pet") else {"code": 200}
    validate_response(make_result(row.method, row.path, row.status, good))
    wrong = {"code": "x", "id": "x", "name": "n", "photoUrls": []}  # wrong type for Pet.id / ApiResponse.code
    assert violation(make_result(row.method, row.path, row.status, wrong)).json_path in {
        "$.code",
        "$.id",
    }
    empty = make_result(row.method, row.path, row.status)
    if row.allow_empty:
        validate_response(empty)
    else:
        violation(empty)


def test_override_rows_are_unique_and_cite_a_dev_id() -> None:
    keys = [(row.method, row.path, row.status) for row in OVERRIDES]
    assert len(keys) == len(set(keys))
    assert {row.dev_id for row in OVERRIDES} == {f"DEV-0{n}" for n in range(1, 10)} | {"DEV-16"}
    assert find_override("post", "/pet", 200) is OVERRIDES[0]


def test_override_evidence_files_exist() -> None:
    for row in OVERRIDES:
        if row.evidence:
            assert evidence_path(row.evidence).is_file(), row


def test_observed_error_rows_from_the_g2_pre_review_and_m2_6() -> None:
    added = {(r.dev_id, r.method, r.path, r.status, r.evidence) for r in OVERRIDES if r.status in (400, 415)}
    m26_415 = "M2.6/415-text-plain-local.txt"
    m26_dev28 = "M2.6/DEV-28-createWith-malformed-local.txt"
    assert added == {
        ("DEV-01", "POST", "/pet", 400, "Q5-local.txt"),
        ("DEV-01", "POST", "/pet", 415, "PET-04-local.txt"),
        ("DEV-16", "POST", "/user", 400, "USR-02-local.txt"),
        # G2 F2 (M2.6), approved by the owner on 2026-12-04
        ("DEV-09", "PUT", "/pet", 415, m26_415),
        ("DEV-09", "POST", "/pet/{petId}", 415, m26_415),
        ("DEV-09", "POST", "/pet/{petId}/uploadImage", 415, m26_415),
        ("DEV-09", "POST", "/store/order", 415, m26_415),
        ("DEV-09", "POST", "/user", 415, m26_415),
        ("DEV-09", "POST", "/user/createWithArray", 415, m26_415),
        ("DEV-09", "POST", "/user/createWithList", 415, m26_415),
        ("DEV-09", "PUT", "/user/{username}", 415, m26_415),
        ("DEV-09", "POST", "/user/createWithArray", 400, m26_dev28),  # owner: DEV-09, not DEV-28
        ("DEV-09", "POST", "/user/createWithList", 400, m26_dev28),
        # G4 (M4.5): NEW-1 from the contract stage, zero-part multipart
        ("DEV-09", "POST", "/pet/{petId}/uploadImage", 400, M45_UPLOAD),
    }


M45_UPLOAD = "M4.5/uploadImage-zero-parts-local.txt"


@pytest.mark.parametrize("url", ["/uploadImage"])
def test_upload_image_zero_part_400_validates_under_dev09(url: str) -> None:
    """G4 (M4.5) item 2: NEW-1 is DEV-09; the evidence body (a leaked Java exception) is an ApiResponse."""
    row = find_override("POST", "/pet/{petId}/uploadImage", 400)
    assert row is not None
    assert (row.dev_id, row.schema_ref, row.evidence) == ("DEV-09", API_RESPONSE, M45_UPLOAD)
    found = [e for e in exchanges(M45_UPLOAD) if e.method == "POST" and url in e.url and e.status == 400]
    assert len(found) == 3  # close delimiter only, empty body, unknown pet
    for exchange in found:
        assert json.loads(exchange.body) == {
            "code": 400,
            "type": "unknown",
            "message": "org.jvnet.mimepull.MIMEParsingException: Missing start boundary",
        }
        validate_response(exchange.result("/pet/{petId}/uploadImage"))
    control = find(M45_UPLOAD, "POST", url, 200)  # one empty part -> 200 (DEV-25)
    validate_response(control.result("/pet/{petId}/uploadImage"))
    # Only the 400 is accepted: another undocumented status on uploadImage is still a failure.
    with pytest.raises(UndocumentedResponse):
        validate_response(make_result("POST", "/pet/{petId}/uploadImage", 404, {"code": 404}))


M26_415 = "M2.6/415-text-plain-local.txt"
TEXT_PLAIN_415 = [
    ("POST", "/api/pet", "/pet"),
    ("PUT", "/api/pet", "/pet"),
    ("POST", "/store/order", "/store/order"),
    ("POST", "/api/user", "/user"),
    ("POST", "/user/createWithArray", "/user/createWithArray"),
    ("POST", "/user/createWithList", "/user/createWithList"),
    ("PUT", "/api/user/qa_m26_415", "/user/{username}"),
    ("POST", "/api/pet/7306", "/pet/{petId}"),
    ("POST", "/uploadImage", "/pet/{petId}/uploadImage"),
]


@pytest.mark.parametrize(("method", "url", "template"), TEXT_PLAIN_415)
def test_every_text_plain_415_in_the_m2_6_evidence_validates(method: str, url: str, template: str) -> None:
    validate_response(find(M26_415, method, url, 415).result(template))


def test_the_xml_415_body_validates_too() -> None:
    exchange = next(e for e in exchanges(M26_415) if e.headers.get("Content-Type") == "application/xml")
    validate_response(exchange.result("/pet"))


M26_XML = "M2.6/xml-responses-local.txt"


def test_inventory_xml_406_row_cites_dev09_and_its_evidence() -> None:
    """M3.1b item 3 (P-02, for STO-12)."""
    row = find_override("GET", "/store/inventory", 406)
    assert row is not None
    assert (row.dev_id, row.schema_ref, row.evidence, row.allow_empty) == (
        "DEV-09",
        API_RESPONSE,
        M26_XML,
        True,
    )
    assert evidence_path(row.evidence).is_file()


def test_the_real_inventory_xml_406_validates_and_parses() -> None:
    exchange = find(M26_XML, "GET", "/store/inventory", 406)
    assert exchange.headers["Content-Type"] == "application/xml"
    assert b"<apiResponse><type>unknown</type></apiResponse>" in exchange.body  # root element apiResponse
    result = exchange.result("/store/inventory", "getInventory")
    assert result.validate().validated is True
    assert result.parse() == {"type": "unknown"}
    assert expected_body("GET", "/store/inventory", 406).source == f"DEV-09 override, {M26_XML}"


def test_the_inventory_406_row_still_rejects_a_wrong_xml_body() -> None:
    body = b'<?xml version="1.0"?><apiResponse><code>x</code></apiResponse>'
    request = httpx.Request("GET", "http://sut.test/api/store/inventory")
    response = httpx.Response(406, headers={"Content-Type": "application/xml"}, content=body, request=request)
    result = Result(response, adapter=_ANY, operation_id="getInventory", path_template="/store/inventory")
    assert violation(result).json_path == "$.code"


def test_dev28_truncated_json_500_has_no_override() -> None:
    for template in ("/user/createWithArray", "/user/createWithList"):
        result = find("M2.6/DEV-28-createWith-malformed-local.txt", "POST", template, 500).result(template)
        with pytest.raises(UndocumentedResponse):
            validate_response(result)
        assert find_override("POST", template, 500) is None


def test_every_4xx_row_is_api_response_or_empty_and_no_row_is_5xx() -> None:
    for row in OVERRIDES:
        assert row.status < 500
        assert row.allow_empty is (400 <= row.status < 500)
        if row.allow_empty:
            assert row.schema_ref == API_RESPONSE


@pytest.mark.parametrize(
    ("status", "schema_ref", "message"),
    [(500, API_RESPONSE, "never an override"), (404, "#/definitions/Pet", "must use")],
)
def test_invalid_override_rows_are_refused(status: int, schema_ref: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Override("DEV-16", "POST", "/pet", status, schema_ref)


def test_removed_rows_for_unobserved_404s() -> None:
    for path, method in [
        ("/user", "POST"),
        ("/user/createWithArray", "POST"),
        ("/user/createWithList", "POST"),
        ("/user/logout", "GET"),
    ]:
        assert find_override(method, path, 404) is None


def test_every_4xx_accepts_an_empty_body() -> None:
    """Documented 4xx (spec), override 4xx (rows) and their union over the whole spec: all allow empty."""
    cases = {
        (row.method, row.path, row.status) for row in OVERRIDES if row.status < 500 and row.status >= 400
    }
    for path, operations in spec()["paths"].items():
        for method, operation in operations.items():
            for code in operation["responses"]:
                if code.isdigit() and 400 <= int(code) < 500:
                    cases.add((method.upper(), path, int(code)))
    assert len(cases) > 20
    for method, path, status in sorted(cases):
        expectation = expected_body(method, path, status)
        assert expectation.allow_empty, (method, path, status)
        validate_response(make_result(method, path, status))
        assert violation(make_result(method, path, status, {"code": "x"})).json_path == "$.code"


def test_dev09_documented_error_status_accepts_empty_or_api_response() -> None:
    assert expected_body("GET", "/pet/{petId}", 400).source == ERROR_BODY_RULE.dev_id
    validate_response(make_result("GET", "/pet/{petId}", 400))
    validate_response(
        make_result("GET", "/pet/{petId}", 400, {"code": 400, "type": "unknown", "message": "x"})
    )
    assert violation(make_result("GET", "/pet/{petId}", 400, {"code": "x"})).json_path == "$.code"
    assert violation(make_result("GET", "/pet/{petId}", 400, ["not", "an", "object"])).json_path == "$"


def test_documented_schema_wins_over_nothing() -> None:
    expectation = expected_body("GET", "/pet/{petId}", 200)
    assert expectation.schema_ref == response_schema_ref("/pet/{petId}", "GET", 200)
    assert expectation.schema_ref == "#/paths/~1pet~1{petId}/get/responses/200/schema"
    assert expectation.source == "spec"


def test_login_user_has_no_override() -> None:
    assert find_override("GET", "/user/login", 200) is None


# Undocumented statuses raise


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("POST", "/pet", 500),  # DEV-16: a 500 is never an override
        ("POST", "/user", 500),
        ("PUT", "/pet", 500),
        ("POST", "/store/order", 500),
        ("GET", "/pet/{petId}", 500),
        ("POST", "/user", 201),  # `default` documents nothing (DEV-08)
        ("POST", "/user", 404),  # rows removed at the G2 pre-review: never observed
        ("POST", "/user/createWithArray", 404),
        ("POST", "/user/createWithList", 404),
        ("GET", "/user/logout", 404),
        ("GET", "/user/logout", 500),
        ("GET", "/store/inventory", 404),  # only 200 is documented; 406 has a row since M3.1b
        ("GET", "/pet/{petId}", 415),  # no request body, so no 415 row
        ("POST", "/user/createWithArray", 500),  # DEV-28: never an override
    ],
)
def test_undocumented_status_raises(method: str, path: str, status: int) -> None:
    with pytest.raises(UndocumentedResponse, match=f"-> {status} is not documented"):
        validate_response(make_result(method, path, status, {"code": status}))


def test_undocumented_evidence_response_raises() -> None:
    exchange: Exchange = find("Q5-local.txt", "POST", "/pet", 500)
    with pytest.raises(UndocumentedResponse) as caught:
        exchange.result("/pet").validate()
    assert not isinstance(caught.value, AssertionError)  # M3.1b, Q-17: a known-issue test fails on it
    assert isinstance(caught.value, ContractError)
    assert "accepted: 200, 400, 405, 415" in str(caught.value)


def test_undocumented_response_is_still_attached(monkeypatch: pytest.MonkeyPatch) -> None:
    """M3.1b: the message and the Allure attachment are unchanged; only the base class moved."""
    attached: list[tuple[str, str]] = []
    monkeypatch.setattr(allure, "attach", lambda body, name=None, **_: attached.append((name or "", body)))
    with pytest.raises(UndocumentedResponse, match="-> 418 is not documented in the spec and has no G1"):
        validate_response(make_result("GET", "/pet/{petId}", 418, {"code": 418}))
    assert [name for name, _ in attached] == ["undocumented response: op GET /pet/{petId} -> 418"]
    assert '"code": 418' in attached[0][1]


def test_unknown_operation_raises() -> None:
    with pytest.raises(UndocumentedResponse, match="not an operation"):
        validate_response(make_result("PATCH", "/pet", 200, {}))


# Result.validate() integration with the client


def test_result_validate_chains_into_parse(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": 7, "name": "doggie", "photoUrls": [], "tags": []})]
    result = api.pet.add_pet(Pet(id=7, name="doggie", photo_urls=[]))
    assert result.validated is False
    assert result.validate().parse() == Pet(id=7, name="doggie", photo_urls=[], tags=[])
    assert result.validated is True


def test_result_validate_failure_leaves_validated_false(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": "abc"})]
    result = api.pet.get_pet_by_id(7)
    with pytest.raises(SchemaViolation):
        result.validate()
    assert result.validated is False
