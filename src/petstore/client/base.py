"""``BaseClient``: the single HTTP layer (httpx) under every resource API.

- Base URL and timeout come from :class:`petstore.config.Settings`.
- Retries (CLAUDE.md rule 4), at most ``max_retries`` extra attempts (``Settings.max_retries``, default 2),
  sent **immediately** (rule 1 forbids sleeping):

  - 502, 503 and 504, and connection-phase failures (:data:`CONNECT_ERRORS`), for every method: the request
    never reached the server, or the gateway rejected it;
  - read-side failures (:data:`READ_ERRORS`) only for idempotent methods (:data:`IDEMPOTENT_METHODS`); a POST
    may already have been applied, so these are raised at once.

  Other statuses and transport errors are never retried. Every retry is logged and every attempt is attached.
- Read-only environments (decision C8): when ``settings.read_only`` is true, any method other than GET, HEAD
  and OPTIONS raises :class:`~petstore.errors.ReadOnlyEnvironmentError` before anything is sent.
- One masked Allure attachment per request/response pair (see :mod:`petstore.utils.attachments`).
- :attr:`BaseClient.response_callbacks`: called with one :class:`~petstore.utils.coverage_recorder.CallRecord`
  per operation call (the M2.4 coverage recorder); parameter names only, never values. The record carries
  the status and elapsed time of every attempt that got a response (``CallRecord.attempts``, M4.3 NFR-01).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from enum import Enum
from typing import Any, Final, Literal, Self
from urllib.parse import quote

import httpx
from pydantic import BaseModel, TypeAdapter
from pydantic_core import to_jsonable_python

from petstore.client.result import Result
from petstore.config import Settings
from petstore.errors import ReadOnlyEnvironmentError
from petstore.utils.attachments import attach_text, mask_url, render_exchange
from petstore.utils.coverage_recorder import CallRecord

logger = logging.getLogger("petstore.http")

JSON: Final = "application/json"
XML: Final = "application/xml"

RETRY_STATUSES: Final = frozenset({502, 503, 504})
CONNECT_ERRORS: Final = (httpx.ConnectError, httpx.ConnectTimeout)
"""Connection-phase failures: the request was not sent, so they are retried for every method."""
READ_ERRORS: Final = (httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError)
"""Read-side failures: the server may have applied the request, so only idempotent methods retry them."""
IDEMPOTENT_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
READ_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
"""The only methods sent on a ``read_only`` environment."""


def is_retryable_error(method: str, error: httpx.TransportError) -> bool:
    """Whether ``error`` on a ``method`` request may be retried (other transport errors never are)."""
    if isinstance(error, CONNECT_ERRORS):
        return True
    return isinstance(error, READ_ERRORS) and method.upper() in IDEMPOTENT_METHODS


ResponseCallback = Callable[[CallRecord], None]
"""Called after each operation's final response with its :class:`CallRecord` (method, path template,
operationId, final status and the parameter names sent by location). Not called when a connection error is
raised, and not for retried 502/503/504 attempts; their status and time are in ``CallRecord.attempts``."""

JsonBody = BaseModel | Mapping[str, Any] | Sequence[Any] | str | bytes
"""A JSON request body: a model or plain data (serialised to JSON), or ``str``/``bytes`` sent as-is."""


class _Default(Enum):
    TOKEN = "default"


DEFAULT: Final = _Default.TOKEN
"""``api_key`` sentinel: send ``settings.api_key`` only on operations whose spec security is ``api_key``."""

ApiKey = str | None | Literal[_Default.TOKEN]
"""Per-call ``api_key`` header: a value to send, ``None`` to omit it, or :data:`DEFAULT`."""


def to_json_bytes(body: JsonBody) -> bytes:
    """Encode a request body. Models use ``model_dump(mode="json", by_alias=True, exclude_none=True)``, also
    when nested in a mapping or list; ``str``/``bytes`` pass through unchanged (for malformed-JSON tests)."""
    if isinstance(body, bytes):
        return body
    if isinstance(body, str):
        return body.encode("utf-8")
    return json.dumps(_dump_models(body), default=to_jsonable_python).encode("utf-8")


def _dump_models(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_none=True)
    if isinstance(value, Mapping):
        return {key: _dump_models(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_dump_models(item) for item in value]
    return value


class BaseClient:
    """One ``httpx.Client`` with retries, masked attachments and response callbacks; a context manager."""

    def __init__(
        self,
        settings: Settings,
        *,
        max_retries: int | None = None,
        transport: httpx.BaseTransport | None = None,
        response_callbacks: Iterable[ResponseCallback] = (),
    ) -> None:
        """``max_retries`` overrides ``settings.max_retries``; ``transport`` replaces the network (unit tests
        pass ``httpx.MockTransport``)."""
        retries = settings.max_retries if max_retries is None else max_retries
        if retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.settings = settings
        self.max_retries = retries
        self.response_callbacks: list[ResponseCallback] = list(response_callbacks)
        self._http = httpx.Client(base_url=settings.base_url, timeout=settings.timeout_s, transport=transport)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying connection pool."""
        self._http.close()

    def request[T](
        self,
        method: str,
        path_template: str,
        *,
        operation_id: str,
        adapter: TypeAdapter[T],
        path_params: Mapping[str, object] | None = None,
        params: Sequence[tuple[str, str]] | None = None,
        headers: Mapping[str, str] | None = None,
        content: bytes | None = None,
        data: Mapping[str, str] | None = None,
        files: Mapping[str, Any] | None = None,
    ) -> Result[T]:
        """Send one operation call and return its :class:`Result`. Resource APIs call this; tests do not.

        ``path_params`` are percent-encoded (``/`` included) and substituted into ``path_template``.
        Raises :class:`~petstore.errors.ReadOnlyEnvironmentError` for a write on a ``read_only`` environment.
        """
        if self.settings.read_only and method.upper() not in READ_METHODS:
            raise ReadOnlyEnvironmentError(
                f"{method.upper()} {path_template} ({operation_id}) refused: environment "
                f"{self.settings.name!r} is read_only (decision C8)"
            )
        path = path_template.format_map({k: quote(str(v), safe="") for k, v in (path_params or {}).items()})
        request = self._http.build_request(
            method, path, params=tuple(params or ()), headers=headers, content=content, data=data, files=files
        )
        request.read()  # buffer the body so it can be attached and re-sent on retry
        attempts: list[tuple[int, float]] = []
        response = self._send(request, path_template, attempts)
        if self.response_callbacks:
            record = CallRecord.build(
                method,
                path_template,
                operation_id=operation_id,
                status=response.status_code,
                path_params=path_params,
                params=params,
                headers=headers,
                content=content,
                data=data,
                files=files,
                attempts=attempts,
            )
            for callback in self.response_callbacks:
                callback(record)
        return Result(response, adapter=adapter, operation_id=operation_id, path_template=path_template)

    def _send(
        self, request: httpx.Request, path_template: str, attempts: list[tuple[int, float]] | None = None
    ) -> httpx.Response:
        """Send with retries. Appends ``(status, elapsed_ms)`` to ``attempts`` for every attempt that got a
        response (transport errors have no status and are not appended)."""
        max_attempts = self.max_retries + 1
        for attempt in range(1, max_attempts + 1):
            started = time.perf_counter()
            try:
                response = self._http.send(request)
            except httpx.TransportError as error:
                self._record(request, None, started, attempt, max_attempts, path_template, error)
                if not is_retryable_error(request.method, error) or attempt == max_attempts:
                    raise
                self._log_retry(request, type(error).__name__, attempt, max_attempts)
                continue
            elapsed_ms = self._record(request, response, started, attempt, max_attempts, path_template, None)
            if attempts is not None:
                attempts.append((response.status_code, elapsed_ms))
            if response.status_code in RETRY_STATUSES and attempt < max_attempts:
                self._log_retry(request, str(response.status_code), attempt, max_attempts)
                response.close()
                continue
            return response
        raise AssertionError("unreachable: the last attempt returns or raises")

    def _record(
        self,
        request: httpx.Request,
        response: httpx.Response | None,
        started: float,
        attempt: int,
        max_attempts: int,
        path_template: str,
        error: BaseException | None,
    ) -> float:
        """Log and attach one attempt; return its elapsed time in ms (``perf_counter`` around ``send``)."""
        elapsed_ms = (time.perf_counter() - started) * 1000
        outcome = str(response.status_code) if response is not None else type(error).__name__
        logger.info("%s %s -> %s (%.0f ms)", request.method, mask_url(request.url), outcome, elapsed_ms)
        name = f"{request.method} {path_template} -> {outcome}"
        if max_attempts > 1 and attempt > 1:
            name += f" (attempt {attempt}/{max_attempts})"
        body = render_exchange(
            request, response, elapsed_ms=elapsed_ms, attempt=attempt, max_attempts=max_attempts, error=error
        )
        attach_text(body, name)
        return elapsed_ms

    @staticmethod
    def _log_retry(request: httpx.Request, reason: str, attempt: int, max_attempts: int) -> None:
        logger.warning(
            "retrying %s %s after %s (attempt %d/%d, no delay)",
            request.method,
            mask_url(request.url),
            reason,
            attempt + 1,
            max_attempts,
        )


class ResourceApi:
    """Shared plumbing for the resource APIs (``PetApi``, ``StoreApi``, ``UserApi``)."""

    def __init__(self, http: BaseClient) -> None:
        self._http = http

    def _headers(
        self,
        *,
        accept: str,
        api_key: ApiKey,
        secured: bool = False,
        content_type: str | None = None,
    ) -> dict[str, str]:
        """Build request headers. ``secured`` = the operation's spec security is ``api_key``."""
        headers = {"Accept": accept}
        if content_type is not None:
            headers["Content-Type"] = content_type
        key = (self._http.settings.api_key if secured else None) if api_key is DEFAULT else api_key
        if key is not None:
            headers["api_key"] = key
        return headers


def multi(name: str, values: str | Sequence[str] | None) -> list[tuple[str, str]]:
    """Encode a ``collectionFormat: multi`` query parameter as repeated pairs (``status=a&status=b``).

    ``None`` omits the parameter; a single string is sent once.
    """
    if values is None:
        return []
    if isinstance(values, str):
        return [(name, values)]
    return [(name, value) for value in values]
