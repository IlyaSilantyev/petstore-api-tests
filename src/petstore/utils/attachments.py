"""Masked request/response rendering for Allure attachments and logs.

Secrets are replaced with ``***`` before anything is attached or logged:

- the ``api_key`` and ``Authorization`` headers (and ``Cookie``/``Set-Cookie``);
- the ``password`` query parameter (``loginUser`` sends it in the URL);
- every ``password`` field in a JSON body (at any depth) or a form body;
- every ``<password>`` element in an XML body (``GET /user/{username}`` with ``Accept: application/xml``);
- ``password=...`` pairs and ``"password": ...`` fields in any other text body (``text/plain``, malformed
  JSON).

``allure.attach`` is a no-op outside an Allure run, so this is safe in unit tests.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qsl, urlencode

import allure
import httpx

from petstore.utils.xml import is_xml

MASK = "***"
SECRET_HEADERS = frozenset({"api_key", "authorization", "cookie", "set-cookie"})
SECRET_FIELDS = frozenset({"password"})
_TEXT_PASSWORD = re.compile(r'("password"\s*:\s*)("(?:[^"\\]|\\.)*"|[^,}\]\s]+)', re.IGNORECASE)
_XML_PASSWORD = re.compile(r"(<password(?:\s[^>]*)?>)(.*?)(</password\s*>)", re.IGNORECASE | re.DOTALL)
_REPR_PASSWORD = re.compile(
    r"""(\bpassword['"]?\s*[=:]\s*)('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|[^,&)}\]\s]+)""", re.IGNORECASE
)


def mask_headers(headers: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Return ``(name, value)`` pairs with secret header values replaced by ``***``."""
    return [(name, MASK if name.lower() in SECRET_HEADERS else value) for name, value in headers]


def mask_url(url: httpx.URL) -> str:
    """Return ``url`` as a string with secret query parameters replaced by ``***``."""
    if not url.query:
        return str(url)
    pairs = [
        (key, MASK if key.lower() in SECRET_FIELDS else value) for key, value in url.params.multi_items()
    ]
    return f"{url.copy_with(query=None)}?{urlencode(pairs, safe='*')}"


def mask_json(value: Any) -> Any:
    """Return a copy of a decoded JSON value with every ``password`` field replaced by ``***``."""
    if isinstance(value, dict):
        return {k: MASK if str(k).lower() in SECRET_FIELDS else mask_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_json(item) for item in value]
    return value


def mask_body(content: bytes, content_type: str | None) -> str:
    """Render a request or response body as masked text.

    JSON is pretty-printed with ``password`` fields masked; form bodies have ``password`` masked; multipart
    bodies are summarised (they may be binary); XML has ``<password>`` elements masked; anything else
    (including malformed JSON and ``text/plain``) is decoded and masked by pattern (:func:`mask_text` plus the
    JSON field pattern).
    """
    if not content:
        return "(empty body)"
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type.startswith("multipart/"):
        return f"({media_type} body, {len(content)} bytes)"
    text = content.decode("utf-8", errors="replace")
    if media_type == "application/x-www-form-urlencoded":
        pairs = parse_qsl(text, keep_blank_values=True)
        return urlencode([(k, MASK if k.lower() in SECRET_FIELDS else v) for k, v in pairs], safe="*")
    if is_xml(media_type):
        return mask_xml(text)
    try:
        decoded = json.loads(text)
    except ValueError:
        return _TEXT_PASSWORD.sub(rf'\1"{MASK}"', mask_text(text))
    return json.dumps(mask_json(decoded), indent=2, ensure_ascii=False)


def mask_xml(text: str) -> str:
    """Replace the content of every ``<password>`` element with ``***``."""
    return _XML_PASSWORD.sub(rf"\1{MASK}\3", text)


def mask_text(text: str) -> str:
    """Mask ``password`` values in free text: JSON (``"password": "x"``), Python reprs (``password='x'``,
    ``'password': 'x'``), ``password=x`` pairs and XML ``<password>x</password>`` elements."""
    return _REPR_PASSWORD.sub(rf"\1'{MASK}'", mask_xml(text))


def render_exchange(
    request: httpx.Request,
    response: httpx.Response | None,
    *,
    elapsed_ms: float,
    attempt: int,
    max_attempts: int,
    error: BaseException | None = None,
) -> str:
    """Render one request/response pair (or request/error pair) as masked text."""
    lines = [f"{request.method} {mask_url(request.url)}  (attempt {attempt}/{max_attempts})"]
    lines += [f"{name}: {value}" for name, value in mask_headers(request.headers.multi_items())]
    lines += ["", mask_body(request.content, request.headers.get("content-type")), ""]
    if response is None:
        lines.append(f"<- {type(error).__name__}: {error}  ({elapsed_ms:.0f} ms)")
    else:
        lines.append(f"<- {response.status_code} {response.reason_phrase}  ({elapsed_ms:.0f} ms)")
        lines += [f"{name}: {value}" for name, value in mask_headers(response.headers.multi_items())]
        lines += ["", mask_body(response.content, response.headers.get("content-type"))]
    return "\n".join(lines)


def attach_text(body: str, name: str) -> None:
    """Attach ``body`` as plain text to the current Allure step or test (no-op outside an Allure run)."""
    allure.attach(body, name=name, attachment_type=allure.attachment_type.TEXT)
