"""G1 overrides for response validation: the one table of responses the spec does not document but the owner
accepted as correct (gate G1, the G2 pre-review and G2 item F2, ``docs/known-deviations.md``). Every row cites
its DEV-ID; rows added from observed behaviour also cite their evidence file (``docs/evidence/M1.4/`` by bare
name, later steps as ``M2.6/<file>``).

Lookup order in :func:`petstore.utils.schema.validate_response`:

1. a row in :data:`OVERRIDES` for (method, path template, status);
2. the status documented in the spec (an explicit code; ``default`` documents nothing, DEV-08): its schema, or
   for a 4xx without a schema, ``ApiResponse``;
3. otherwise :class:`petstore.utils.schema.UndocumentedResponse`.

:data:`ERROR_BODY_RULE` (DEV-09) applies to **every** 4xx, from a row or from the spec: an empty body is
accepted, and a non-empty body must match ``ApiResponse``. A 500 is never overridden: it stays a failure
(DEV-16 tests are ``known_issue``).

``login_user`` is deliberately absent: it is validated as the spec says (a string), so the server's object
body fails (DEV-23) and its tests are ``known_issue``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

PET: Final = "#/definitions/Pet"
API_RESPONSE: Final = "#/definitions/ApiResponse"


@dataclass(frozen=True, slots=True)
class ErrorBodyRule:
    """DEV-09: the server's error bodies are inconsistent (an object, or empty after a second DELETE)."""

    dev_id: str
    schema_ref: str
    min_status: int
    max_status: int

    def applies_to(self, status: int) -> bool:
        """Whether ``status`` is an error status covered by this rule."""
        return self.min_status <= status <= self.max_status


ERROR_BODY_RULE: Final = ErrorBodyRule(
    dev_id="DEV-09", schema_ref=API_RESPONSE, min_status=400, max_status=499
)
"""Every 4xx: an empty body is accepted; a non-empty body must match ``ApiResponse``."""


@dataclass(frozen=True, slots=True)
class Override:
    """The accepted body for one (method, path template, status)."""

    dev_id: str
    method: str
    path: str
    status: int
    schema_ref: str
    """A JSON pointer into the spec, e.g. ``#/definitions/Pet``."""
    evidence: str = ""
    """The evidence file for a row added from observed behaviour (empty for G1 spec-defect rows)."""

    @property
    def allow_empty(self) -> bool:
        """An empty body is accepted on every 4xx (:data:`ERROR_BODY_RULE`), never on a success."""
        return ERROR_BODY_RULE.applies_to(self.status)

    def __post_init__(self) -> None:
        if self.status >= 500:
            raise ValueError(f"{self.dev_id}: a {self.status} is never an override; 5xx stay failures")
        if ERROR_BODY_RULE.applies_to(self.status) and self.schema_ref != ERROR_BODY_RULE.schema_ref:
            raise ValueError(f"{self.dev_id}: a 4xx override must use {ERROR_BODY_RULE.schema_ref}")


def _ok(dev_id: str, method: str, path: str, schema_ref: str = API_RESPONSE) -> Override:
    """200 → ``schema_ref`` (``ApiResponse`` unless given)."""
    return Override(dev_id, method, path, 200, schema_ref)


def _error(dev_id: str, method: str, path: str, status: int, evidence: str = "") -> Override:
    """A 4xx → ``ApiResponse`` or an empty body (:data:`ERROR_BODY_RULE`)."""
    return Override(dev_id, method, path, status, API_RESPONSE, evidence)


_M26_415: Final = "M2.6/415-text-plain-local.txt"
_M26_DEV28: Final = "M2.6/DEV-28-createWith-malformed-local.txt"
_M26_XML: Final = "M2.6/xml-responses-local.txt"
_M45_UPLOAD: Final = "M4.5/uploadImage-zero-parts-local.txt"

OVERRIDES: Final[tuple[Override, ...]] = (
    # Success responses the spec does not document (G1).
    _ok("DEV-01", "POST", "/pet", PET),
    _ok("DEV-02", "PUT", "/pet", PET),
    _ok("DEV-03", "POST", "/pet/{petId}"),
    _ok("DEV-04", "DELETE", "/pet/{petId}"),
    _ok("DEV-05", "DELETE", "/store/order/{orderId}"),
    _ok("DEV-06", "PUT", "/user/{username}"),
    _ok("DEV-07", "DELETE", "/user/{username}"),
    _ok("DEV-08", "POST", "/user"),
    _ok("DEV-08", "POST", "/user/createWithArray"),
    _ok("DEV-08", "POST", "/user/createWithList"),
    _ok("DEV-08", "GET", "/user/logout"),
    # 404 on operations whose 404 is undocumented (DEV-03) or documented without a body (G1).
    _error("DEV-03", "POST", "/pet/{petId}", 404, "PET-17-18-formupdate-local.txt"),
    _error("DEV-04", "DELETE", "/pet/{petId}", 404, "PET-19-20-delete-local.txt"),
    _error("DEV-05", "DELETE", "/store/order/{orderId}", 404, "STO-09-10-delete-order-local.txt"),
    _error("DEV-06", "PUT", "/user/{username}", 404),
    _error("DEV-07", "DELETE", "/user/{username}", 404, "Q2-user-local.txt"),
    # Observed error statuses the spec does not document (G2 pre-review, item 4).
    _error("DEV-01", "POST", "/pet", 400, "Q5-local.txt"),  # malformed JSON -> 400 "bad input"
    _error("DEV-01", "POST", "/pet", 415, "PET-04-local.txt"),  # Content-Type text/plain -> 415
    _error("DEV-16", "POST", "/user", 400, "USR-02-local.txt"),  # malformed JSON -> 400 "bad input"
    # G2 F2 (M2.6): Content-Type text/plain -> 415 on every other operation with a request body. DEV-09
    # (undocumented 4xx, ApiResponse or empty body); approved by the owner on 2026-12-04.
    _error("DEV-09", "PUT", "/pet", 415, _M26_415),
    _error("DEV-09", "POST", "/pet/{petId}", 415, _M26_415),
    _error("DEV-09", "POST", "/pet/{petId}/uploadImage", 415, _M26_415),
    _error("DEV-09", "POST", "/store/order", 415, _M26_415),
    _error("DEV-09", "POST", "/user", 415, _M26_415),
    _error("DEV-09", "POST", "/user/createWithArray", 415, _M26_415),
    _error("DEV-09", "POST", "/user/createWithList", 415, _M26_415),
    _error("DEV-09", "PUT", "/user/{username}", 415, _M26_415),
    # M2.6: a body that is not JSON at all -> 400 "bad input", correct behaviour (owner, 2026-12-04: DEV-09).
    # Truncated JSON -> 500 is DEV-28 and has no row.
    _error("DEV-09", "POST", "/user/createWithArray", 400, _M26_DEV28),
    _error("DEV-09", "POST", "/user/createWithList", 400, _M26_DEV28),
    # M3.1b (P-02, for STO-12; approved by the owner at G3 on 2026-12-05): getInventory produces JSON only, so
    # Accept: application/xml -> 406 with an XML <apiResponse><type>unknown</type></apiResponse> body. DEV-09.
    _error("DEV-09", "GET", "/store/inventory", 406, _M26_XML),
    # M4.5 (NEW-1 from the M4.1 contract stage; approved by the owner at G4 on 2026-12-06): a multipart body
    # with zero parts -> 400 {"code":400,"type":"unknown","message":"org.jvnet.mimepull.MIMEParsingException:
    # Missing start boundary"}. Malformed under RFC 2046, so a 400 is reasonable; the spec documents only 200.
    # DEV-09.
    _error("DEV-09", "POST", "/pet/{petId}/uploadImage", 400, _M45_UPLOAD),
)


def find_override(method: str, path: str, status: int) -> Override | None:
    """The override row for (method, path template, status), if any."""
    method = method.upper()
    for row in OVERRIDES:
        if (row.method, row.path, row.status) == (method, path, status):
            return row
    return None
