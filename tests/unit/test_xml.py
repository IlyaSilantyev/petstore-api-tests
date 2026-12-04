"""XML bodies (brief M2.6 item 1, F1/F11) on the real exchanges in ``docs/evidence/M1.4/PET-03-xml-local.txt``
and ``docs/evidence/M2.6/xml-responses-local.txt``."""

from __future__ import annotations

import json
import shlex
from typing import Any

import httpx
import pytest
from evidence import evidence_path, find
from mock_sut import MockSut
from pydantic import TypeAdapter

from petstore.client import XML, PetstoreClient, Result
from petstore.models import ApiResponse, Order, Pet, PetStatus, User
from petstore.utils.attachments import MASK, mask_body
from petstore.utils.schema import SchemaViolation, validate_response
from petstore.utils.xml import XmlFormatError, is_xml, pet_to_xml, to_xml, xml_to_dict

pytestmark = pytest.mark.unit

PET_03 = "PET-03-xml-local.txt"
M26_XML = "M2.6/xml-responses-local.txt"
PET_03_ID = 3681104313670242345


def pet_03() -> Pet:
    return Pet.model_validate(
        {
            "id": PET_03_ID,
            "name": "qa_m14_xml",
            "photoUrls": ["u1"],
            "tags": [{"id": 1, "name": "t1"}],
            "status": "available",
        }
    )


def recorded_request_body(name: str) -> str:
    """The ``-d`` argument of the first ``$ curl`` in an evidence file."""
    command = evidence_path(name).read_text(encoding="utf-8").split("$ curl ")[1].partition("\n")[0]
    args = shlex.split(command)
    return args[args.index("-d") + 1]


# pet_to_xml follows the spec's xml names (DEV-10)


def test_pet_to_xml_matches_the_request_the_server_accepted() -> None:
    assert pet_to_xml(pet_03()) == recorded_request_body(PET_03)


def test_pet_to_xml_writes_category_and_leaves_out_none_fields() -> None:
    pet = Pet.model_validate({"name": "a&b", "photoUrls": [], "category": {"id": 2, "name": "c"}})
    assert pet_to_xml(pet) == (
        "<Pet><category><id>2</id><name>c</name></category><name>a&amp;b</name><photoUrls /></Pet>"
    )


def test_pet_round_trip() -> None:
    pet = pet_03().model_copy(update={"status": PetStatus.sold})
    assert Pet.model_validate(xml_to_dict(pet_to_xml(pet), {"$ref": "#/definitions/Pet"})) == pet


# xml_to_dict with a schema produces the JSON shape


def test_xml_to_dict_of_the_recorded_response() -> None:
    body = find(PET_03, "GET", "/pet/3681104313670242345", 200).body
    data = xml_to_dict(body, {"$ref": "#/definitions/Pet"})
    assert data == {
        "id": PET_03_ID,
        "name": "qa_m14_xml",
        "photoUrls": ["u1"],
        "status": "available",
        "tags": [{"id": 1, "name": "t1"}],
    }


def test_empty_wrappers_become_empty_lists() -> None:
    body = find(M26_XML, "GET", "/api/pet/7305", 200).body  # after PUT: <photoUrls/><tags/>
    data = xml_to_dict(body, {"$ref": "#/definitions/Pet"})
    assert (data["photoUrls"], data["tags"], data["name"]) == ([], [], "qa_m26_xml2")


def test_scalars_get_the_schema_type_and_bad_text_stays_a_string() -> None:
    order = xml_to_dict(
        "<Order><id>7</id><quantity>x</quantity><complete>false</complete></Order>",
        {"$ref": "#/definitions/Order"},
    )
    assert order == {"id": 7, "quantity": "x", "complete": False}


def test_unknown_elements_are_kept() -> None:
    data = xml_to_dict("<Tag><id>1</id><extra>a</extra><extra>b</extra></Tag>", {"$ref": "#/definitions/Tag"})
    assert data == {"id": 1, "extra": ["a", "b"]}


def test_top_level_array_and_additional_properties() -> None:
    pets = xml_to_dict(
        "<pets><Pet><id>1</id><name>a</name><photoUrls/></Pet></pets>",
        {"type": "array", "items": {"$ref": "#/definitions/Pet"}},
    )
    assert pets == [{"id": 1, "name": "a", "photoUrls": []}]
    counts = xml_to_dict(
        "<map><sold>2</sold><x>y</x></map>", {"type": "object", "additionalProperties": {"type": "integer"}}
    )
    assert counts == {"sold": 2, "x": "y"}


def test_without_a_schema_every_leaf_is_a_string() -> None:
    assert xml_to_dict("<a><b>1</b><c><d>x</d></c><b>2</b><e/></a>") == {
        "b": ["1", "2"],
        "c": {"d": "x"},
        "e": "",
    }


def test_malformed_xml_raises() -> None:
    with pytest.raises(XmlFormatError, match="not well-formed"):
        xml_to_dict("<Pet><id>1</Pet>")


def test_unwrapped_arrays_and_booleans_with_a_custom_document() -> None:
    document = {
        "definitions": {
            "Box": {
                "type": "object",
                "xml": {"name": "Box"},
                "properties": {
                    "item": {"type": "array", "items": {"type": "integer"}},
                    "open": {"type": "boolean"},
                },
            }
        }
    }
    schema = {"$ref": "#/definitions/Box"}
    text = to_xml({"item": [1, 2], "open": True}, schema, document=document)
    assert text == "<Box><item>1</item><item>2</item><open>true</open></Box>"
    assert xml_to_dict(text, schema, document=document) == {"item": [1, 2], "open": True}


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("application/xml", True),
        ("application/xml; charset=utf-8", True),
        ("TEXT/XML", True),
        ("application/atom+xml", True),
        ("application/json", False),
        (None, False),
    ],
)
def test_is_xml(content_type: str | None, expected: bool) -> None:
    assert is_xml(content_type) is expected


# Result.validate() and parse() branch on Content-Type (F1)


@pytest.mark.parametrize(
    ("name", "method", "url", "status", "template"),
    [
        (PET_03, "POST", "/api/pet", 200, "/pet"),
        (PET_03, "GET", "/pet/3681104313670242345", 200, "/pet/{petId}"),
        (M26_XML, "PUT", "/api/pet", 200, "/pet"),
        (M26_XML, "GET", "/api/pet/7305", 200, "/pet/{petId}"),
        (M26_XML, "GET", "findByStatus", 200, "/pet/findByStatus"),
        (M26_XML, "POST", "/store/order", 200, "/store/order"),
        (M26_XML, "GET", "/store/order/7305", 200, "/store/order/{orderId}"),
        (M26_XML, "POST", "/api/user", 200, "/user"),
        (M26_XML, "GET", "/api/user/qa_m26_xml", 200, "/user/{username}"),
        (M26_XML, "GET", "/user/logout", 200, "/user/logout"),
        (M26_XML, "GET", "/api/user/qa_m26_nobody", 404, "/user/{username}"),
        (M26_XML, "GET", "/api/pet/0", 404, "/pet/{petId}"),
        (M26_XML, "DELETE", "/store/order/7305", 200, "/store/order/{orderId}"),
        (M26_XML, "DELETE", "/api/user/qa_m26_xml", 200, "/user/{username}"),
        (M26_XML, "DELETE", "/api/pet/7305", 200, "/pet/{petId}"),
    ],
)
def test_recorded_xml_responses_validate(
    name: str, method: str, url: str, status: int, template: str
) -> None:
    result = find(name, method, url, status).result(template)
    assert result.validate() is result


def test_dev17_bogus_status_in_xml_fails_like_json() -> None:
    exchange = find(M26_XML, "POST", "/api/pet", 200)
    assert b"<status>qa_m26_bogus</status>" in exchange.body  # stored as sent (DEV-17)
    result = exchange.result("/pet")
    with pytest.raises(SchemaViolation) as caught:
        validate_response(result)
    assert caught.value.json_path == "$.status"


def test_dev23_login_xml_body_fails_the_spec_string() -> None:
    result = find(M26_XML, "GET", "/user/login", 200).result("/user/login")
    with pytest.raises(SchemaViolation, match="is not of type 'string'"):
        validate_response(result)


def test_parse_maps_xml_into_the_model() -> None:
    exchange = find(PET_03, "GET", "/pet/3681104313670242345", 200)
    request = httpx.Request("GET", exchange.url)
    raw = httpx.Response(200, headers=exchange.headers, content=exchange.body, request=request)
    pet = Result(raw, adapter=_adapter(Pet), operation_id="getPetById", path_template="/pet/{petId}").parse()
    assert pet == pet_03()


def test_parse_maps_xml_user_order_and_api_response() -> None:
    cases: list[tuple[str, str, str, Any, str]] = [
        ("GET", "/api/user/qa_m26_xml", "/user/{username}", User, "getUserByName"),
        ("GET", "/store/order/7305", "/store/order/{orderId}", Order, "getOrderById"),
        ("DELETE", "/api/pet/7305", "/pet/{petId}", ApiResponse, "deletePet"),
    ]
    parsed = []
    for method, url, template, model, operation_id in cases:
        exchange = find(M26_XML, method, url, 200)
        raw = httpx.Response(
            200, headers=exchange.headers, content=exchange.body, request=httpx.Request(method, exchange.url)
        )
        parsed.append(
            Result(raw, adapter=_adapter(model), operation_id=operation_id, path_template=template).parse()
        )
    user, order, api_response = parsed
    assert isinstance(user, User)
    assert (user.user_status, user.password) == (0, "s3cret-m26")
    assert isinstance(order, Order)
    assert order.complete is False
    assert order.ship_date is not None
    assert isinstance(api_response, ApiResponse)
    assert api_response.type == "unknown"


def _adapter(model: Any) -> TypeAdapter[Any]:
    return TypeAdapter(model)


# The client sends a Pet as XML when content_type is XML


def test_client_sends_a_pet_as_xml(api: PetstoreClient, sut: MockSut) -> None:
    sut.handler = lambda request: httpx.Response(
        200, headers={"Content-Type": "application/xml"}, content=request.content
    )
    pet = pet_03()
    result = api.pet.add_pet(pet, content_type=XML, accept=XML)
    assert sut.last.headers["Content-Type"] == XML
    assert sut.last.headers["Accept"] == XML
    assert sut.last.content.decode() == recorded_request_body(PET_03)
    assert result.validate().parse() == pet
    api.pet.update_pet(pet, content_type=XML)
    assert sut.last.content.startswith(b"<Pet><id>")


def test_client_sends_mappings_and_text_unchanged_with_xml(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.add_pet({"name": "x"}, content_type=XML)
    assert json.loads(sut.last.content) == {"name": "x"}  # raw mappings stay raw (negative tests)
    api.pet.add_pet("<Pet><name>x", content_type=XML)
    assert sut.last.content == b"<Pet><name>x"
    api.pet.add_pet(pet_03())
    assert json.loads(sut.last.content)["id"] == PET_03_ID  # JSON by default


# F11: masking


def test_xml_user_password_is_masked_in_attachments() -> None:
    exchange = find(M26_XML, "GET", "/api/user/qa_m26_xml", 200)
    rendered = mask_body(exchange.body, "application/xml")
    assert "s3cret-m26" not in rendered
    assert f"<password>{MASK}</password>" in rendered


def test_text_plain_password_pairs_are_masked() -> None:
    rendered = mask_body(b"username=u&password=s3cret-m26", "text/plain")
    assert "s3cret-m26" not in rendered
    rendered = mask_body(b"<User><password>s3cret-m26</password></User>", "text/plain")
    assert "s3cret-m26" not in rendered
