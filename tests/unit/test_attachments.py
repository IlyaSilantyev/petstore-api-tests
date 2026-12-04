"""Masked Allure attachments (brief M2.2 section 2): headers, query and body secrets become ``***``."""

from __future__ import annotations

import json
from typing import Any

import allure
import httpx
import pytest
from mock_sut import MockSut

from petstore.client import PetstoreClient
from petstore.models import User
from petstore.utils.attachments import MASK, mask_body, mask_headers, mask_json, mask_text, mask_url

pytestmark = pytest.mark.unit

Attached = list[tuple[str, str]]


@pytest.fixture
def attached(monkeypatch: pytest.MonkeyPatch) -> Attached:
    calls: Attached = []

    def fake_attach(body: str, name: str | None = None, **_: Any) -> None:
        calls.append((name or "", body))

    monkeypatch.setattr(allure, "attach", fake_attach)
    return calls


def test_mask_headers() -> None:
    masked = dict(mask_headers([("api_key", "special-key"), ("Authorization", "Bearer t"), ("Accept", "x")]))
    assert masked == {"api_key": MASK, "Authorization": MASK, "Accept": "x"}


def test_mask_url() -> None:
    url = httpx.URL("http://sut.test/api/user/login", params=[("username", "qa"), ("password", "p w&x")])
    assert mask_url(url) == "http://sut.test/api/user/login?username=qa&password=***"
    assert mask_url(httpx.URL("http://sut.test/api/pet/1")) == "http://sut.test/api/pet/1"


def test_mask_json_at_any_depth() -> None:
    value = [{"username": "a", "password": "x", "nested": {"Password": "y"}}, 3]
    assert mask_json(value) == [{"username": "a", "password": MASK, "nested": {"Password": MASK}}, 3]


@pytest.mark.parametrize(
    ("content", "content_type", "secret"),
    [
        (b'{"username": "qa", "password": "s3cret"}', "application/json", "s3cret"),
        (b'[{"password": "s3cret"}]', "application/json; charset=utf-8", "s3cret"),
        (b"username=qa&password=s3cret", "application/x-www-form-urlencoded", "s3cret"),
        (b'{"password": "s3cret", "broken": [', "application/json", "s3cret"),
        (b'{"password": 12345, "x": 1', "text/plain", "12345"),
        (b"username=qa&password=s3cret", "text/plain", "s3cret"),
        (b"<User><username>qa</username><password>s3cret</password></User>", "application/xml", "s3cret"),
        (b"<User><password>s3cret</password></User>", "text/xml; charset=utf-8", "s3cret"),
    ],
)
def test_mask_body(content: bytes, content_type: str, secret: str) -> None:
    rendered = mask_body(content, content_type)
    assert secret not in rendered
    assert MASK in rendered


def test_mask_body_summarises_multipart_and_empty() -> None:
    assert mask_body(b"\x00\x01", "multipart/form-data; boundary=x") == "(multipart/form-data body, 2 bytes)"
    assert mask_body(b"", None) == "(empty body)"


def test_one_masked_attachment_per_exchange(api: PetstoreClient, sut: MockSut, attached: Attached) -> None:
    sut.script = [httpx.Response(200, json={"id": 1, "username": "qa", "password": "from-server"})]
    api.user.get_user_by_name("qa", api_key="special-key")
    api.user.create_user(User(username="qa", password="s3cret"))
    api.user.login_user("qa", "hunter2")
    assert [name for name, _ in attached] == [
        "GET /user/{username} -> 200",
        "POST /user -> 200",
        "GET /user/login -> 200",
    ]
    text = "\n".join(body for _, body in attached)
    for secret in ("special-key", "from-server", "s3cret", "hunter2"):
        assert secret not in text
    first = attached[0][1]
    assert first.startswith("GET http://sut.test/api/user/qa  (attempt 1/3)")
    assert "api_key: ***" in first
    assert "<- 200 OK" in first
    assert " ms)" in first
    assert json.dumps({"id": 1, "username": "qa", "password": MASK}, indent=2) in first
    assert "password=***" in attached[2][1]


def test_retries_and_errors_are_attached(api: PetstoreClient, sut: MockSut, attached: Attached) -> None:
    request = httpx.Request("GET", "http://sut.test/")
    sut.script = [httpx.Response(502), httpx.ConnectError("refused", request=request), httpx.Response(200)]
    api.store.get_inventory()
    assert [name for name, _ in attached] == [
        "GET /store/inventory -> 502",
        "GET /store/inventory -> ConnectError (attempt 2/3)",
        "GET /store/inventory -> 200 (attempt 3/3)",
    ]
    assert "<- ConnectError: refused" in attached[1][1]


def test_attach_is_a_no_op_outside_allure(api: PetstoreClient) -> None:
    assert api.user.logout_user().status == 200


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("User(id=1, password='s3cret', phone='1')", "User(id=1, password='***', phone='1')"),
        ('{"password": "s3cret", "a": 1}', '{"password": \'***\', "a": 1}'),
        ("{'password': 's3cret'}", "{'password': '***'}"),
        ("username=u&password=s3cret&x=1", "username=u&password='***'&x=1"),
        ("<User><password>s3cret</password></User>", "<User><password>***</password></User>"),
        ("<a><PASSWORD x='1'>s\n3</PASSWORD></a>", "<a><PASSWORD x='1'>***</PASSWORD></a>"),
        ("no secrets here", "no secrets here"),
    ],
)
def test_mask_text_masks_passwords_in_free_text(text: str, expected: str) -> None:
    assert mask_text(text) == expected
