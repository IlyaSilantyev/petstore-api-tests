"""``Result[T]``: one API response, parsed into the model only on request.

The server returns data the strict spec models reject (DEV-17, DEV-19, DEV-23), so the client never parses
eagerly. Tests choose:

- ``result.parse()`` on normal paths: validates the body into ``T`` and raises ``pydantic.ValidationError``
  on bad data;
- ``result.json()`` / ``result.text`` on known-issue and negative paths.
"""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import TypeAdapter


class Result[T]:
    """The response to one operation call. ``T`` is the model the success body should match."""

    __slots__ = ("_adapter", "operation_id", "path_template", "raw")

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
        """Validate the JSON body into ``T``; raises ``pydantic.ValidationError`` on bad or non-JSON data."""
        return self._adapter.validate_json(self.raw.content)

    def __repr__(self) -> str:
        return f"Result({self.operation_id} {self.raw.request.method} {self.path_template} -> {self.status})"
