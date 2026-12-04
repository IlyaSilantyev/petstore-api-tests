"""Real exchanges recorded in ``docs/evidence/`` (curl transcripts), replayed as ``Result`` objects."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import TypeAdapter

from petstore.client import Result

EVIDENCE_DIR = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "M1.4"
_ANY: TypeAdapter[Any] = TypeAdapter(Any)


@dataclass(frozen=True)
class Exchange:
    method: str
    url: str
    status: int
    headers: dict[str, str]
    body: bytes

    def result(self, path_template: str, operation_id: str = "op") -> Result[Any]:
        request = httpx.Request(self.method, self.url)
        response = httpx.Response(self.status, headers=self.headers, content=self.body, request=request)
        return Result(response, adapter=_ANY, operation_id=operation_id, path_template=path_template)


def evidence_path(name: str) -> Path:
    """``docs/evidence/M1.4/<name>`` for a bare name, ``docs/evidence/<name>`` for ``"M2.6/<file>"``."""
    return EVIDENCE_DIR.parent / name if "/" in name else EVIDENCE_DIR / name


def exchanges(name: str) -> list[Exchange]:
    """Every ``$ curl`` call and its response in the evidence file ``name`` (see :func:`evidence_path`)."""
    found: list[Exchange] = []
    blocks = evidence_path(name).read_text(encoding="utf-8").split("$ curl ")[1:]
    for block in blocks:
        command, _, rest = block.partition("\n")
        args = shlex.split(command)
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        url = next(arg for arg in args if arg.startswith("http"))
        lines = rest.splitlines()
        status_index = next(i for i, line in enumerate(lines) if line.startswith("HTTP/"))
        status = int(lines[status_index].split()[1])
        headers: dict[str, str] = {}
        index = status_index + 1
        while index < len(lines) and lines[index].strip():
            key, _, value = lines[index].partition(":")
            if key.lower() != "transfer-encoding":
                headers[key.strip()] = value.strip()
            index += 1
        body = lines[index + 1].strip().encode("utf-8") if index + 1 < len(lines) else b""  # one-line bodies
        found.append(Exchange(method, url, status, headers, body))
    return found


def find(name: str, method: str, url_part: str, status: int) -> Exchange:
    """The first exchange in ``name`` matching method, a URL substring and status."""
    for exchange in exchanges(name):
        if exchange.method == method and url_part in exchange.url and exchange.status == status:
            return exchange
    raise LookupError(f"no {method} {url_part} -> {status} in {name}")
