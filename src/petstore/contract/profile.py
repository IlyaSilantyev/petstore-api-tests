"""The two contract stages: ``fixed`` (gating) and ``explore`` (random seed, never gating).

Chosen by environment variables, read once when the test module is imported:

- ``CONTRACT_MODE``: ``fixed`` (default) or ``explore``;
- ``CONTRACT_SEED``: the Hypothesis seed. ``fixed`` pins :data:`FIXED_SEED` and ignores it; ``explore``
  uses it when set (to replay a run), else draws a random one and writes it back to the environment, so
  every reader in the process agrees;
- ``CONTRACT_MAX_EXAMPLES``: examples per operation (defaults: :data:`FIXED_MAX_EXAMPLES`,
  :data:`EXPLORE_MAX_EXAMPLES`).

``fixed`` also sets Hypothesis ``derandomize`` and no example database, so every run sends the same
inputs. ``explore`` keeps failing examples in :data:`EXAMPLES_DB` (``reports/``, git-ignored) and replays
them first on the next run.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from hypothesis import HealthCheck, Phase
from hypothesis import settings as hypothesis_settings
from hypothesis.database import DirectoryBasedExampleDatabase

from petstore.config import REPO_ROOT

Mode = Literal["fixed", "explore"]
MODE_ENV: Final = "CONTRACT_MODE"
SEED_ENV: Final = "CONTRACT_SEED"
MAX_EXAMPLES_ENV: Final = "CONTRACT_MAX_EXAMPLES"

FIXED_SEED: Final = 20261206
FIXED_MAX_EXAMPLES: Final = 200
EXPLORE_MAX_EXAMPLES: Final = 1000
REPORT_DIR: Final = REPO_ROOT / "reports" / "contract"
EXAMPLES_DB: Final = REPORT_DIR / "examples"


class ContractConfigError(ValueError):
    """An invalid ``CONTRACT_*`` environment variable."""


@dataclass(frozen=True, slots=True)
class ContractProfile:
    """One stage's generation settings."""

    mode: Mode
    seed: int
    max_examples: int

    @property
    def gating(self) -> bool:
        """``fixed`` gates the build; ``explore`` only reports."""
        return self.mode == "fixed"

    @property
    def replay(self) -> str:
        """The environment that reproduces this run's inputs."""
        if self.gating:
            return f"{MODE_ENV}=fixed (seed {self.seed} is pinned)"
        return f"{MODE_ENV}=explore {SEED_ENV}={self.seed} {MAX_EXAMPLES_ENV}={self.max_examples}"

    def describe(self) -> str:
        return (
            f"contract stage: mode={self.mode} seed={self.seed} max_examples={self.max_examples}/operation "
            f"(replay: {self.replay})"
        )

    def hypothesis_settings(self, database_dir: Path = EXAMPLES_DB) -> hypothesis_settings:
        """Hypothesis settings for this stage (no deadline: response time is not a contract check)."""
        return hypothesis_settings(
            max_examples=self.max_examples,
            derandomize=self.gating,
            database=None if self.gating else DirectoryBasedExampleDatabase(str(database_dir)),
            deadline=None,
            report_multiple_bugs=True,
            phases=[Phase.explicit, Phase.reuse, Phase.generate, Phase.target, Phase.shrink],
            suppress_health_check=[
                HealthCheck.too_slow,
                HealthCheck.filter_too_much,
                HealthCheck.data_too_large,
                HealthCheck.function_scoped_fixture,
            ],
            print_blob=not self.gating,
        )


def load_profile(environ: Mapping[str, str] | None = None) -> ContractProfile:
    """Read the stage from the environment (``os.environ`` by default; an explore seed is written back)."""
    env = os.environ if environ is None else environ
    mode = env.get(MODE_ENV, "fixed").strip().lower() or "fixed"
    if mode not in ("fixed", "explore"):
        raise ContractConfigError(f"{MODE_ENV}={mode!r}: expected 'fixed' or 'explore'")
    default_examples = FIXED_MAX_EXAMPLES if mode == "fixed" else EXPLORE_MAX_EXAMPLES
    max_examples = _int_env(env, MAX_EXAMPLES_ENV, minimum=1) or default_examples
    if mode == "fixed":
        return ContractProfile("fixed", FIXED_SEED, max_examples)
    seed = _int_env(env, SEED_ENV, minimum=0)
    if seed is None:
        seed = secrets.randbelow(2**32)
        if environ is None:
            os.environ[SEED_ENV] = str(seed)
    return ContractProfile("explore", seed, max_examples)


def _int_env(env: Mapping[str, str], name: str, *, minimum: int) -> int | None:
    """The integer in ``env[name]`` (``None`` when unset or blank); at least ``minimum``."""
    raw = env.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ContractConfigError(f"{name}={raw!r}: expected an integer >= {minimum}") from None
    if value < minimum:
        raise ContractConfigError(f"{name}={raw!r}: expected an integer >= {minimum}")
    return value
