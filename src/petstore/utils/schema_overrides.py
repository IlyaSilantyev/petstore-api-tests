"""G1 overrides for response validation: the one table of responses the spec does not document but the owner
accepted as correct at gate G1 (``docs/known-deviations.md``). Every row cites its DEV-ID.

Lookup order in :func:`petstore.utils.schema.validate_response`:

1. a row in :data:`OVERRIDES` for (method, path template, status);
2. the status documented in the spec (an explicit code; ``default`` documents nothing, DEV-08): its schema,
   or for an error status without a schema, :data:`ERROR_BODY_RULE` (DEV-09);
3. otherwise :class:`petstore.utils.schema.UndocumentedResponse`.

``login_user`` is deliberately absent: it is validated as the spec says (a string), so the server's object
body fails (DEV-23) and its tests are ``known_issue``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class Override:
    """The accepted body for one (method, path template, status)."""

    dev_id: str
    method: str
    path: str
    status: int
    schema_ref: str
    """A JSON pointer into the spec, e.g. ``#/definitions/Pet``."""
    allow_empty: bool = False
    """An empty body is also accepted (DEV-04, DEV-07: the second DELETE answers 404 with no body)."""


PET: Final = "#/definitions/Pet"
API_RESPONSE: Final = "#/definitions/ApiResponse"


@dataclass(frozen=True, slots=True)
class ErrorBodyRule:
    """DEV-09: no documented error response has a schema. A non-empty body must match ``schema_ref``."""

    dev_id: str
    schema_ref: str
    allow_empty: bool
    min_status: int


ERROR_BODY_RULE: Final = ErrorBodyRule(
    dev_id="DEV-09", schema_ref=API_RESPONSE, allow_empty=True, min_status=400
)
"""Applies to a **documented** status >= 400 that has no schema in the spec."""


def _ok_and_not_found(dev_id: str, method: str, path: str) -> tuple[Override, Override]:
    """200 → ApiResponse, and 404 → ApiResponse or an empty body."""
    return (
        Override(dev_id, method, path, 200, API_RESPONSE),
        Override(dev_id, method, path, 404, API_RESPONSE, allow_empty=True),
    )


OVERRIDES: Final[tuple[Override, ...]] = (
    Override("DEV-01", "POST", "/pet", 200, PET),
    Override("DEV-02", "PUT", "/pet", 200, PET),
    *_ok_and_not_found("DEV-03", "POST", "/pet/{petId}"),
    *_ok_and_not_found("DEV-04", "DELETE", "/pet/{petId}"),
    *_ok_and_not_found("DEV-05", "DELETE", "/store/order/{orderId}"),
    *_ok_and_not_found("DEV-06", "PUT", "/user/{username}"),
    *_ok_and_not_found("DEV-07", "DELETE", "/user/{username}"),
    *_ok_and_not_found("DEV-08", "POST", "/user"),
    *_ok_and_not_found("DEV-08", "POST", "/user/createWithArray"),
    *_ok_and_not_found("DEV-08", "POST", "/user/createWithList"),
    *_ok_and_not_found("DEV-08", "GET", "/user/logout"),
)


def find_override(method: str, path: str, status: int) -> Override | None:
    """The override row for (method, path template, status), if any."""
    method = method.upper()
    for row in OVERRIDES:
        if (row.method, row.path, row.status) == (method, path, status):
            return row
    return None
