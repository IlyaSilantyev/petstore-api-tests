"""Environment settings: ``config/<env>.yaml`` plus environment-variable overrides.

Usage::

    settings = load_settings("local")
    settings.base_url  # "http://localhost:8080/api", or $PETSTORE_BASE_URL when set

``config/`` is found relative to the repository root, so the current directory does not matter.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"

BASE_URL_ENV_VAR = "PETSTORE_BASE_URL"
"""Overrides ``base_url`` (the compose ``tests`` runner reaches the SUT at ``http://petstore:8080/api``)."""


class Settings(BaseModel):
    """Immutable settings for one target environment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    base_url: str
    spec_url: str
    allow_fuzzing: bool
    timeout_s: float = 10.0
    api_key: str = "special-key"
    """The sample server's documented public ``api_key`` value; not a secret."""
    max_retries: Annotated[int, Field(ge=0)] = 2
    """HTTP-layer retries (CLAUDE.md rule 4) after the first attempt; 0 disables them."""
    read_only: bool = False
    """No writes on this environment (``public``, G2 decision C8): the factories refuse to create, and tests
    marked ``writes`` are skipped at collection."""


class UnknownEnvironmentError(ValueError):
    """Raised by :func:`load_settings` for an env name that has no ``config/<env>.yaml``."""


def available_envs(config_dir: Path = CONFIG_DIR) -> list[str]:
    """Return the sorted env names that have a ``<env>.yaml`` file in ``config_dir``."""
    return sorted(path.stem for path in config_dir.glob("*.yaml"))


def load_settings(env: str, *, config_dir: Path = CONFIG_DIR) -> Settings:
    """Load ``config_dir/<env>.yaml`` and apply the ``PETSTORE_BASE_URL`` override.

    Raises:
        UnknownEnvironmentError: ``env`` has no config file; the message lists the available names.
        pydantic.ValidationError: the file is missing a field or has an unknown one.
    """
    envs = available_envs(config_dir)
    if env not in envs:
        raise UnknownEnvironmentError(
            f"unknown environment {env!r}; available: {', '.join(envs) or '(none)'} (from {config_dir})"
        )
    raw: Any = yaml.safe_load((config_dir / f"{env}.yaml").read_text(encoding="utf-8"))
    data: dict[str, Any] = dict(raw or {})
    override = os.environ.get(BASE_URL_ENV_VAR)
    if override:
        data["base_url"] = override
    return Settings.model_validate(data)
