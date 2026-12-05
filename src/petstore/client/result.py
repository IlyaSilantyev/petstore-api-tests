"""``Result[T]``: one API response, parsed into the model only on request.

The server returns data the strict spec models reject (DEV-17, DEV-19, DEV-23), so the client never parses
eagerly. Tests choose:

- ``result.parse()`` on normal paths: validates the body into ``T`` and raises ``pydantic.ValidationError``
  on bad data;
- ``result.json()`` / ``result.text`` on known-issue and negative paths.

``result.validate()`` checks the status and body against the spec plus the G1 overrides (rule 6) and returns
the same ``Result``, so calls chain: ``api.pet.add_pet(pet).validate().parse()``.

XML bodies (``accept=XML``) work with ``validate()`` and ``parse()``: they are mapped to the spec's JSON shape
first (:mod:`petstore.utils.xml`). ``json()`` stays JSON-only.
"""

from __future__ import annotations

from typing import Any, Self

import httpx
from pydantic import TypeAdapter

from petstore.utils.schema import UndocumentedResponse, decode_body, expected_body, validate_response
from petstore.utils.xml import is_xml


class Result[T]:
    """The response to one operation call. ``T`` is the model the success body should match."""

    __slots__ = ("_adapter", "operation_id", "path_template", "raw", "validated")

    def __init__(
        self,
        raw: httpx.Response,
        *,
        adapter: TypeAdapter[T],
        operation_id: str,
        path_template: str,
    ) -> None:
        self.raw = raw
        """The underlying ``httpx.Response`` (body already read)."""
        self.operation_id = operation_id
        """The spec operationId, e.g. ``"getPetById"``."""
        self.path_template = path_template
        """The spec path, e.g. ``"/pet/{petId}"``."""
        self._adapter = adapter
        self.validated = False
        """``True`` once :meth:`validate` has passed."""

    @property
    def status(self) -> int:
        """The HTTP status code."""
        return self.raw.status_code

    @property
    def headers(self) -> httpx.Headers:
        """The response headers (case-insensitive)."""
        return self.raw.headers

    @property
    def text(self) -> str:
        """The response body as text."""
        return self.raw.text

    def json(self) -> Any:
        """The response body decoded as JSON, without model validation (raises on non-JSON bodies)."""
        return self.raw.json()

    def parse(self) -> T:
        """Validate the body into ``T``; raises ``pydantic.ValidationError`` on bad data.

        A JSON body is parsed as is. An XML body is first mapped with the schema the spec (or an override)
        gives this status, so ``<photoUrls><photoUrl>`` becomes a list and ``<id>1</id>`` an int.
        """
        content_type = self.headers.get("content-type")
        if not is_xml(content_type):
            return self._adapter.validate_json(self.raw.content)
        try:
            schema_ref = expected_body(self.raw.request.method, self.path_template, self.status).schema_ref
        except UndocumentedResponse:
            schema_ref = None
        return self._adapter.validate_python(decode_body(self.raw.content, content_type, schema_ref))

    def validate(self) -> Self:
        """Validate the status and body (JSON or XML) against the spec and the G1 overrides; return ``self``.

        Raises ``SchemaViolation`` (an ``AssertionError``) or ``UndocumentedResponse`` (a
        ``petstore.errors.ContractError``, so a known-issue test fails on it instead of xfailing) from
        :mod:`petstore.utils.schema`. Sets :attr:`validated` on success.
        """
        validate_response(self)
        self.validated = True
        return self

    def __repr__(self) -> str:
        return f"Result({self.operation_id} {self.raw.request.method} {self.path_template} -> {self.status})"
