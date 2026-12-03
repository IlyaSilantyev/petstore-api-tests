"""``CleanupRegistry`` with fake deleters and ``ResourceFactory`` with ``httpx.MockTransport``
(brief M2.3 section 5)."""

from __future__ import annotations

import json
from typing import Any, cast

import allure
import httpx
import pytest
from mock_sut import MockSut

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, CleanupWarning, CreateFailed, ResourceFactory
from petstore.data.cleanup import Key, Kind
from petstore.utils.schema import SchemaViolation

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]


class FakeDeleters:
    """Records deletes; answers from ``outcomes[(kind, key)]`` (a status or an exception), default 200."""

    def __init__(self) -> None:
        self.calls: list[tuple[Kind, Key]] = []
        self.outcomes: dict[tuple[Kind, Key], int | Exception] = {}

    def registry(self) -> CleanupRegistry:
        return CleanupRegistry({kind: self._deleter(kind) for kind in ("pet", "order", "user")})

    def _deleter(self, kind: Kind) -> Any:
        def delete(key: Key) -> int:
            self.calls.append((kind, key))
            outcome = self.outcomes.get((kind, key), 200)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return delete


@pytest.fixture
def fake() -> FakeDeleters:
    return FakeDeleters()


# CleanupRegistry


def test_deletes_in_reverse_order_across_kinds(fake: FakeDeleters) -> None:
    registry = fake.registry()
    registry.register_pet(1)
    registry.register_order(2)
    registry.register_user("qa_u")
    registry.register_pet(3)
    assert registry.cleanup() == []
    assert fake.calls == [("pet", 3), ("user", "qa_u"), ("order", 2), ("pet", 1)]
    assert registry.resources == []


def test_registering_twice_deletes_once(fake: FakeDeleters) -> None:
    registry = fake.registry()
    registry.register_pet(1)
    registry.register_pet(1)
    registry.cleanup()
    assert fake.calls == [("pet", 1)]


def test_404_counts_as_already_gone(fake: FakeDeleters) -> None:
    fake.outcomes[("pet", 1)] = 404
    registry = fake.registry()
    registry.register_pet(1)
    assert registry.cleanup() == []


def test_failures_are_collected_and_the_rest_still_run(fake: FakeDeleters) -> None:
    fake.outcomes[("pet", 1)] = 500
    fake.outcomes[("user", "qa_u")] = httpx.ConnectError("down")
    registry = fake.registry()
    registry.register_pet(1)
    registry.register_user("qa_u")
    registry.register_order(9)
    failures = registry.cleanup()
    assert fake.calls == [("order", 9), ("user", "qa_u"), ("pet", 1)]
    assert [str(f) for f in failures] == ["user 'qa_u': ConnectError: down", "pet 1: DELETE returned 500"]


def test_close_reports_once_as_warning_and_attachment(
    fake: FakeDeleters, monkeypatch: pytest.MonkeyPatch
) -> None:
    attached: list[str] = []
    monkeypatch.setattr(allure, "attach", lambda body, name=None, **_: attached.append(name or ""))
    fake.outcomes[("pet", 1)] = 500
    fake.outcomes[("pet", 2)] = 503
    registry = fake.registry()
    registry.register_pet(1)
    registry.register_pet(2)
    with pytest.warns(CleanupWarning, match="2 resource") as record:
        registry.close()
    assert len(record) == 1
    assert attached == ["cleanup: 2 resource(s) not deleted"]


def test_close_without_failures_is_silent(fake: FakeDeleters, recwarn: pytest.WarningsRecorder) -> None:
    registry = fake.registry()
    registry.register_pet(1)
    assert registry.close() == []
    assert len(recwarn) == 0


def test_unknown_kind_is_rejected(fake: FakeDeleters) -> None:
    with pytest.raises(ValueError, match="no deleter"):
        fake.registry().register(cast(Kind, "tag"), 1)  # deliberately wrong kind


def test_for_client_deletes_through_the_api(api: PetstoreClient, sut: MockSut) -> None:
    registry = CleanupRegistry.for_client(api)
    registry.register_pet(1)
    registry.register_order(2)
    registry.register_user("qa x/y")
    sut.script = [httpx.Response(200, json={}), httpx.Response(404), httpx.Response(200, json={})]
    assert registry.cleanup() == []
    assert [(r.method, r.url.raw_path.decode()) for r in sut.requests] == [
        ("DELETE", "/api/user/qa%20x%2Fy"),
        ("DELETE", "/api/store/order/2"),
        ("DELETE", "/api/pet/1"),
    ]


# Fixture teardown: cleanup runs on failure and never hides the test result


def test_cleanup_fixture_runs_when_the_test_fails(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(
        """
        import pytest
        from petstore.data import CleanupRegistry

        DELETED = []

        @pytest.fixture
        def cleanup():
            def broken(key):
                raise RuntimeError("delete failed")
            registry = CleanupRegistry({"pet": lambda key: DELETED.append(key) or 200, "order": broken,
                                        "user": lambda key: 200})
            yield registry
            registry.close()

        def pytest_sessionfinish(session):
            print("DELETED", DELETED)
        """
    )
    pytester.makepyfile(
        """
        def test_fails(cleanup):
            cleanup.register_pet(7)
            cleanup.register_order(8)
            assert False, "the real failure"

        def test_passes(cleanup):
            cleanup.register_pet(9)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist", "-s")
    result.assert_outcomes(failed=1, passed=1, warnings=1)
    result.stdout.fnmatch_lines(["*DELETED [[]7, 9[]]*"])  # pet 7 deleted although its test failed
    result.stdout.fnmatch_lines(["*AssertionError: the real failure*"])
    result.stdout.fnmatch_lines(["*CleanupWarning: cleanup left 1 resource(s):*", "*order 8: RuntimeError*"])


# ResourceFactory with MockTransport


def pet_json(request: httpx.Request) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(request.content)
    return {**body, "tags": body.get("tags", [])}


@pytest.fixture
def factory(api: PetstoreClient, fake: FakeDeleters) -> ResourceFactory:
    return ResourceFactory(api, fake.registry())


def echo(sut: MockSut) -> None:
    """Answer creates like the server: echo the Pet/Order, ApiResponse for users."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/user"):
            return httpx.Response(200, json={"code": 200, "type": "unknown", "message": "1"})
        return httpx.Response(200, json=pet_json(request))

    sut.handler = answer


def test_pet_factory_creates_validates_registers_and_returns_the_response(
    factory: ResourceFactory, sut: MockSut, fake: FakeDeleters
) -> None:
    echo(sut)
    pet = factory.pet(name="rex")
    assert pet.name == "rex"
    assert pet.tags  # parsed from the response
    sent = json.loads(sut.requests[0].content)
    assert sent["id"] == pet.id
    assert factory.cleanup.resources == [("pet", pet.id)]


def test_order_factory_creates_a_pet_when_no_pet_id_is_given(factory: ResourceFactory, sut: MockSut) -> None:
    echo(sut)
    order = factory.order()
    assert [r.url.path for r in sut.requests] == ["/api/pet", "/api/store/order"]
    kinds = [kind for kind, _ in factory.cleanup.resources]
    assert kinds == ["pet", "order"]  # the order is deleted before its pet
    assert order.pet_id == json.loads(sut.requests[0].content)["id"]


def test_order_factory_uses_the_given_pet(factory: ResourceFactory, sut: MockSut) -> None:
    echo(sut)
    assert factory.order(pet_id=5, quantity=2).pet_id == 5
    assert len(sut.requests) == 1


def test_user_factory_returns_the_model_sent(factory: ResourceFactory, sut: MockSut) -> None:
    echo(sut)
    user = factory.user(first_name="Ann")
    assert json.loads(sut.requests[0].content)["username"] == user.username
    assert factory.cleanup.resources == [("user", user.username)]


def test_resource_is_registered_before_a_failing_create(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(500, json={"code": 500, "type": "unknown", "message": "boom"})]
    with pytest.raises(CreateFailed, match="expected 200"):
        factory.pet(id=77)
    assert factory.cleanup.resources == [("pet", 77)]


def test_create_without_an_id_registers_the_server_id(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": 123, "name": "x", "photoUrls": []})]
    factory.pet(id=None)
    assert factory.cleanup.resources == [("pet", 123)]


def test_factory_validates_the_response(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": "abc", "name": "x", "photoUrls": []})]
    with pytest.raises(SchemaViolation):
        factory.pet()


def test_user_factory_needs_a_username(factory: ResourceFactory) -> None:
    with pytest.raises(ValueError, match="username"):
        factory.user(username=None)


def test_user_factory_failure_masks_nothing_secret(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(400, json={"code": 400, "message": "bad input", "password": "leak"})]
    with pytest.raises(CreateFailed) as caught:
        factory.user()
    assert "leak" not in str(caught.value)
