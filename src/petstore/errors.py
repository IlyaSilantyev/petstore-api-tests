"""Framework errors shared by the client, the data layer and response validation. None is an
``AssertionError`` (G2 F5, M3.1b Q-17): inside a ``known_issue`` test (``xfail(raises=AssertionError)``) they
fail or error the test instead of counting as the expected deviation."""

from __future__ import annotations


class PreconditionFailed(Exception):
    """Precondition not met: a factory could not provide its resource, or a write was refused."""


class ReadOnlyEnvironmentError(PreconditionFailed):
    """A write was attempted on an environment with ``read_only: true`` (``public``, decision C8).

    Raised by the factories and, as the last line, by the HTTP layer before any non-GET/HEAD/OPTIONS request
    is sent."""


class ContractError(Exception):
    """The server answered something the contract (the spec plus the G1 overrides) does not cover, e.g. a
    status that is neither documented nor overridden (:class:`petstore.utils.schema.UndocumentedResponse`).

    Deliberately **not** an ``AssertionError`` (M3.1b, Q-17): such a response is new behaviour, not the
    documented deviation, so a ``known_issue`` test that meets it is reported as **failed**, not xfailed.
    Outside known-issue tests it fails the test just as an assertion does. ``poll_until`` never ignores it.
    """
