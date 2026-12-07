"""Detect drift between the pinned Swagger specs and the specs the servers serve (roadmap step M4.2).

Run it with ``make drift``. Two checks run every time, a third on request:

1. **Hand-edit check.** ``openapi/swagger.json`` and ``openapi/swagger.public.json`` must match their
   committed checksum files (``openapi/<name>.sha256``, ``shasum -a 256`` format). A pinned spec is only ever
   changed by fetching it again and updating its checksum in the same commit.
2. **Served-spec check** (default). ``GET`` the spec from ``settings.spec_url`` of ``--env`` (``local`` by
   default; ``spec_url`` follows ``PETSTORE_BASE_URL`` as ``<base>/swagger.json`` unless ``PETSTORE_SPEC_URL``
   is set, and ``--spec-url`` overrides both) and compare it with ``openapi/swagger.json`` semantically:
   parsed JSON, key order ignored.
3. **Public check** (``--public`` or ``--env public``, replaces check 2). One read-only ``GET`` of the public
   site's swagger.json, compared with ``openapi/swagger.public.json`` the same way. CLAUDE.md rule 2 bans
   fuzzing and load against the public site, not this single GET. Never call it from unit tests.

Differences are reported as a short structured list (operations, parameters, responses, definitions,
``info.version`` and any other top-level field) on stdout and in ``reports/drift/summary.md``.

Usage: ``python scripts/spec_drift.py [--env ENV] [--spec-url URL] [--public] [--summary PATH]``

Exit codes: 0 = no drift; 1 = drift or checksum mismatch; 2 = a spec or checksum could not be fetched, read or
parsed (the message says why). When both 1 and 2 apply, the exit code is 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:  # running as a plain script without the package installed
    sys.path.insert(0, str(ROOT / "src"))

from petstore.config import load_settings  # noqa: E402

OPENAPI_DIR = ROOT / "openapi"
LOCAL_SPEC = OPENAPI_DIR / "swagger.json"
PUBLIC_SPEC = OPENAPI_DIR / "swagger.public.json"
PINNED_SPECS: tuple[Path, ...] = (LOCAL_SPEC, PUBLIC_SPEC)
DEFAULT_SUMMARY = ROOT / "reports" / "drift" / "summary.md"

EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_ERROR = 2

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch")

Fetcher = Callable[[str], bytes]
"""Return the body of a ``GET`` to the URL; raise :class:`FetchError` when it fails (any other exception is a
bug and is not reported as "cannot fetch")."""


class FetchError(Exception):
    """The served spec could not be fetched."""


class SpecError(Exception):
    """A spec or checksum file could not be read or parsed."""


# --------------------------------------------------------------------------------------------- checksums


def checksum_path(spec: Path) -> Path:
    """``openapi/swagger.json`` -> ``openapi/swagger.json.sha256``."""
    return spec.with_name(spec.name + ".sha256")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_checksum(path: Path) -> str:
    """Return the hex digest from a ``shasum -a 256`` line (``<hex>  <name>``)."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SpecError(f"cannot read checksum file {_rel(path)}: {exc.strerror or exc}") from exc
    digest = text.split()[0].lower() if text else ""
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise SpecError(f"{_rel(path)} does not start with a sha256 hex digest")
    return digest


def repin_hint(spec: Path) -> str:
    name = spec.name
    return (
        f"Do not edit {_rel(spec)} by hand. To re-pin it, fetch it again byte-for-byte "
        f"(`curl -s <spec_url> -o {_rel(spec)}`), then run "
        f"`cd openapi && shasum -a 256 {name} > {name}.sha256` "
        "and commit both files in the same commit (see docs/progress/M1.2.md)."
    )


@dataclass(frozen=True)
class ChecksumResult:
    spec: Path
    expected: str | None
    actual: str | None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.expected == self.actual


def check_checksum(spec: Path) -> ChecksumResult:
    """Compare ``spec`` with its committed checksum file."""
    try:
        expected = read_checksum(checksum_path(spec))
    except SpecError as exc:
        return ChecksumResult(spec, None, None, str(exc))
    try:
        actual = sha256_of(spec)
    except OSError as exc:
        return ChecksumResult(spec, expected, None, f"cannot read {_rel(spec)}: {exc.strerror or exc}")
    return ChecksumResult(spec, expected, actual)


# ------------------------------------------------------------------------------------------ semantic diff


@dataclass(frozen=True, order=True)
class Difference:
    """One semantic difference. ``kind`` is ``added``, ``removed`` or ``changed`` (pinned -> served)."""

    area: str
    item: str
    kind: str
    detail: str = ""

    def __str__(self) -> str:
        text = f"{self.area}: {self.item} {self.kind}"
        return f"{text} ({self.detail})" if self.detail else text


def _short(value: Any, limit: int = 60) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return text if len(text) <= limit else text[: limit - 3] + "..."


def describe_schema(schema: Any) -> str:
    """Short form of a response schema: ``Pet``, ``array of Pet``, ``object``, ``none``."""
    if not isinstance(schema, Mapping):
        return "none"
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return ref.rsplit("/", 1)[-1]
    kind = schema.get("type")
    if kind == "array":
        return f"array of {describe_schema(schema.get('items'))}"
    if kind == "object" and "additionalProperties" in schema:
        return f"map of {describe_schema(schema['additionalProperties'])}"
    return str(kind) if kind else _short(schema)


def _changed_keys(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def _as_map(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _operations(spec: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """``{"GET /pet/{petId}": operation}``; path-level parameters are merged into each operation."""
    result: dict[str, dict[str, Any]] = {}
    for path, item in _as_map(spec.get("paths")).items():
        item_map = _as_map(item)
        shared = {_param_key(p): p for p in item_map.get("parameters") or [] if isinstance(p, Mapping)}
        for method in HTTP_METHODS:
            if method in item_map:
                op = dict(_as_map(item_map[method]))
                own = {_param_key(p): p for p in op.get("parameters") or [] if isinstance(p, Mapping)}
                op["parameters"] = {**shared, **own}
                result[f"{method.upper()} {path}"] = op
    return result


def _path_extras(spec: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Path-item keys that are not operations or parameters (e.g. ``$ref``, ``x-*``)."""
    skip = {*HTTP_METHODS, "parameters"}
    return {
        path: {k: v for k, v in _as_map(item).items() if k not in skip}
        for path, item in _as_map(spec.get("paths")).items()
    }


def _param_key(param: Mapping[str, Any]) -> str:
    if "$ref" in param:
        return f"$ref {param['$ref']}"
    return f"{param.get('in')}:{param.get('name')}"


def _diff_operation(name: str, old: dict[str, Any], new: dict[str, Any]) -> list[Difference]:
    diffs: list[Difference] = []
    old_params, new_params = _as_map(old.get("parameters")), _as_map(new.get("parameters"))
    for key in sorted(old_params.keys() - new_params.keys()):
        diffs.append(Difference("parameter", f"{name} {key}", "removed"))
    for key in sorted(new_params.keys() - old_params.keys()):
        diffs.append(Difference("parameter", f"{name} {key}", "added"))
    for key in sorted(old_params.keys() & new_params.keys()):
        before, after = _as_map(old_params[key]), _as_map(new_params[key])
        if before != after:
            fields = ", ".join(
                f"{k}: {_short(before.get(k))} -> {_short(after.get(k))}"
                for k in _changed_keys(before, after)
            )
            diffs.append(Difference("parameter", f"{name} {key}", "changed", fields))

    old_resp, new_resp = _as_map(old.get("responses")), _as_map(new.get("responses"))
    for status in sorted(old_resp.keys() - new_resp.keys()):
        schema = describe_schema(_as_map(old_resp[status]).get("schema"))
        diffs.append(Difference("response", f"{name} {status}", "removed", f"schema {schema}"))
    for status in sorted(new_resp.keys() - old_resp.keys()):
        schema = describe_schema(_as_map(new_resp[status]).get("schema"))
        diffs.append(Difference("response", f"{name} {status}", "added", f"schema {schema}"))
    for status in sorted(old_resp.keys() & new_resp.keys()):
        before, after = _as_map(old_resp[status]), _as_map(new_resp[status])
        if before == after:
            continue
        details: list[str] = []
        if before.get("schema") != after.get("schema"):
            details.append(
                f"schema {describe_schema(before.get('schema'))} -> {describe_schema(after.get('schema'))}"
            )
        details += [k for k in _changed_keys(before, after) if k != "schema"]
        diffs.append(Difference("response", f"{name} {status}", "changed", "; ".join(details)))

    other = [k for k in _changed_keys(old, new) if k not in ("parameters", "responses")]
    if other:
        diffs.append(Difference("operation", name, "changed", ", ".join(other)))
    return diffs


def _diff_definition(name: str, old: Mapping[str, Any], new: Mapping[str, Any]) -> Difference:
    details: list[str] = []
    old_props, new_props = _as_map(old.get("properties")), _as_map(new.get("properties"))
    details += [f"property {p} removed" for p in sorted(old_props.keys() - new_props.keys())]
    details += [f"property {p} added" for p in sorted(new_props.keys() - old_props.keys())]
    details += [
        f"property {p} changed"
        for p in sorted(old_props.keys() & new_props.keys())
        if old_props[p] != new_props[p]
    ]
    details += [k for k in _changed_keys(old, new) if k != "properties"]
    return Difference("definition", name, "changed", ", ".join(details))


def diff_specs(pinned: Mapping[str, Any], served: Mapping[str, Any]) -> list[Difference]:
    """Return the semantic differences from ``pinned`` to ``served``; empty when the parsed JSON is equal."""
    if pinned == served:  # dict equality ignores key order
        return []
    diffs: list[Difference] = []

    old_ops, new_ops = _operations(pinned), _operations(served)
    diffs += [Difference("operation", op, "removed") for op in sorted(old_ops.keys() - new_ops.keys())]
    diffs += [Difference("operation", op, "added") for op in sorted(new_ops.keys() - old_ops.keys())]
    for op in sorted(old_ops.keys() & new_ops.keys()):
        diffs += _diff_operation(op, old_ops[op], new_ops[op])

    old_extra, new_extra = _path_extras(pinned), _path_extras(served)
    for path in sorted(old_extra.keys() & new_extra.keys()):
        if old_extra[path] != new_extra[path]:
            keys = ", ".join(_changed_keys(old_extra[path], new_extra[path]))
            diffs.append(Difference("path", path, "changed", keys))

    old_defs, new_defs = _as_map(pinned.get("definitions")), _as_map(served.get("definitions"))
    diffs += [Difference("definition", d, "removed") for d in sorted(old_defs.keys() - new_defs.keys())]
    diffs += [Difference("definition", d, "added") for d in sorted(new_defs.keys() - old_defs.keys())]
    for name in sorted(old_defs.keys() & new_defs.keys()):
        if old_defs[name] != new_defs[name]:
            diffs.append(_diff_definition(name, _as_map(old_defs[name]), _as_map(new_defs[name])))

    old_info, new_info = _as_map(pinned.get("info")), _as_map(served.get("info"))
    for key in _changed_keys(old_info, new_info):
        detail = f"{_short(old_info.get(key))} -> {_short(new_info.get(key))}"
        diffs.append(Difference("info", f"info.{key}", "changed", detail))

    for key in _changed_keys(pinned, served):
        if key in ("paths", "definitions", "info"):
            continue
        detail = f"{_short(pinned.get(key))} -> {_short(served.get(key))}"
        diffs.append(Difference("top-level", key, "changed", detail))

    if not diffs:  # safety net: never report "identical" for specs that are not
        diffs.append(Difference("spec", "document", "changed", "difference outside the categories above"))
    return diffs


# ------------------------------------------------------------------------------------------- run checks


def parse_spec(raw: bytes, source: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SpecError(f"{source} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SpecError(f"{source} is not a JSON object (got {type(data).__name__})")
    return data


def http_fetch(url: str, timeout_s: float = 10.0) -> bytes:
    """One ``GET`` without retries (the public check must stay a single request)."""
    try:
        response = httpx.get(url, timeout=timeout_s, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    if response.status_code != 200:
        raise FetchError(f"HTTP {response.status_code}")
    return response.content


@dataclass
class ServedResult:
    label: str
    url: str
    pinned: Path
    differences: list[Difference] = field(default_factory=list)
    error: str | None = None


def check_served(label: str, url: str, pinned: Path, fetch: Fetcher) -> ServedResult:
    result = ServedResult(label, url, pinned)
    try:
        pinned_spec = parse_spec(pinned.read_bytes(), _rel(pinned))
    except OSError as exc:
        result.error = f"cannot read {_rel(pinned)}: {exc.strerror or exc}"
        return result
    except SpecError as exc:
        result.error = str(exc)
        return result
    try:
        raw = fetch(url)
    except FetchError as exc:
        result.error = f"cannot fetch {url}: {exc}"
        return result
    try:
        served_spec = parse_spec(raw, f"the spec served at {url}")
    except SpecError as exc:
        result.error = str(exc)
        return result
    result.differences = diff_specs(pinned_spec, served_spec)
    return result


def exit_code(checksums: Sequence[ChecksumResult], served: ServedResult) -> int:
    if served.error or any(c.error for c in checksums):
        return EXIT_ERROR
    if served.differences or not all(c.ok for c in checksums):
        return EXIT_DRIFT
    return EXIT_OK


def render(checksums: Sequence[ChecksumResult], served: ServedResult, code: int) -> str:
    verdict = {EXIT_OK: "no drift", EXIT_DRIFT: "DRIFT", EXIT_ERROR: "ERROR"}[code]
    lines = [f"# Spec drift: {verdict} (exit {code})", "", "## Pinned spec checksums", ""]
    for c in checksums:
        if c.error:
            lines.append(f"- ERROR {_rel(c.spec)}: {c.error}")
        elif c.ok:
            lines.append(f"- OK {_rel(c.spec)} sha256 {c.actual}")
        else:
            lines.append(f"- MISMATCH {_rel(c.spec)}: expected {c.expected}, found {c.actual}")
            lines.append(f"  {repin_hint(c.spec)}")
    lines += ["", f"## {served.label}: {served.url} vs {_rel(served.pinned)}", ""]
    if served.error:
        lines.append(f"- ERROR {served.error}")
    elif not served.differences:
        lines.append("- identical (parsed JSON, key order ignored)")
    else:
        lines.append(f"{len(served.differences)} difference(s), pinned -> served:")
        lines.append("")
        lines += [f"- {d}" for d in served.differences]
    return "\n".join(lines) + "\n"


def run(argv: Sequence[str] | None = None, *, fetch: Fetcher | None = None) -> int:
    """Run the checks, print the summary, write it to ``--summary`` and return the exit code."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--env", default="local", help="config/<env>.yaml whose spec_url is checked")
    parser.add_argument("--spec-url", help="check this URL instead of the env's spec_url")
    parser.add_argument(
        "--public", action="store_true", help="one GET of the public spec, compared with swagger.public.json"
    )
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY, help="where to write the Markdown")
    parser.add_argument("--openapi-dir", type=Path, default=OPENAPI_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    openapi_dir: Path = args.openapi_dir
    local_spec, public_spec = openapi_dir / LOCAL_SPEC.name, openapi_dir / PUBLIC_SPEC.name
    checksums = [check_checksum(spec) for spec in (local_spec, public_spec)]

    try:
        settings = load_settings("public" if args.public else args.env)
    except (ValueError, TypeError, OSError, yaml.YAMLError) as exc:  # unknown env; bad or unreadable config
        served = ServedResult("Served spec", args.spec_url or "?", local_spec, error=f"bad settings: {exc}")
    else:
        url: str = args.spec_url or settings.spec_url
        fetcher = fetch or (lambda u: http_fetch(u, settings.timeout_s))
        if args.public or settings.name == "public":  # --env public is the same check as --public
            served = check_served("Public spec", url, public_spec, fetcher)
        else:
            served = check_served(f"Served spec ({settings.name})", url, local_spec, fetcher)

    code = exit_code(checksums, served)
    text = render(checksums, served, code)
    print(text, end="")
    summary: Path = args.summary
    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_text(text, encoding="utf-8")
    return code


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(run())
