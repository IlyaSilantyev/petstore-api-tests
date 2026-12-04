"""``BaseClient`` retries, response callbacks and ``Result`` (brief M2.2 sections 2, 3 and 5)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx
import pytest
from mock_sut import UNIT_SETTINGS, MockSut
from pydantic import ValidationError

import petstore.client as client_package
from petstore.client import CallRecord, PetstoreClient
from petstore.client.base import CONNECT_ERRORS, READ_ERRORS, BaseClient
from petstore.errors import ReadOnlyEnvironmentError
from petstore.models import Pet

pytestmark = pytest.mark.unit

RETRY_SOURCE_FILES = sorted((Path(__file__).resolve().parents[2] / "src" / "petstore").rglob("*.py"))


def error(cls: type[httpx.TransportError]) -> httpx.TransportError:
    return cls("boom", request=httpx.Request("GET", "http://sut.test/"))


# Retries (rule 4): only connection errors and 502/503/504, at most 2 retries, no delay


@pytest.mark.parametrize("status", [502, 503, 504])
def test_retries_gateway_statuses_then_succeeds(api: PetstoreClient, sut: MockSut, status: int) -> None:
    sut.script = [httpx.Response(status), httpx.Response(status), httpx.Response(200, json={})]
    assert api.store.get_inventory().status == 200
    assert len(sut.requests) == 3


@pytest.mark.parametrize("status", [502, 503, 504])
def test_retries_at_most_twice_and_returns_the_last_response(
    api: PetstoreClient, sut: MockSut, status: int
) -> None:
    sut.script = [httpx.Response(status)] * 5
    assert api.store.get_inventory().status == status
    assert len(sut.requests) == 3


@pytest.mark.parametrize("status", [400, 404, 405, 415, 500, 501])
def test_never_retries_other_statuses(api: PetstoreClient, sut: MockSut, status: int) -> None:
    sut.script = [httpx.Response(status), httpx.Response(200)]
    assert api.pet.get_pet_by_id(1).status == status
    assert len(sut.requests) == 1


@pytest.mark.parametrize("cls", CONNECT_ERRORS + READ_ERRORS)
def test_get_retries_connection_and_read_errors(
    api: PetstoreClient, sut: MockSut, cls: type[httpx.TransportError]
) -> None:
    sut.script = [error(cls), httpx.Response(200, json={})]
    assert api.user.logout_user().status == 200
    assert len(sut.requests) == 2


def test_delete_retries_a_read_timeout(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [error(httpx.ReadTimeout), httpx.Response(200, json={})]
    assert api.pet.delete_pet(1).status == 200
    assert [r.method for r in sut.requests] == ["DELETE", "DELETE"]


def test_put_retries_a_read_error(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [error(httpx.ReadError), httpx.Response(200, json={})]
    assert api.user.update_user("qa", {"username": "qa"}).status == 200
    assert len(sut.requests) == 2


@pytest.mark.parametrize("cls", READ_ERRORS)
def test_post_does_not_retry_read_errors(
    api: PetstoreClient, sut: MockSut, cls: type[httpx.TransportError]
) -> None:
    sut.script = [error(cls), httpx.Response(200, json={})]
    with pytest.raises(cls):
        api.store.place_order({"id": 1})
    assert len(sut.requests) == 1


@pytest.mark.parametrize("cls", CONNECT_ERRORS)
def test_post_retries_connection_errors(
    api: PetstoreClient, sut: MockSut, cls: type[httpx.TransportError]
) -> None:
    sut.script = [error(cls), httpx.Response(200, json={})]
    assert api.pet.add_pet({"name": "a", "photoUrls": []}).status == 200
    assert [r.method for r in sut.requests] == ["POST", "POST"]


def test_post_retries_a_503(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(503), httpx.Response(200, json={})]
    assert api.store.place_order({"id": 1}).status == 200
    assert len(sut.requests) == 2


def test_connection_error_is_raised_after_the_last_retry(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [error(httpx.ConnectError)] * 3
    with pytest.raises(httpx.ConnectError):
        api.user.logout_user()
    assert len(sut.requests) == 3


@pytest.mark.parametrize("cls", [httpx.WriteTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol])
def test_other_transport_errors_are_not_retried(
    api: PetstoreClient, sut: MockSut, cls: type[httpx.TransportError]
) -> None:
    sut.script = [error(cls), httpx.Response(200)]
    with pytest.raises(cls):
        api.user.logout_user()
    assert len(sut.requests) == 1


def test_max_retries_comes_from_settings() -> None:
    sut = MockSut()
    sut.script = [httpx.Response(503)] * 3
    settings = UNIT_SETTINGS.model_copy(update={"max_retries": 0})
    with PetstoreClient(settings, transport=httpx.MockTransport(sut)) as api:
        assert api.max_retries == 0
        assert api.settings is settings
        assert api.pet.get_pet_by_id(1).status == 503
    assert len(sut.requests) == 1


def test_max_retries_constructor_override() -> None:
    sut = MockSut()
    sut.script = [httpx.Response(503)] * 3
    with PetstoreClient(UNIT_SETTINGS, max_retries=1, transport=httpx.MockTransport(sut)) as api:
        assert api.pet.get_pet_by_id(1).status == 503
    assert len(sut.requests) == 2
    with pytest.raises(ValueError, match="max_retries"):
        BaseClient(UNIT_SETTINGS, max_retries=-1)


def test_retries_resend_the_same_body(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(503), httpx.Response(200, json={})]
    api.pet.upload_file(1, file=b"payload", additional_metadata="m")
    first, second = sut.requests
    assert first.content == second.content
    assert b"payload" in second.content


def test_each_retry_is_logged_with_a_masked_url(
    api: PetstoreClient, sut: MockSut, caplog: pytest.LogCaptureFixture
) -> None:
    sut.script = [httpx.Response(503), error(httpx.ReadTimeout), httpx.Response(200, json={})]
    with caplog.at_level(logging.INFO, logger="petstore.http"):
        api.user.login_user("qa", "hunter2")
    retries = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(retries) == 2
    assert "after 503 (attempt 2/3, no delay)" in retries[0]
    assert "after ReadTimeout (attempt 3/3, no delay)" in retries[1]
    assert "hunter2" not in caplog.text
    assert "password=***" in caplog.text


def test_no_sleep_in_the_framework() -> None:
    pattern = re.compile(r"\bsleep\s*\(")
    offenders = [str(path) for path in RETRY_SOURCE_FILES if pattern.search(path.read_text(encoding="utf-8"))]
    assert offenders == []


# Coverage callbacks (M2.4 extension point)


def test_callbacks_receive_one_call_record_with_the_final_status(api: PetstoreClient, sut: MockSut) -> None:
    seen: list[CallRecord] = []
    api.response_callbacks.append(seen.append)
    sut.script = [httpx.Response(503), httpx.Response(404, json={})]
    api.pet.get_pet_by_id(123)
    api.user.delete_user("qa")
    assert [(r.method, r.path_template, r.operation_id, r.status) for r in seen] == [
        ("GET", "/pet/{petId}", "getPetById", 404),
        ("DELETE", "/user/{username}", "deleteUser", 200),
    ]
    assert seen[0].path == ("petId",)
    assert seen[1].path == ("username",)


def test_callbacks_are_not_called_when_a_connection_error_is_raised(
    api: PetstoreClient, sut: MockSut
) -> None:
    seen: list[CallRecord] = []
    api.response_callbacks.append(seen.append)
    sut.script = [error(httpx.ConnectError)] * 3
    with pytest.raises(httpx.ConnectError):
        api.store.get_inventory()
    assert seen == []


def test_callbacks_can_be_passed_to_the_constructor(sut: MockSut) -> None:
    seen: list[str] = []
    with PetstoreClient(
        UNIT_SETTINGS,
        transport=httpx.MockTransport(sut),
        response_callbacks=[lambda record: seen.append(record.path_template)],
    ) as api:
        api.store.get_order_by_id(5)
    assert seen == ["/store/order/{orderId}"]


# Result[T]: lazy parsing


def test_result_parse_success(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": 7, "name": "doggie", "photoUrls": [], "status": "sold"})]
    result = api.pet.get_pet_by_id(7)
    assert result.parse() == Pet(id=7, name="doggie", photo_urls=[], status="sold")
    assert result.path_template == "/pet/{petId}"
    assert result.operation_id == "getPetById"
    assert result.headers["content-type"] == "application/json"
    assert isinstance(result.raw, httpx.Response)
    assert "getPetById GET /pet/{petId} -> 200" in repr(result)


def test_result_parse_list(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [
        httpx.Response(200, json=[{"name": "a", "photoUrls": []}, {"name": "b", "photoUrls": ["u"]}])
    ]
    pets = api.pet.find_pets_by_status("available").parse()
    assert [p.name for p in pets] == ["a", "b"]


def test_result_is_lazy_and_parse_failure_raises_validation_error(api: PetstoreClient, sut: MockSut) -> None:
    body = {"id": 7, "name": "doggie", "photoUrls": [], "status": "bogus"}  # DEV-17
    sut.script = [httpx.Response(200, json=body)]
    result = api.pet.get_pet_by_id(7)  # no exception: parsing is lazy
    assert result.json() == body
    with pytest.raises(ValidationError):
        result.parse()


def test_result_parse_rejects_non_json(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, text="<Pet/>", headers={"content-type": "application/xml"})]
    result = api.pet.get_pet_by_id(1, accept="application/xml")
    assert result.text == "<Pet/>"
    with pytest.raises(ValidationError):
        result.parse()


def test_login_result_shows_dev_23(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [
        httpx.Response(200, json={"code": 200, "type": "unknown", "message": "logged in user session:1"})
    ]
    result = api.user.login_user("qa", "pw")
    assert result.json()["message"].startswith("logged in")
    with pytest.raises(ValidationError):
        result.parse()  # spec says string


def test_inventory_parses_to_a_dict(api: PetstoreClient, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"available": 3, "sold": 1})]
    assert api.store.get_inventory().parse() == {"available": 3, "sold": 1}


def test_the_http_layer_is_private(api: PetstoreClient) -> None:
    """F10: tests reach the API only through the operations; ``settings`` is public."""
    assert not hasattr(api, "http")
    assert not hasattr(api, "request")
    assert api.settings.name == "unit"
    for resource in (api.pet, api.store, api.user):
        assert not any(name in {"request", "http"} for name in dir(resource))
    assert "BaseClient" not in client_package.__all__


# Read-only environments (decision C8): the HTTP layer refuses writes before sending


def read_only_client(sut: MockSut) -> PetstoreClient:
    settings = UNIT_SETTINGS.model_copy(update={"name": "public", "read_only": True})
    return PetstoreClient(settings, transport=httpx.MockTransport(sut))


def test_read_only_environment_refuses_every_write_without_sending(sut: MockSut) -> None:
    pet = {"name": "x", "photoUrls": []}
    with read_only_client(sut) as api:
        writes = [
            lambda: api.pet.add_pet(pet),
            lambda: api.pet.update_pet(pet),
            lambda: api.pet.update_pet_with_form(1, name="y"),
            lambda: api.pet.delete_pet(1),
            lambda: api.pet.upload_file(1, file=b"x"),
            lambda: api.store.place_order({"id": 1}),
            lambda: api.store.delete_order(1),
            lambda: api.user.create_user({"username": "u"}),
            lambda: api.user.create_users_with_array_input([]),
            lambda: api.user.create_users_with_list_input([]),
            lambda: api.user.update_user("u", {"username": "u"}),
            lambda: api.user.delete_user("u"),
        ]
        for write in writes:
            with pytest.raises(ReadOnlyEnvironmentError, match="refused: environment 'public' is read_only"):
                write()
    assert sut.requests == []
    assert not issubclass(ReadOnlyEnvironmentError, AssertionError)


def test_read_only_environment_still_sends_reads(sut: MockSut) -> None:
    with read_only_client(sut) as api:
        assert api.pet.get_pet_by_id(1).status == 200
        assert api.store.get_inventory().status == 200
        assert api.user.login_user("u", "p").status == 200  # GET, no state change
        assert api.user.logout_user().status == 200
    assert [request.method for request in sut.requests] == ["GET"] * 4


def test_writes_are_sent_when_not_read_only(api: PetstoreClient, sut: MockSut) -> None:
    assert api.settings.read_only is False
    api.pet.delete_pet(1)
    assert sut.last.method == "DELETE"
