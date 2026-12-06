"""``poll_until`` (brief M2.3 section 2) with a fake clock: no real waiting."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import allure
import httpx
import pytest

from petstore.errors import ContractError
from petstore.models import User
from petstore.utils.polling import PollTimeoutError, default_wait, describe, poll_until
from petstore.utils.schema import UndocumentedResponse

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


class FakeClock:
    """``clock()`` returns fake time; ``wait(s)`` advances it and records the wait."""

    def __init__(self) -> None:
        self.now = 100.0
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.now

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture
def fake() -> FakeClock:
    return FakeClock()


def sequence(*values: Any) -> Callable[[], Any]:
    items: Iterator[Any] = iter(values)

    def condition() -> Any:
        value = next(items)
        if isinstance(value, BaseException):
            raise value
        return value

    return condition


def poll(fake: FakeClock, condition: Callable[[], Any], **kwargs: Any) -> Any:
    kwargs.setdefault("description", "thing")
    return poll_until(condition, wait=fake.wait, clock=fake.clock, **kwargs)


def test_returns_the_first_value_that_is_not_none_or_false(fake: FakeClock) -> None:
    assert poll(fake, sequence(None, False, {"id": 1}), interval=0.5) == {"id": 1}
    assert fake.waits == [0.5, 0.5]


@pytest.mark.parametrize("value", [0, "", [], True, "ok"])
def test_falsy_values_other_than_none_and_false_count_as_met(fake: FakeClock, value: object) -> None:
    assert poll(fake, sequence(value)) == value
    assert fake.waits == []


def test_times_out_with_description_attempts_elapsed_and_last_value(fake: FakeClock) -> None:
    with pytest.raises(PollTimeoutError) as caught:
        poll(fake, lambda: None, timeout=1, interval=0.3, description="pet 7 is readable")
    error = caught.value
    assert error.attempts == 5  # t = 0, 0.3, 0.6, 0.9, 1.0
    assert error.elapsed == pytest.approx(1.0)
    assert error.last_value is None
    assert fake.waits == pytest.approx([0.3, 0.3, 0.3, 0.1])  # the last wait never overshoots
    assert "pet 7 is readable" in str(error)
    assert "5 attempts" in str(error)
    assert isinstance(error, AssertionError)


def test_timeout_zero_tries_exactly_once(fake: FakeClock) -> None:
    with pytest.raises(PollTimeoutError) as caught:
        poll(fake, lambda: False, timeout=0)
    assert caught.value.attempts == 1
    assert caught.value.last_value is False
    assert fake.waits == []


def test_assertion_error_propagates_immediately(fake: FakeClock) -> None:
    calls = []

    def condition() -> None:
        calls.append(1)
        raise AssertionError("status was 500")

    with pytest.raises(AssertionError, match="status was 500"):
        poll(fake, condition, ignore=(Exception,))
    assert calls == [1]
    assert fake.waits == []


def test_unlisted_exceptions_propagate_immediately(fake: FakeClock) -> None:
    with pytest.raises(KeyError):
        poll(fake, sequence(None, KeyError("x"), 1), ignore=(httpx.ReadTimeout,))
    assert len(fake.waits) == 1


def test_ignored_exceptions_are_retried_and_reported_on_timeout(fake: FakeClock) -> None:
    timeout = httpx.ReadTimeout("slow")
    assert poll(fake, sequence(timeout, None, 3), ignore=(httpx.ReadTimeout,)) == 3
    with pytest.raises(PollTimeoutError) as caught:
        poll(fake, sequence(None, timeout), timeout=0.2, interval=0.2, ignore=(httpx.TransportError,))
    assert caught.value.last_error is timeout
    assert "ReadTimeout: slow" in str(caught.value)


def test_undocumented_response_propagates_immediately(fake: FakeClock) -> None:
    """M3.1b: an ``UndocumentedResponse`` is no longer an ``AssertionError`` but is still never retried."""
    with pytest.raises(UndocumentedResponse, match="new status"):
        poll(fake, sequence(UndocumentedResponse("new status"), 1), ignore=(Exception,))
    assert fake.waits == []


@pytest.mark.parametrize("kind", [AssertionError, PollTimeoutError, ContractError, UndocumentedResponse])
def test_ignoring_assertion_or_contract_errors_is_refused(fake: FakeClock, kind: type[Exception]) -> None:
    with pytest.raises(ValueError, match="rule 4"):
        poll(fake, lambda: 1, ignore=(kind,))


@pytest.mark.parametrize(("timeout", "interval"), [(-1, 0.2), (1, 0), (1, -0.1)])
def test_invalid_timing_is_refused(fake: FakeClock, timeout: float, interval: float) -> None:
    with pytest.raises(ValueError, match="must be"):
        poll(fake, lambda: 1, timeout=timeout, interval=interval)


def test_every_poll_is_attached(fake: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
    attached: list[tuple[str, str]] = []
    monkeypatch.setattr(allure, "attach", lambda body, name=None, **_: attached.append((name or "", body)))
    poll(fake, sequence(None, 5), description="ready")
    with pytest.raises(PollTimeoutError):
        poll(fake, lambda: None, timeout=0, description="never")
    with pytest.raises(AssertionError):
        poll(fake, sequence(AssertionError("no")), description="asserts")
    assert [name for name, _ in attached] == [
        "poll: ready -> met",
        "poll: never -> timed out",
        "poll: asserts -> raised",
    ]
    assert "attempts: 2" in attached[0][1]
    assert "elapsed: 0.200s" in attached[0][1]


def test_last_value_is_masked(fake: FakeClock) -> None:
    user = User(username="qa", password="s3cret")
    assert "s3cret" not in describe(user)
    assert "s3cret" not in describe({"password": "s3cret"})
    with pytest.raises(PollTimeoutError) as caught:
        poll(fake, lambda: [user][:0] or None, timeout=0)
    assert "s3cret" not in str(caught.value)


def test_default_wait_returns_after_the_timeout() -> None:
    assert default_wait(0) is False  # the event is never set


def test_defaults_are_real_time_and_event_wait() -> None:
    assert poll_until(lambda: 1, description="instant") == 1


# Rule 1: no sleep anywhere in the framework (extends M2.2's check to utils/ and data/ explicitly)

_SLEEP = re.compile(r"\b" + "sleep" + r"\s*\(")


def test_no_sleep_in_src_or_test_helpers() -> None:
    files = sorted((ROOT / "src" / "petstore").rglob("*.py")) + sorted((ROOT / "tests").rglob("*.py"))
    scanned_dirs = {path.parent.name for path in files}
    assert {"utils", "data", "client"} <= scanned_dirs
    offenders = [str(path) for path in files if _SLEEP.search(path.read_text(encoding="utf-8"))]
    assert offenders == []
