"""The fuzzing guard (CLAUDE.md rule 2, G2 F18): Schemathesis runs against ``local`` only.

Two independent locks:

- :func:`skip_contract` (collection): every ``contract`` item is skipped unless ``settings.allow_fuzzing``
  is true; it is false on ``public``. Nothing is sent, the spec is read from the pinned file.
- :func:`ensure_fuzzing_target` (collection and again before the first request): refuses, whatever the
  config says, when the base URL's host is the public Petstore (``petstore.swagger.io`` or a subdomain).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final
from urllib.parse import urlsplit

import pytest

from petstore.config import Settings

CONTRACT_MARKER: Final = "contract"
PUBLIC_HOSTS: Final = frozenset({"petstore.swagger.io"})
"""Hosts that are never fuzzed, whatever ``allow_fuzzing`` says (subdomains included)."""


class FuzzingRefused(Exception):
    """The contract stage was pointed at a host it must never fuzz (CLAUDE.md rule 2).

    Never an ``AssertionError``, so no ``xfail`` can absorb it. At collection ``tests/contract/conftest.py``
    turns it into a ``pytest.UsageError`` (the session stops before any request); raised from the fixture or
    before a request, it errors the test.
    """


def is_public_host(base_url: str) -> bool:
    """Whether ``base_url`` points at a public Petstore host (case-insensitive, subdomains included)."""
    host = (urlsplit(base_url).hostname or "").lower().rstrip(".")
    return any(host == public or host.endswith(f".{public}") for public in PUBLIC_HOSTS)


def ensure_fuzzing_target(settings: Settings) -> None:
    """Raise :class:`FuzzingRefused` when ``settings.base_url`` is a public host, even with
    ``allow_fuzzing: true`` (e.g. ``PETSTORE_BASE_URL`` pointed at the public site by mistake)."""
    if is_public_host(settings.base_url):
        raise FuzzingRefused(
            f"refusing to fuzz {settings.base_url} (environment {settings.name!r}): Schemathesis runs "
            "against the local container only (CLAUDE.md rule 2)"
        )


def skip_contract(items: Iterable[pytest.Item], settings: Settings) -> int:
    """Skip every ``contract`` item when ``settings.allow_fuzzing`` is false; return how many were skipped."""
    if settings.allow_fuzzing:
        return 0
    reason = f"contract: no fuzzing on environment {settings.name!r} (allow_fuzzing: false, rule 2)"
    marker = pytest.mark.skip(reason=reason)
    skipped = 0
    for item in items:
        if item.get_closest_marker(CONTRACT_MARKER) is not None:
            item.add_marker(marker)
            skipped += 1
    return skipped
