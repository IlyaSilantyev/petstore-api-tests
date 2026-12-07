"""Run ID, resource IDs and usernames that are unique to each run (CLAUDE.md rule 5).

- :func:`run_id`: one short value per test session, the same on every xdist worker.
- :func:`new_id`: a random positive int64 from :mod:`secrets` (never from a seeded Faker).
- :func:`new_username`: ``qa_<RUN_ID>_<uuid8>``.
"""

from __future__ import annotations

import functools
import hashlib
import os
import re
import secrets
import uuid
from typing import Final

from petstore.data.constants import K

RUN_ID_ENV: Final = "RUN_ID"
"""Set by CI (any value matching :data:`RUN_ID_PATTERN`, case-insensitive)."""
XDIST_UID_ENV: Final = "PYTEST_XDIST_TESTRUNUID"
"""Set by pytest-xdist on every worker to the controller's ``testrun_uid`` (the same value on all workers)."""
RUN_ID_PATTERN: Final = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
"""Lowercase letters, digits and ``-``, 1..32 characters: safe in a username and in a URL path."""


class InvalidRunIdError(ValueError):
    """``RUN_ID`` is set to a value that is not safe in a username."""


@functools.cache
def _process_run_id() -> str:
    return secrets.token_hex(4)


def run_id() -> str:
    """The run ID: 8 lowercase hex characters unless CI sets ``RUN_ID``.

    Resolution order:

    1. ``RUN_ID`` (lowercased; must match :data:`RUN_ID_PATTERN`, else :class:`InvalidRunIdError`);
    2. the xdist ``testrun_uid`` (``PYTEST_XDIST_TESTRUNUID``), hashed to 8 hex characters, so every worker of
       one session gets the same value;
    3. a random value generated once per process (a run without xdist is one process).
    """
    explicit = os.environ.get(RUN_ID_ENV, "").strip().lower()
    if explicit:
        if not RUN_ID_PATTERN.fullmatch(explicit):
            raise InvalidRunIdError(
                f"RUN_ID={explicit!r} must be 1-32 characters of [a-z0-9-] starting with a letter or digit"
            )
        return explicit
    shared = os.environ.get(XDIST_UID_ENV, "")
    if shared:
        return hashlib.sha256(shared.encode("utf-8")).hexdigest()[:8]
    return _process_run_id()


def new_id() -> int:
    """A random positive int64 in ``1 .. 2**63 - 1`` (cryptographic RNG, independent of any seed)."""
    return secrets.randbelow(K.INT64_MAX) + 1


def new_username() -> str:
    """A unique username ``qa_<RUN_ID>_<uuid8>``, e.g. ``qa_3f9a1c2e_7b0d4e91``."""
    return f"qa_{run_id()}_{uuid.uuid4().hex[:8]}"
