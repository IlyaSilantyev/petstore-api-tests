"""``CleanupRegistry`` with fake deleters and ``ResourceFactory`` with ``httpx.MockTransport``
(brief M2.3 section 5)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

import allure
import httpx
import pytest
from mock_sut import UNIT_SETTINGS, MockSut

from petstore import errors
from petstore.client import PetstoreClient, Result
from petstore.data import (
    CleanupRegistry,
    CleanupWarning,
    CreateFailed,
    PreconditionFailed,
    ReadOnlyEnvironmentError,
    ResourceFactory,
)
from petstore.data.cleanup import Key, Kind
from petstore.utils.polling import PollTimeoutError
from petstore.utils.schema import SchemaViolation, UndocumentedResponse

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
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:randomly", "-s")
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
    with pytest.raises(CreateFailed, match="expected 200") as caught:
        factory.pet(id=77)
    assert factory.cleanup.resources == [("pet", 77)]
    assert not isinstance(caught.value, AssertionError)  # F5: a precondition, never the known issue


def test_precondition_errors_are_not_assertion_errors() -> None:
    for kind in (PreconditionFailed, CreateFailed, ReadOnlyEnvironmentError):
        assert not issubclass(kind, AssertionError)
        assert issubclass(kind, PreconditionFailed)
    assert issubclass(SchemaViolation, AssertionError)  # still an assertion when a test validates itself
    assert issubclass(UndocumentedResponse, errors.ContractError)  # M3.1b, Q-17
    assert not issubclass(UndocumentedResponse, AssertionError)
    assert ReadOnlyEnvironmentError is errors.ReadOnlyEnvironmentError  # one class for factories and client


def test_create_without_an_id_registers_the_server_id(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": 123, "name": "x", "photoUrls": []})]
    factory.pet(id=None)
    assert factory.cleanup.resources == [("pet", 123)]


def test_factory_validates_the_response(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(200, json={"id": "abc", "name": "x", "photoUrls": []})]
    with pytest.raises(PreconditionFailed, match="factory precondition") as caught:
        factory.pet()
    assert isinstance(caught.value.__cause__, SchemaViolation)
    assert not isinstance(caught.value, AssertionError)


def test_factory_turns_an_undocumented_response_into_a_precondition(
    factory: ResourceFactory, sut: MockSut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M3.1b: ``UndocumentedResponse`` is a ``ContractError`` now; the factories still re-raise it."""
    echo(sut)

    def undocumented(self: Result[Any]) -> Result[Any]:
        raise UndocumentedResponse("POST /pet -> 200 is not documented")

    monkeypatch.setattr(Result, "validate", undocumented)
    with pytest.raises(PreconditionFailed, match="factory precondition") as caught:
        factory.pet()
    assert isinstance(caught.value.__cause__, UndocumentedResponse)
    assert not isinstance(caught.value.__cause__, AssertionError)


def test_user_factory_needs_a_username(factory: ResourceFactory) -> None:
    with pytest.raises(ValueError, match="username"):
        factory.user(username=None)


def test_user_factory_failure_masks_nothing_secret(factory: ResourceFactory, sut: MockSut) -> None:
    sut.script = [httpx.Response(400, json={"code": 400, "message": "bad input", "password": "leak"})]
    with pytest.raises(CreateFailed) as caught:
        factory.user()
    assert "leak" not in str(caught.value)


# Read-after-write polling on `public` (G2 pre-review decision 5)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.now

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def client_for(env: str, sut: MockSut) -> PetstoreClient:
    return PetstoreClient(UNIT_SETTINGS.model_copy(update={"name": env}), transport=httpx.MockTransport(sut))


def lagging_reads(sut: MockSut, misses: int) -> None:
    """Echo creates; the first ``misses`` GETs answer 404 (the resource is not yet visible), then 200."""
    stored: dict[str, Any] = {}
    seen = {"gets": 0}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            if request.url.path.endswith("/user"):
                user = json.loads(request.content)
                stored[f"/api/user/{user['username']}"] = user
                return httpx.Response(200, json={"code": 200, "type": "unknown", "message": "1"})
            body = pet_json(request)
            prefix = "/api/store/order/" if "order" in request.url.path else "/api/pet/"
            stored[f"{prefix}{body['id']}"] = body
            return httpx.Response(200, json=body)
        seen["gets"] += 1
        if seen["gets"] <= misses:
            return httpx.Response(404, json={"code": 1, "type": "error", "message": "not found"})
        return httpx.Response(200, json=stored[request.url.path])

    sut.handler = answer


def test_local_factories_do_not_poll(sut: MockSut, fake: FakeDeleters) -> None:
    lagging_reads(sut, misses=0)
    with client_for("local", sut) as api:
        factory = ResourceFactory(api, fake.registry())
        assert factory.poll_after_create is False
        factory.order()
        factory.user()
    assert [r.method for r in sut.requests] == ["POST", "POST", "POST"]


def test_public_factories_poll_until_each_resource_is_readable(sut: MockSut, fake: FakeDeleters) -> None:
    lagging_reads(sut, misses=2)
    clock = FakeClock()
    with client_for("public", sut) as api:
        factory = ResourceFactory(api, fake.registry(), wait=clock.wait, clock=clock.clock)
        assert factory.poll_after_create is True
        order = factory.order()
        user = factory.user()
    calls = [(r.method, r.url.path) for r in sut.requests]
    pet_path = f"/api/pet/{order.pet_id}"
    assert calls == [
        ("POST", "/api/pet"),
        ("GET", pet_path),
        ("GET", pet_path),
        ("GET", pet_path),  # third GET: 200
        ("POST", "/api/store/order"),
        ("GET", f"/api/store/order/{order.id}"),
        ("POST", "/api/user"),
        ("GET", f"/api/user/{user.username}"),
    ]
    assert clock.waits == [0.2, 0.2]


def test_public_poll_times_out_after_10_seconds(sut: MockSut, fake: FakeDeleters) -> None:
    lagging_reads(sut, misses=10**6)
    clock = FakeClock()
    with client_for("public", sut) as api:
        factory = ResourceFactory(api, fake.registry(), wait=clock.wait, clock=clock.clock)
        with pytest.raises(PreconditionFailed, match="readable after create") as caught:
            factory.pet()
    timeout = caught.value.__cause__
    assert isinstance(timeout, PollTimeoutError)
    assert timeout.elapsed == pytest.approx(10.0)
    assert factory.cleanup.resources  # still registered, so teardown deletes it


def test_public_poll_validates_the_read(sut: MockSut, fake: FakeDeleters) -> None:
    sut.script = [
        httpx.Response(200, json={"id": 5, "name": "x", "photoUrls": []}),
        httpx.Response(200, json={"id": "five", "name": "x", "photoUrls": []}),
    ]
    with client_for("public", sut) as api:
        factory = ResourceFactory(api, fake.registry())
        with pytest.raises(PreconditionFailed) as caught:
            factory.pet(id=5)
    assert isinstance(caught.value.__cause__, SchemaViolation)


def test_explicit_poll_setting_overrides_the_environment(sut: MockSut, fake: FakeDeleters) -> None:
    with client_for("public", sut) as api:
        assert ResourceFactory(api, fake.registry(), poll_after_create=False).poll_after_create is False


# Read-only environments (decision C8) and setup tagging (decision C6)


def test_factories_refuse_to_write_on_a_read_only_environment(sut: MockSut, fake: FakeDeleters) -> None:
    settings = UNIT_SETTINGS.model_copy(update={"name": "public", "read_only": True})
    with PetstoreClient(settings, transport=httpx.MockTransport(sut)) as api:
        factory = ResourceFactory(api, fake.registry())
        for create in (factory.pet, factory.order, factory.user):
            with pytest.raises(ReadOnlyEnvironmentError, match="read_only"):
                create()
    assert sut.requests == []  # no call at all
    assert fake.registry().resources == []


def test_every_factory_call_runs_inside_the_setup_phase(api: PetstoreClient, sut: MockSut) -> None:

    depth = {"now": 0, "calls_inside": 0, "calls_outside": 0}

    @contextmanager
    def phase() -> Iterator[None]:
        depth["now"] += 1
        try:
            yield
        finally:
            depth["now"] -= 1

    def count(request: httpx.Request) -> httpx.Response:
        depth["calls_inside" if depth["now"] else "calls_outside"] += 1
        if request.method == "GET":
            return httpx.Response(200, json={"available": 1})
        if request.url.path.endswith("/user"):
            return httpx.Response(200, json={"code": 200, "type": "unknown", "message": "1"})
        return httpx.Response(200, json=pet_json(request))

    sut.handler = count
    factory = ResourceFactory(api, CleanupRegistry.for_client(api), setup_phase=phase)
    factory.order()  # creates a pet first
    factory.user()
    api.store.get_inventory()  # a test's own call
    assert (depth["calls_inside"], depth["calls_outside"], depth["now"]) == (3, 1, 0)


# F5 in a real run: a broken precondition is not the expected known-issue xfail


def test_known_issue_precondition_failure_is_not_an_xfail(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import httpx
        import pytest
        from petstore.client import PetstoreClient
        from petstore.config import Settings
        from petstore.data import CleanupRegistry, ResourceFactory
        from petstore.utils.known_issues import known_issue

        SETTINGS = Settings(name="unit", base_url="http://sut.test/api", spec_url="x", allow_fuzzing=False)

        def client(status, body):
            transport = httpx.MockTransport(lambda request: httpx.Response(status, json=body))
            return PetstoreClient(SETTINGS, transport=transport)

        @pytest.fixture
        def broken_pet():
            with client(500, {"code": 500, "type": "unknown", "message": "boom"}) as api:
                yield ResourceFactory(api, CleanupRegistry({"pet": lambda key: 200})).pet()

        @known_issue("DEV-15")
        def test_create_fails_in_the_test_body():
            with client(500, {"code": 500, "type": "unknown", "message": "boom"}) as api:
                ResourceFactory(api, CleanupRegistry({"pet": lambda key: 200})).pet()

        @known_issue("DEV-15")
        def test_create_fails_in_a_fixture(broken_pet):
            pass

        @known_issue("DEV-15")
        def test_factory_validation_fails():
            with client(200, {"id": "abc", "name": "x", "photoUrls": []}) as api:
                ResourceFactory(api, CleanupRegistry({"pet": lambda key: 200})).pet()

        @known_issue("DEV-15")
        def test_validate_in_the_test_is_the_expected_xfail():
            with client(200, {"id": "abc", "name": "x", "photoUrls": []}) as api:
                api.pet.update_pet({"id": 1, "name": "x", "photoUrls": []}).validate()
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:randomly", "-rA")
    result.assert_outcomes(failed=2, errors=1, xfailed=1)
    result.stdout.fnmatch_lines(["XFAIL *::test_validate_in_the_test_is_the_expected_xfail - DEV-15*"])
    result.stdout.fnmatch_lines(["ERROR *::test_create_fails_in_a_fixture*"])  # setup error
    result.stdout.fnmatch_lines(["FAILED *::test_create_fails_in_the_test_body*"])
    result.stdout.fnmatch_lines(["FAILED *::test_factory_validation_fails*"])
    result.stdout.fnmatch_lines(["E * petstore.data.factories.CreateFailed: *"])
    result.stdout.fnmatch_lines(["E * petstore.errors.PreconditionFailed: factory precondition*"])
