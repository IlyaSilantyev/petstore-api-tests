"""Unit tests for ``scripts/spec_drift.py`` (brief M4.2).

No network: every fetch goes through an injected fetcher.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "spec_drift.py"
OPENAPI = ROOT / "openapi"

pytestmark = pytest.mark.unit


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("spec_drift", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["spec_drift"] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


drift = _load()


def pinned() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((OPENAPI / "swagger.json").read_text(encoding="utf-8"))
    return data


def serve(body: bytes | dict[str, Any]) -> Callable[[str], bytes]:
    """A fetcher that records the URLs it was asked for and returns ``body``."""
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()

    def fetch(url: str) -> bytes:
        fetch.urls.append(url)  # type: ignore[attr-defined]
        return raw

    fetch.urls = []  # type: ignore[attr-defined]
    return fetch


def failing_fetch(url: str) -> bytes:
    raise drift.FetchError("ConnectError: connection refused")


def reorder(value: Any) -> Any:
    """Reverse the key order of every object, recursively."""
    if isinstance(value, dict):
        return {k: reorder(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [reorder(v) for v in value]
    return value


@pytest.fixture(autouse=True)
def _no_url_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PETSTORE_BASE_URL", raising=False)
    monkeypatch.delenv("PETSTORE_SPEC_URL", raising=False)


@pytest.fixture
def openapi_dir(tmp_path: Path) -> Path:
    """A copy of ``openapi/`` with both specs and their checksum files."""
    target = tmp_path / "openapi"
    target.mkdir()
    for name in ("swagger.json", "swagger.public.json", "swagger.json.sha256", "swagger.public.json.sha256"):
        shutil.copy(OPENAPI / name, target / name)
    return target


def run(openapi_dir: Path, tmp_path: Path, fetch: Callable[[str], bytes], *args: str) -> tuple[int, str]:
    summary = tmp_path / "drift" / "summary.md"
    code = drift.run(
        ["--openapi-dir", str(openapi_dir), "--summary", str(summary), *args],
        fetch=fetch,
    )
    return code, summary.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------- checksums


def test_committed_checksums_match_the_pinned_specs() -> None:
    for name in ("swagger.json", "swagger.public.json"):
        result = drift.check_checksum(OPENAPI / name)
        assert result.ok, result
    # The local pin is the one recorded in M1.2.
    assert drift.read_checksum(OPENAPI / "swagger.json.sha256") == (
        "eee073c5e5766792540065237b70da2392a0942f93639077dc780819f40396f6"
    )


def test_checksum_mismatch_exits_1_and_explains_how_to_repin(openapi_dir: Path, tmp_path: Path) -> None:
    spec = openapi_dir / "swagger.public.json"
    spec.write_bytes(spec.read_bytes() + b" ")  # one byte: semantically identical, still a hand edit
    code, summary = run(openapi_dir, tmp_path, serve(pinned()))
    assert code == drift.EXIT_DRIFT
    assert "MISMATCH" in summary
    assert "swagger.public.json" in summary
    assert "shasum -a 256 swagger.public.json > swagger.public.json.sha256" in summary
    assert "same commit" in summary


def test_missing_checksum_file_exits_2(openapi_dir: Path, tmp_path: Path) -> None:
    (openapi_dir / "swagger.json.sha256").unlink()
    code, summary = run(openapi_dir, tmp_path, serve(pinned()))
    assert code == drift.EXIT_ERROR
    assert "cannot read checksum file" in summary


def test_malformed_checksum_file_exits_2(openapi_dir: Path, tmp_path: Path) -> None:
    (openapi_dir / "swagger.json.sha256").write_text("not-a-digest  swagger.json\n", encoding="utf-8")
    code, summary = run(openapi_dir, tmp_path, serve(pinned()))
    assert code == drift.EXIT_ERROR
    assert "sha256 hex digest" in summary


# ---------------------------------------------------------------------------------------- served spec


def test_identical_spec_exits_0_and_writes_summary(openapi_dir: Path, tmp_path: Path) -> None:
    fetch = serve((OPENAPI / "swagger.json").read_bytes())
    code, summary = run(openapi_dir, tmp_path, fetch, "--spec-url", "http://sut/api/swagger.json")
    assert code == drift.EXIT_OK
    assert fetch.urls == ["http://sut/api/swagger.json"]  # type: ignore[attr-defined]
    assert "no drift (exit 0)" in summary
    assert "identical" in summary


def test_default_url_is_the_env_spec_url(openapi_dir: Path, tmp_path: Path) -> None:
    fetch = serve(pinned())
    code, _ = run(openapi_dir, tmp_path, fetch)
    assert code == drift.EXIT_OK
    assert fetch.urls == ["http://localhost:8080/api/swagger.json"]  # type: ignore[attr-defined]


def test_url_follows_petstore_base_url(
    openapi_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """G4 item 5: `make drift` against a container on another port needs no SPEC_URL."""
    monkeypatch.setenv("PETSTORE_BASE_URL", "http://localhost:18095/api")
    fetch = serve(pinned())
    code, _ = run(openapi_dir, tmp_path, fetch)
    assert code == drift.EXIT_OK
    assert fetch.urls == ["http://localhost:18095/api/swagger.json"]  # type: ignore[attr-defined]


def test_petstore_spec_url_and_spec_url_argument_precedence(
    openapi_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PETSTORE_BASE_URL", "http://localhost:18095/api")
    monkeypatch.setenv("PETSTORE_SPEC_URL", "http://specs.test/swagger.json")
    fetch = serve(pinned())
    run(openapi_dir, tmp_path, fetch)
    run(openapi_dir, tmp_path, fetch, "--spec-url", "http://cli.test/swagger.json")
    assert fetch.urls == [  # type: ignore[attr-defined]
        "http://specs.test/swagger.json",
        "http://cli.test/swagger.json",
    ]


def test_key_order_only_is_not_drift(openapi_dir: Path, tmp_path: Path) -> None:
    shuffled = json.dumps(reorder(pinned()), indent=4).encode()
    assert shuffled != (OPENAPI / "swagger.json").read_bytes()
    code, _ = run(openapi_dir, tmp_path, serve(shuffled))
    assert code == drift.EXIT_OK


def test_identical_specs_have_no_differences() -> None:
    assert drift.diff_specs(pinned(), reorder(pinned())) == []


def _diffs(mutate: Callable[[dict[str, Any]], None]) -> list[str]:
    served = copy.deepcopy(pinned())
    mutate(served)
    return [str(d) for d in drift.diff_specs(pinned(), served)]


def test_operation_removed() -> None:
    assert _diffs(lambda s: s["paths"]["/pet/{petId}"].pop("delete")) == [
        "operation: DELETE /pet/{petId} removed"
    ]


def test_operation_added() -> None:
    def mutate(s: dict[str, Any]) -> None:
        s["paths"]["/pet/count"] = {"get": {"responses": {"200": {"description": "ok"}}}}

    assert _diffs(mutate) == ["operation: GET /pet/count added"]


def test_parameter_added_removed_changed() -> None:
    def mutate(s: dict[str, Any]) -> None:
        params = s["paths"]["/pet/findByStatus"]["get"]["parameters"]
        params[0]["required"] = False
        s["paths"]["/pet/{petId}"]["get"]["parameters"].append({"in": "query", "name": "x", "type": "string"})
        s["paths"]["/user/login"]["get"]["parameters"].pop()

    diffs = _diffs(mutate)
    assert "parameter: GET /pet/findByStatus query:status changed (required: true -> false)" in diffs
    assert "parameter: GET /pet/{petId} query:x added" in diffs
    assert "parameter: GET /user/login query:password removed" in diffs
    assert len(diffs) == 3


def test_response_removed_and_added_with_schema() -> None:
    def mutate(s: dict[str, Any]) -> None:
        responses = s["paths"]["/pet/{petId}"]["get"]["responses"]
        responses.pop("404")
        responses["500"] = {"description": "boom", "schema": {"$ref": "#/definitions/ApiResponse"}}

    assert _diffs(mutate) == [
        "response: GET /pet/{petId} 404 removed (schema none)",
        "response: GET /pet/{petId} 500 added (schema ApiResponse)",
    ]


def test_response_schema_ref_changed() -> None:
    def mutate(s: dict[str, Any]) -> None:
        s["paths"]["/pet/findByStatus"]["get"]["responses"]["200"]["schema"] = {"$ref": "#/definitions/Pet"}

    assert _diffs(mutate) == ["response: GET /pet/findByStatus 200 changed (schema array of Pet -> Pet)"]


def test_response_description_changed() -> None:
    def mutate(s: dict[str, Any]) -> None:
        s["paths"]["/pet/{petId}"]["get"]["responses"]["404"]["description"] = "Gone"

    assert _diffs(mutate) == ["response: GET /pet/{petId} 404 changed (description)"]


def test_definition_added_removed_changed() -> None:
    def mutate(s: dict[str, Any]) -> None:
        defs = s["definitions"]
        defs.pop("Tag")
        defs["Owner"] = {"type": "object"}
        defs["Pet"]["properties"]["age"] = {"type": "integer"}
        defs["Pet"]["properties"].pop("photoUrls")
        defs["Order"]["properties"]["quantity"]["format"] = "int64"
        defs["User"]["required"] = ["username"]

    diffs = _diffs(mutate)
    assert "definition: Tag removed" in diffs
    assert "definition: Owner added" in diffs
    assert "definition: Pet changed (property photoUrls removed, property age added)" in diffs
    assert "definition: Order changed (property quantity changed)" in diffs
    assert "definition: User changed (required)" in diffs
    assert len(diffs) == 5


def test_info_version_changed() -> None:
    assert _diffs(lambda s: s["info"].update(version="1.0.10")) == [
        'info: info.version changed ("1.0.9" -> "1.0.10")'
    ]


def test_other_top_level_and_operation_fields() -> None:
    def mutate(s: dict[str, Any]) -> None:
        s["basePath"] = "/v3"
        s["paths"]["/pet"]["post"]["operationId"] = "createPet"

    assert _diffs(mutate) == [
        "operation: POST /pet changed (operationId)",
        'top-level: basePath changed ("/api" -> "/v3")',
    ]


def test_drift_exits_1_and_lists_differences(openapi_dir: Path, tmp_path: Path) -> None:
    served = pinned()
    served["paths"]["/store/order/{orderId}"]["get"]["responses"].pop("400")
    code, summary = run(openapi_dir, tmp_path, serve(served))
    assert code == drift.EXIT_DRIFT
    assert "DRIFT (exit 1)" in summary
    assert "- response: GET /store/order/{orderId} 400 removed (schema none)" in summary


# ------------------------------------------------------------------------------------------ exit code 2


def test_fetch_failure_exits_2_and_says_why(openapi_dir: Path, tmp_path: Path) -> None:
    code, summary = run(openapi_dir, tmp_path, failing_fetch)
    assert code == drift.EXIT_ERROR
    assert "cannot fetch http://localhost:8080/api/swagger.json: ConnectError: connection refused" in summary


def test_unknown_env_exits_2_with_bad_settings(openapi_dir: Path, tmp_path: Path) -> None:
    fetch = serve(pinned())
    code, summary = run(openapi_dir, tmp_path, fetch, "--env", "nope")
    assert code == drift.EXIT_ERROR
    assert "bad settings: unknown environment 'nope'" in summary
    assert fetch.urls == []  # type: ignore[attr-defined]


def test_a_fetcher_bug_is_not_reported_as_cannot_fetch(openapi_dir: Path, tmp_path: Path) -> None:
    # M6.2 MIN-8: only FetchError means "cannot fetch"; anything else is a bug and propagates.
    def broken(url: str) -> bytes:
        raise KeyError("bug")

    with pytest.raises(KeyError, match="bug"):
        run(openapi_dir, tmp_path, broken)


@pytest.mark.parametrize(
    ("body", "reason"),
    [(b"<html>not json</html>", "is not valid JSON"), (b"[1, 2]", "is not a JSON object (got list)")],
)
def test_unparsable_served_spec_exits_2(openapi_dir: Path, tmp_path: Path, body: bytes, reason: str) -> None:
    code, summary = run(openapi_dir, tmp_path, serve(body))
    assert code == drift.EXIT_ERROR
    assert reason in summary


def test_unparsable_pinned_spec_exits_2(openapi_dir: Path, tmp_path: Path) -> None:
    (openapi_dir / "swagger.json").write_text("{broken", encoding="utf-8")
    code, summary = run(openapi_dir, tmp_path, serve(pinned()))
    assert code == drift.EXIT_ERROR  # error wins over the checksum mismatch the edit also causes
    assert "MISMATCH" in summary
    assert "swagger.json is not valid JSON" in summary


def test_http_fetch_maps_non_200_and_transport_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def fake_get(url: str, **_: Any) -> httpx.Response:
        if "down" in url:
            raise httpx.ConnectError("refused")
        return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(drift.httpx, "get", fake_get)
    with pytest.raises(drift.FetchError, match="HTTP 404"):
        drift.http_fetch("http://sut/swagger.json")
    with pytest.raises(drift.FetchError, match="ConnectError: refused"):
        drift.http_fetch("http://down/swagger.json")


# --------------------------------------------------------------------------------------------- public


def test_public_compares_the_public_pin_with_one_get(openapi_dir: Path, tmp_path: Path) -> None:
    fetch = serve((OPENAPI / "swagger.public.json").read_bytes())
    code, summary = run(openapi_dir, tmp_path, fetch, "--public")
    assert code == drift.EXIT_OK
    assert fetch.urls == ["https://petstore.swagger.io/v2/swagger.json"]  # type: ignore[attr-defined]
    assert "Public spec" in summary
    assert "swagger.public.json" in summary


def test_public_drift_reports_version(openapi_dir: Path, tmp_path: Path) -> None:
    served = json.loads((OPENAPI / "swagger.public.json").read_text(encoding="utf-8"))
    served["info"]["version"] = "1.0.8"
    code, summary = run(openapi_dir, tmp_path, serve(served), "--public")
    assert code == drift.EXIT_DRIFT
    assert 'info.version changed ("1.0.7" -> "1.0.8")' in summary
