"""``poll_until``: the only code in the framework that waits (CLAUDE.md rule 1).

Usage::

    pet = poll_until(
        lambda: r.parse() if (r := api.pet.get_pet_by_id(pet_id)).status == 200 else None,
        timeout=5,
        description=f"pet {pet_id} is readable",
    )

The condition is called until it returns something other than ``None`` or ``False``, and that value is
returned. Assertions are never retried (rule 4): an ``AssertionError`` or a
:class:`~petstore.errors.ContractError` (e.g. ``UndocumentedResponse``) raised by the condition propagates at
once, and so does every other exception unless its type is listed in ``ignore``. Waiting goes through the
injectable ``wait`` and ``clock`` functions, so unit tests run instantly with a fake clock.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Final

from pydantic import BaseModel

from petstore.errors import ContractError
from petstore.utils.attachments import attach_text, mask_json, mask_text

Wait = Callable[[float], object]
"""Blocks for the given number of seconds."""
Clock = Callable[[], float]
"""Returns monotonic seconds."""

_NEVER_SET: Final = threading.Event()
"""Never set, so ``wait(seconds)`` blocks for exactly the timeout. Safe to share across threads."""

_MAX_VALUE_CHARS: Final = 500
_NEVER_IGNORED: Final = (AssertionError, ContractError)


def default_wait(seconds: float) -> object:
    """Block for ``seconds`` (``threading.Event().wait``)."""
    return _NEVER_SET.wait(seconds)


class PollTimeoutError(AssertionError):
    """The condition was not met before the timeout. An ``AssertionError``, so it reads as a test failure."""

    def __init__(
        self,
        description: str,
        *,
        attempts: int,
        elapsed: float,
        last_value: object,
        last_error: BaseException | None,
    ) -> None:
        self.description = description
        self.attempts = attempts
        self.elapsed = elapsed
        self.last_value = last_value
        self.last_error = last_error
        detail = f"last value: {describe(last_value)}"
        if last_error is not None:
            detail += f"; last ignored error: {type(last_error).__name__}: {mask_text(str(last_error))}"
        super().__init__(
            f"timed out waiting for {description} ({attempts} attempts, {elapsed:.2f}s); {detail}"
        )


def poll_until[T](
    condition: Callable[[], T | None],
    *,
    timeout: float = 10,
    interval: float = 0.2,
    description: str,
    ignore: tuple[type[Exception], ...] = (),
    wait: Wait = default_wait,
    clock: Clock = time.monotonic,
) -> T:
    """Call ``condition`` until it returns a value that is not ``None`` or ``False``; return that value.

    - ``timeout``: seconds before :class:`PollTimeoutError` (``0`` = exactly one attempt).
    - ``interval``: seconds between attempts; the last wait is shortened so the timeout is not overshot.
    - ``description``: what is awaited, for the error message and the Allure attachment.
    - ``ignore``: exception types treated like a ``None`` result (e.g. ``httpx.ReadTimeout``). Must not
      include ``AssertionError``, :class:`~petstore.errors.ContractError` or a subclass; neither is ever
      caught, even via ``Exception`` (an undocumented response is a rule-6 failure, not a transient one).

    Every poll is attached to Allure with its description, attempts, elapsed time and outcome.
    """
    if timeout < 0:
        raise ValueError("timeout must be >= 0")
    if interval <= 0:
        raise ValueError("interval must be > 0")
    if any(issubclass(kind, _NEVER_IGNORED) for kind in ignore):
        raise ValueError("poll_until never ignores AssertionError or ContractError (CLAUDE.md rule 4)")

    started = clock()
    attempts = 0
    last_value: object = None
    last_error: Exception | None = None
    outcome = "raised"
    try:
        while True:
            attempts += 1
            try:
                value = condition()
            except _NEVER_IGNORED:
                raise
            except ignore as error:
                value, last_error = None, error
            else:
                last_error = None
            last_value = value
            if value is not None and value is not False:
                outcome = "met"
                return value
            elapsed = clock() - started
            if elapsed >= timeout:
                outcome = "timed out"
                raise PollTimeoutError(
                    description,
                    attempts=attempts,
                    elapsed=elapsed,
                    last_value=last_value,
                    last_error=last_error,
                )
            wait(min(interval, timeout - elapsed))
    finally:
        _attach(description, outcome, attempts, clock() - started, timeout, last_value, last_error)


def describe(value: object) -> str:
    """A short, masked rendering of ``value`` for messages and attachments."""
    text = repr(mask_json(value.model_dump(mode="json"))) if isinstance(value, BaseModel) else repr(value)
    text = mask_text(text)
    return text if len(text) <= _MAX_VALUE_CHARS else text[:_MAX_VALUE_CHARS] + "..."


def _attach(
    description: str,
    outcome: str,
    attempts: int,
    elapsed: float,
    timeout: float,
    last_value: object,
    last_error: BaseException | None,
) -> None:
    lines = [
        f"description: {description}",
        f"outcome: {outcome}",
        f"attempts: {attempts}",
        f"elapsed: {elapsed:.3f}s (timeout {timeout}s)",
        f"last value: {describe(last_value)}",
    ]
    if last_error is not None:
        lines.append(f"last ignored error: {type(last_error).__name__}: {mask_text(str(last_error))}")
    attach_text("\n".join(lines), f"poll: {description} -> {outcome}")
