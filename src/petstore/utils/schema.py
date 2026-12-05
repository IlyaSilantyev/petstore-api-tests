"""Response validation against the pinned spec (CLAUDE.md rule 6).

``validate_response(result)`` finds the expected body for the call's method, path template and status, then
validates the body with ``jsonschema`` (Draft 4, the JSON Schema dialect of Swagger 2.0) against the
spec's own schema, resolving ``#/definitions/...`` references in ``openapi/swagger.json``:

1. a G1 override row (:mod:`petstore.utils.schema_overrides`, each citing its DEV-ID);
2. the explicitly documented status: its schema; for a 4xx without a schema, ``ApiResponse``; any other
   documented status without a schema must have an empty body. ``default`` documents nothing (DEV-08);
3. anything else raises :class:`UndocumentedResponse`, so new behaviour is never silently accepted.

On **every 4xx** an empty body is accepted (DEV-09, ``ERROR_BODY_RULE``); a non-empty one must match.

The body is decoded by its Content-Type: XML (``application/xml``) goes through
:func:`petstore.utils.xml.xml_to_dict` with the expected schema, so it meets the same JSON Schema as a JSON
body (F1); anything else must be JSON.

Formats ``int32``, ``int64``, ``date-time`` (RFC 3339, checked here without extra dependencies) and ``email``
are checked. Both errors are attached to Allure with the masked body and fail the test, but only
:class:`SchemaViolation` is an ``AssertionError``: :class:`UndocumentedResponse` is a
:class:`petstore.errors.ContractError`, so inside a ``known_issue`` test (strict
``xfail(raises=AssertionError)``) an undocumented status is reported as **failed**, not counted as the known
deviation (M3.1b, Q-17). A known-issue test therefore asserts the status first, then calls ``validate()``.

jsonschema is the validator because no Swagger 2.0 response validator fits (openapi-core 0.23.1 has none;
it was dropped at the G2 pre-review); see ``docs/progress/M2.3.md``.
"""

from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final, NoReturn

from jsonschema import Draft4Validator, FormatChecker
from jsonschema.exceptions import best_match
from referencing import Registry
from referencing.jsonschema import DRAFT4

from petstore.errors import ContractError
from petstore.utils.attachments import attach_text, mask_body
from petstore.utils.schema_overrides import ERROR_BODY_RULE, OVERRIDES, find_override
from petstore.utils.spec import SPEC_PATH as SPEC_PATH
from petstore.utils.spec import spec
from petstore.utils.xml import is_xml, xml_to_dict

if TYPE_CHECKING:
    from petstore.client.result import Result

SPEC_URI: Final = "urn:petstore:swagger.json"
_MAX_CHARS: Final = 2000
_RFC3339: Final = re.compile(
    r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})", re.ASCII
)


class SchemaViolation(AssertionError):
    """The response body does not match the expected schema."""

    def __init__(self, message: str, *, operation: str, json_path: str, expected: Any, body: str) -> None:
        self.operation = operation
        self.json_path = json_path
        """Where the body fails, e.g. ``$.tags[0].id`` (``$`` = the whole body)."""
        self.expected = expected
        """The schema fragment that failed (or the expected schema reference)."""
        self.body = body
        """The masked response body."""
        super().__init__(
            f"{operation}: {message}\n  at {json_path}\n  expected: {_clip(_dump(expected))}\n"
            f"  body: {_clip(body)}"
        )


class UndocumentedResponse(ContractError):
    """The status is neither documented in the spec nor accepted by a G1 override.

    Not an ``AssertionError`` (Q-17): a ``known_issue`` test that gets an undocumented status fails instead of
    xfailing, because the server changed to something no DEV describes.
    """


@dataclass(frozen=True, slots=True)
class Expectation:
    """What a response body must look like, and why."""

    schema_ref: str | None
    """JSON pointer into the spec; ``None`` = the body must be empty."""
    allow_empty: bool
    source: str
    """``"spec"``, or the DEV-ID of the override or rule, for messages."""


def validate_response(result: Result[Any]) -> None:
    """Validate ``result``'s status and body (JSON, or XML by Content-Type). Raises
    :class:`UndocumentedResponse` (a ``ContractError``) or :class:`SchemaViolation` (an ``AssertionError``);
    returns ``None`` when the body is valid."""
    method = result.raw.request.method.upper()
    operation = f"{result.operation_id} {method} {result.path_template} -> {result.status}"
    try:
        expectation = expected_body(method, result.path_template, result.status)
    except UndocumentedResponse as error:
        attach_text(
            f"{error}\n\nbody: {_clip(mask_body(result.raw.content, result.headers.get('content-type')))}",
            f"undocumented response: {operation}",
        )
        raise
    content = result.raw.content
    content_type = result.headers.get("content-type")
    body_text = mask_body(content, content_type)

    if not content:
        if expectation.allow_empty or expectation.schema_ref is None:
            return
        _fail(operation, "the body is empty", "$", expectation.schema_ref, body_text)
    if expectation.schema_ref is None:
        _fail(operation, f"expected an empty body ({expectation.source})", "$", None, body_text)
    try:
        body = decode_body(content, content_type, expectation.schema_ref)
    except ValueError:
        kind = "well-formed XML" if is_xml(content_type) else "JSON"
        _fail(
            operation,
            f"the body is not {kind} (Content-Type: {content_type})",
            "$",
            expectation.schema_ref,
            body_text,
        )
    validate_instance(body, expectation.schema_ref, operation=operation, source=expectation.source)


def decode_body(content: bytes, content_type: str | None, schema_ref: str | None = None) -> Any:
    """Decode a response body by its Content-Type: XML via :func:`~petstore.utils.xml.xml_to_dict` (typed
    by ``schema_ref`` when given), anything else as JSON. Raises ``ValueError`` (``XmlFormatError`` or
    ``json.JSONDecodeError``) when the body cannot be decoded."""
    if is_xml(content_type):
        return xml_to_dict(content, {"$ref": schema_ref} if schema_ref else None)
    return json.loads(content)


def validate_instance(
    instance: Any, schema_ref: str, *, operation: str = "body", source: str = "spec"
) -> None:
    """Validate decoded JSON against a spec schema, e.g. ``validate_instance(data, "#/definitions/Pet")``.

    Raises :class:`SchemaViolation` (attached to Allure) on the most relevant error.
    """
    failure = best_match(_validator(schema_ref).iter_errors(instance))
    if failure is not None:
        _fail(
            operation,
            f"{failure.message} (schema {schema_ref}, {source})",
            failure.json_path,
            failure.schema,
            mask_body(json.dumps(instance).encode("utf-8"), "application/json"),
        )


def expected_body(method: str, path: str, status: int) -> Expectation:
    """Resolve the expected body for (method, path template, status); see the module docstring for the order.

    Raises :class:`UndocumentedResponse` when nothing documents or accepts the status.
    """
    method = method.upper()
    override = find_override(method, path, status)
    if override is not None:
        source = f"{override.dev_id} override" + (f", {override.evidence}" if override.evidence else "")
        return Expectation(override.schema_ref, override.allow_empty, source)
    operation = spec().get("paths", {}).get(path, {}).get(method.lower())
    if operation is None:
        raise UndocumentedResponse(f"{method} {path} is not an operation in the spec")
    documented: dict[str, Any] = operation.get("responses", {})
    response = documented.get(str(status))
    if response is None:
        accepted = sorted(
            {code for code in documented if code != "default"}
            | {str(row.status) for row in OVERRIDES if (row.method, row.path) == (method, path)}
        )
        raise UndocumentedResponse(
            f"{method} {path} -> {status} is not documented in the spec and has no G1 override "
            f"(accepted: {', '.join(accepted)}). Record a deviation before accepting it."
        )
    is_4xx = ERROR_BODY_RULE.applies_to(status)
    if "schema" in response:
        return Expectation(response_schema_ref(path, method, status), allow_empty=is_4xx, source="spec")
    if is_4xx:
        return Expectation(ERROR_BODY_RULE.schema_ref, allow_empty=True, source=ERROR_BODY_RULE.dev_id)
    return Expectation(None, allow_empty=True, source="spec documents no body")


def response_schema_ref(path: str, method: str, status: int) -> str:
    """The JSON pointer to a documented response schema.

    Example: ``#/paths/~1pet~1{petId}/get/responses/200/schema``.
    """
    escaped = path.replace("~", "~0").replace("/", "~1")
    return f"#/paths/{escaped}/{method.lower()}/responses/{status}/schema"


def format_checker() -> FormatChecker:
    """``email`` from jsonschema, plus ``date-time`` (RFC 3339), ``int32`` and ``int64`` ranges."""
    checker = FormatChecker(["email"])
    checker.checks("date-time")(is_rfc3339_date_time)
    checker.checks("int32")(functools.partial(_in_range, bits=32))
    checker.checks("int64")(functools.partial(_in_range, bits=64))
    return checker


def is_rfc3339_date_time(value: object) -> bool:
    """RFC 3339 ``date-time``, e.g. ``2026-12-02T10:00:00.000+00:00`` or ``...Z``.

    Non-strings pass (the ``type`` keyword reports them). Java's ``+0000`` offset and ``Date.toString`` fail.
    """
    if not isinstance(value, str):
        return True
    if not _RFC3339.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:  # e.g. month 13, hour 25
        return False
    return True


@functools.cache
def _validator(schema_ref: str) -> Draft4Validator:
    registry: Registry[Any] = Registry().with_resource(SPEC_URI, DRAFT4.create_resource(spec()))
    return Draft4Validator(
        {"$ref": f"{SPEC_URI}{schema_ref}"}, registry=registry, format_checker=format_checker()
    )


def _in_range(value: object, *, bits: int) -> bool:
    if not isinstance(value, int) or isinstance(value, bool):
        return True  # the ``type`` keyword reports non-integers
    limit = 1 << (bits - 1)
    return -limit <= value < limit


def _fail(operation: str, message: str, json_path: str, expected: Any, body: str) -> NoReturn:
    violation = SchemaViolation(
        message, operation=operation, json_path=json_path, expected=expected, body=body
    )
    attach_text(str(violation), f"schema violation: {operation}")
    raise violation


def _dump(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_CHARS else text[:_MAX_CHARS] + "..."
