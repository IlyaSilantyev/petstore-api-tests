"""Unit tests for ``petstore.config`` (brief M2.2 section 1)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from petstore.config import (
    BASE_URL_ENV_VAR,
    CONFIG_DIR,
    SPEC_URL_ENV_VAR,
    UnknownEnvironmentError,
    available_envs,
    load_settings,
    spec_url_for,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _no_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(BASE_URL_ENV_VAR, raising=False)
    monkeypatch.delenv(SPEC_URL_ENV_VAR, raising=False)


def test_repo_configs_load_with_defaults() -> None:
    local = load_settings("local")
    assert local.name == "local"
    assert local.base_url == "http://localhost:8080/api"
    assert local.allow_fuzzing is True
    assert local.timeout_s == 10
    assert local.api_key == "special-key"
    assert local.max_retries == 2
    assert local.read_only is False
    public = load_settings("public")
    assert public.base_url == "https://petstore.swagger.io/v2"
    assert public.allow_fuzzing is False
    assert public.read_only is True  # decision C8


def test_config_dir_is_found_from_the_repo_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    assert Path(__file__).resolve().parents[2] / "config" == CONFIG_DIR
    assert load_settings("local").name == "local"


def test_env_var_overrides_base_url_and_spec_url_follows(monkeypatch: pytest.MonkeyPatch) -> None:
    """G4 item 5: without PETSTORE_SPEC_URL, spec_url is derived from PETSTORE_BASE_URL."""
    monkeypatch.setenv(BASE_URL_ENV_VAR, "http://petstore:8080/api")
    settings = load_settings("local")
    assert settings.base_url == "http://petstore:8080/api"
    assert settings.spec_url == "http://petstore:8080/api/swagger.json"


def test_spec_url_from_the_file_without_overrides() -> None:
    assert load_settings("local").spec_url == "http://localhost:8080/api/swagger.json"
    assert load_settings("public").spec_url == "https://petstore.swagger.io/v2/swagger.json"


def test_explicit_spec_url_override_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SPEC_URL_ENV_VAR, "http://specs.test/pinned.json")
    assert load_settings("local").spec_url == "http://specs.test/pinned.json"
    assert load_settings("local").base_url == "http://localhost:8080/api"
    monkeypatch.setenv(BASE_URL_ENV_VAR, "http://localhost:18095/api")
    settings = load_settings("local")
    assert settings.base_url == "http://localhost:18095/api"
    assert settings.spec_url == "http://specs.test/pinned.json"


def test_empty_overrides_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(BASE_URL_ENV_VAR, "")
    monkeypatch.setenv(SPEC_URL_ENV_VAR, "")
    settings = load_settings("local")
    assert settings.base_url == "http://localhost:8080/api"
    assert settings.spec_url == "http://localhost:8080/api/swagger.json"


@pytest.mark.parametrize("base", ["http://h:1/api", "http://h:1/api/"])
def test_spec_url_for_strips_a_trailing_slash(base: str) -> None:
    assert spec_url_for(base) == "http://h:1/api/swagger.json"


def test_unknown_env_lists_the_available_ones() -> None:
    with pytest.raises(
        UnknownEnvironmentError, match=r"unknown environment 'staging'; available: local, public"
    ):
        load_settings("staging")


def test_available_envs() -> None:
    assert available_envs() == ["local", "public"]


def test_yaml_values_and_unknown_keys(tmp_path: Path) -> None:
    (tmp_path / "custom.yaml").write_text(
        "name: custom\nbase_url: http://x/api\nspec_url: http://x/s.json\nallow_fuzzing: false\n"
        "timeout_s: 2.5\napi_key: other\nmax_retries: 0\n"
    )
    settings = load_settings("custom", config_dir=tmp_path)
    assert (settings.timeout_s, settings.api_key, settings.max_retries) == (2.5, "other", 0)
    (tmp_path / "bad.yaml").write_text("name: bad\nbase_url: u\nspec_url: s\nallow_fuzzing: false\ntypo: 1\n")
    with pytest.raises(ValidationError):
        load_settings("bad", config_dir=tmp_path)


def test_settings_are_frozen() -> None:
    settings = load_settings("local")
    with pytest.raises(ValidationError):
        settings.base_url = "http://elsewhere"


def test_negative_max_retries_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "neg.yaml").write_text(
        "name: neg\nbase_url: u\nspec_url: s\nallow_fuzzing: false\nmax_retries: -1\n"
    )
    with pytest.raises(ValidationError, match="max_retries"):
        load_settings("neg", config_dir=tmp_path)
