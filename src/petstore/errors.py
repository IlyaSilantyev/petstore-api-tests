"""Framework errors shared by the client and the data layer. None is an ``AssertionError`` (G2 F5): inside a
``known_issue`` test (``xfail(raises=AssertionError)``) they fail or error the test instead of counting as the
expected deviation."""

from __future__ import annotations


class PreconditionFailed(Exception):
    """Precondition not met: a factory could not provide its resource, or a write was refused."""


class ReadOnlyEnvironmentError(PreconditionFailed):
    """A write was attempted on an environment with ``read_only: true`` (``public``, decision C8).

    Raised by the factories and, as the last line, by the HTTP layer before any non-GET/HEAD/OPTIONS request
    is sent."""
