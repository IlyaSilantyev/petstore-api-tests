"""The pinned spec, ``openapi/swagger.json``, loaded once and shared by schema validation and XML mapping."""

from __future__ import annotations

import functools
import json
from typing import Any, Final

from petstore.config import REPO_ROOT

SPEC_PATH: Final = REPO_ROOT / "openapi" / "swagger.json"


@functools.cache
def spec() -> dict[str, Any]:
    """The pinned spec (``openapi/swagger.json``), loaded once."""
    loaded: dict[str, Any] = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    return loaded


def resolve_pointer(pointer: str, document: Any = None) -> Any:
    """The value at a local JSON pointer, e.g. ``resolve_pointer("#/definitions/Pet")``.

    ``document`` defaults to :func:`spec`. Raises ``KeyError`` for a pointer that does not resolve.
    """
    if not pointer.startswith("#"):
        raise KeyError(f"only local JSON pointers are supported: {pointer!r}")
    node: Any = spec() if document is None else document
    for raw in filter(None, pointer[1:].split("/")):
        part = raw.replace("~1", "/").replace("~0", "~")
        try:
            node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError, ValueError) as error:
            raise KeyError(f"{pointer!r} does not resolve (at {part!r})") from error
    return node
