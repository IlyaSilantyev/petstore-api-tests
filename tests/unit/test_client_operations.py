"""Every one of the 20 operations hits the right method, path, query and headers (brief M2.2 sections 4-5)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from mock_sut import MockSut

from petstore.client import PetstoreClient, Result
from petstore.models import Category, Order, Pet, PetStatus, Tag, User

pytestmark = pytest.mark.unit

Call = Callable[[PetstoreClient], Result[Any]]
PET = Pet(
    id=7, name="doggie", photo_urls=["u1"], category=Category(id=1, name="dogs"), tags=[Tag(id=2, name="t")]
)
ORDER = Order(id=3, pet_id=7, quantity=1, status="placed", complete=False)
USER = User(id=9, username="qa_run_abcd1234", first_name="Q", password="s3cret")

# (operationId, call, method, path, query pairs)
OPERATIONS: list[tuple[str, Call, str, str, list[tuple[str, str]]]] = [
    ("addPet", lambda a: a.pet.add_pet(PET), "POST", "/api/pet", []),
    ("updatePet", lambda a: a.pet.update_pet(PET), "PUT", "/api/pet", []),
    (
        "findPetsByStatus",
        lambda a: a.pet.find_pets_by_status([PetStatus.available, "sold"]),
        "GET",
        "/api/pet/findByStatus",
        [("status", "available"), ("status", "sold")],
    ),
    (
        "findPetsByTags",
        lambda a: a.pet.find_pets_by_tags(["t1", "t2"]),
        "GET",
        "/api/pet/findByTags",
        [("tags", "t1"), ("tags", "t2")],
    ),
    ("getPetById", lambda a: a.pet.get_pet_by_id(7), "GET", "/api/pet/7", []),
    ("updatePetWithForm", lambda a: a.pet.update_pet_with_form(7, name="n"), "POST", "/api/pet/7", []),
    ("deletePet", lambda a: a.pet.delete_pet(7), "DELETE", "/api/pet/7", []),
    ("uploadFile", lambda a: a.pet.upload_file(7, file=b"x"), "POST", "/api/pet/7/uploadImage", []),
    ("getInventory", lambda a: a.store.get_inventory(), "GET", "/api/store/inventory", []),
    ("placeOrder", lambda a: a.store.place_order(ORDER), "POST", "/api/store/order", []),
    ("getOrderById", lambda a: a.store.get_order_by_id(3), "GET", "/api/store/order/3", []),
    ("deleteOrder", lambda a: a.store.delete_order(3), "DELETE", "/api/store/order/3", []),
    ("createUser", lambda a: a.user.create_user(USER), "POST", "/api/user", []),
    (
        "createUsersWithArrayInput",
        lambda a: a.user.create_users_with_array_input([USER]),
        "POST",
        "/api/user/createWithArray",
        [],
    ),
    (
        "createUsersWithListInput",
        lambda a: a.user.create_users_with_list_input([USER]),
        "POST",
        "/api/user/createWithList",
        [],
    ),
    (
        "loginUser",
        lambda a: a.user.login_user("qa", "pw"),
        "GET",
        "/api/user/login",
        [("username", "qa"), ("password", "pw")],
    ),
    ("logoutUser", lambda a: a.user.logout_user(), "GET", "/api/user/logout", []),
    ("getUserByName", lambda a: a.user.get_user_by_name("qa"), "GET", "/api/user/qa", []),
    ("updateUser", lambda a: a.user.update_user("qa", USER), "PUT", "/api/user/qa", []),
    ("deleteUser", lambda a: a.user.delete_user("qa"), "DELETE", "/api/user/qa", []),
]


def test_there_are_20_distinct_operations() -> None:
    assert len({op[0] for op in OPERATIONS}) == 20


def test_operations_match_the_spec() -> None:
    from pathlib import Path

    spec = json.loads((Path(__file__).resolve().parents[2] / "openapi" / "swagger.json").read_text())
    in_spec = {
        (m.upper(), path, op["operationId"]) for path, ops in spec["paths"].items() for m, op in ops.items()
    }
    assert len(in_spec) == 20
    assert {op[0] for op in OPERATIONS} == {op_id for _, _, op_id in in_spec}


@pytest.mark.parametrize(
    ("operation_id", "call", "method", "path", "query"), OPERATIONS, ids=[op[0] for op in OPERATIONS]
)
def test_operation_request(
    api: PetstoreClient,
    sut: MockSut,
    operation_id: str,
    call: Call,
    method: str,
    path: str,
    query: list[tuple[str, str]],
) -> None:
    result = call(api)
    request = sut.last
    assert (request.method, request.url.path) == (method, path)
    assert request.url.params.multi_items() == query
    assert request.headers["accept"] == "application/json"
    assert result.operation_id == operation_id
    assert result.status == 200
    assert len(sut.requests) == 1


def test_model_bodies_are_sent_by_alias_without_nulls(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.add_pet(Pet(name="doggie", photo_urls=["u1"]))
    assert sut.last.headers["content-type"] == "application/json"
    assert json.loads(sut.last.content) == {"name": "doggie", "photoUrls": ["u1"]}
    api.store.place_order(ORDER)
    assert json.loads(sut.last.content) == {
        "id": 3,
        "petId": 7,
        "quantity": 1,
        "status": "placed",
        "complete": False,
    }
    api.user.create_users_with_array_input([USER, {"username": "raw", "email": None}])
    assert json.loads(sut.last.content) == [
        {"id": 9, "username": "qa_run_abcd1234", "firstName": "Q", "password": "s3cret"},
        {"username": "raw", "email": None},
    ]


def test_raw_bodies_are_sent_as_is(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.add_pet('{"name": "doggie", "photoUrls": [')
    assert sut.last.content == b'{"name": "doggie", "photoUrls": ['
    api.pet.add_pet({"name": 123, "photoUrls": "not-a-list", "status": None})
    assert json.loads(sut.last.content) == {"name": 123, "photoUrls": "not-a-list", "status": None}
    xml = b"<Pet><name>doggie</name></Pet>"
    api.pet.add_pet(xml, content_type="application/xml", accept="application/xml")
    assert sut.last.content == xml
    assert sut.last.headers["content-type"] == "application/xml"
    assert sut.last.headers["accept"] == "application/xml"
    api.user.update_user("qa", "not json")
    assert sut.last.content == b"not json"


def test_single_value_and_omitted_multi_parameters(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.find_pets_by_status("pending")
    assert sut.last.url.params.multi_items() == [("status", "pending")]
    api.pet.find_pets_by_status(None)
    assert sut.last.url.query == b""
    api.pet.find_pets_by_tags(None)
    assert sut.last.url.query == b""


def test_login_omits_none_parameters(api: PetstoreClient, sut: MockSut) -> None:
    api.user.login_user(None, None)
    assert sut.last.url.query == b""


def test_path_values_are_sent_unchecked_and_percent_encoded(api: PetstoreClient, sut: MockSut) -> None:
    api.store.get_order_by_id(11)  # DEV-13: no client-side 1..10 check
    assert sut.last.url.path == "/api/store/order/11"
    api.pet.get_pet_by_id("abc")
    assert sut.last.url.path == "/api/pet/abc"
    api.pet.delete_pet(2**64)
    assert sut.last.url.path == f"/api/pet/{2**64}"
    api.user.get_user_by_name("a/b c")
    assert sut.last.url.raw_path == b"/api/user/a%2Fb%20c"


def test_form_update_sends_only_given_fields(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.update_pet_with_form(7, name="new name", status="bogus")
    assert sut.last.headers["content-type"] == "application/x-www-form-urlencoded"
    assert sut.last.content == b"name=new+name&status=bogus"
    api.pet.update_pet_with_form(7, status="sold")
    assert sut.last.content == b"status=sold"


def test_multipart_upload(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.upload_file(7, file=("cat.png", b"\x89PNG", "image/png"), additional_metadata="meta")
    request = sut.last
    assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
    body = request.content
    assert b'Content-Disposition: form-data; name="additionalMetadata"\r\n\r\nmeta' in body
    assert b'name="file"; filename="cat.png"\r\nContent-Type: image/png\r\n\r\n\x89PNG' in body


def test_multipart_upload_with_bytes_and_without_file(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.upload_file(7, file=b"data")
    assert b'filename="upload.bin"' in sut.last.content
    api.pet.upload_file(7, additional_metadata="only")
    assert sut.last.headers["content-type"].startswith("multipart/form-data")
    assert b'name="file"' not in sut.last.content


SECURED: list[tuple[str, Call]] = [
    ("getPetById", lambda a: a.pet.get_pet_by_id(1)),
    ("getInventory", lambda a: a.store.get_inventory()),
]


@pytest.mark.parametrize(("operation_id", "call"), SECURED, ids=[s[0] for s in SECURED])
def test_api_key_is_sent_by_default_on_api_key_operations(
    api: PetstoreClient, sut: MockSut, operation_id: str, call: Call
) -> None:
    call(api)
    assert sut.last.headers["api_key"] == "special-key"


def test_api_key_can_be_overridden_or_omitted(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.get_pet_by_id(1, api_key=None)
    assert "api_key" not in sut.last.headers
    api.store.get_inventory(api_key="wrong")
    assert sut.last.headers["api_key"] == "wrong"
    api.store.get_inventory(api_key="")
    assert sut.last.headers["api_key"] == ""


@pytest.mark.parametrize(
    "call",
    [lambda a: a.pet.delete_pet(1), lambda a: a.pet.add_pet(PET), lambda a: a.store.get_order_by_id(1)],
)
def test_api_key_is_not_sent_by_default_elsewhere(api: PetstoreClient, sut: MockSut, call: Call) -> None:
    call(api)
    assert "api_key" not in sut.last.headers


def test_delete_pet_sends_api_key_header_when_given(api: PetstoreClient, sut: MockSut) -> None:
    api.pet.delete_pet(1, api_key="special-key")
    assert sut.last.headers["api_key"] == "special-key"
