"""Allure report plumbing (brief M4.3): categories, ``environment.properties``, strict-XPASS messages and
session-report results.

- **Categories:** ``config/allure-categories.json`` is copied into the results directory as
  ``categories.json`` at session start (:func:`copy_categories`). Allure puts a result into **every**
  category it matches (status in ``matchedStatuses`` and ``messageRegex`` matching the whole status message),
  so the regexes are written to be mutually exclusive; :func:`categorize` applies the same rule in Python and
  the unit tests prove that each failure kind lands in exactly one category.
- **Strict XPASS:** pytest reports a strict XPASS without an exception, so allure-pytest leaves the status
  message empty and no category could match it. :func:`describe_strict_xpass` (called from a
  ``pytest_runtest_makereport`` wrapper that runs after allure-pytest's) sets the message to pytest's
  ``[XPASS(strict)] DEV-xx: ...`` text plus a hint.
- **Environment:** :func:`environment_properties` / :func:`write_environment` produce
  ``environment.properties`` (env, base URL, spec version, image digest, run id, seed, workers, versions).
- **Session reports:** :func:`write_session_result` writes one Allure result that is not a pytest item
  (NFR-01, Q-16), with an attachment; its status never changes the pytest exit code.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import re
import shutil
import time
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

from petstore.config import REPO_ROOT

CATEGORIES_PATH: Final = REPO_ROOT / "config" / "allure-categories.json"
COMPOSE_PATH: Final = REPO_ROOT / "docker-compose.yml"
CATEGORIES_FILE: Final = "categories.json"
ENVIRONMENT_FILE: Final = "environment.properties"
XPASS_PREFIX: Final = "[XPASS(strict)]"
XPASS_HINT: Final = (
    "The known_issue test passed: the deviation may be fixed. Check the ticket; if the server now follows "
    "the spec, remove known_issue and assert the spec behaviour (quarantine policy)."
)
PACKAGES: Final = (
    "petstore-api-tests",
    "pytest",
    "pytest-xdist",
    "pytest-randomly",
    "allure-pytest",
    "httpx",
    "pydantic",
    "jsonschema",
    "schemathesis",
)
"""Distributions whose versions go into ``environment.properties``."""


# Categories


@dataclass(frozen=True, slots=True)
class Category:
    """One entry of ``allure-categories.json``."""

    name: str
    statuses: frozenset[str]
    message_regex: re.Pattern[str] | None

    def matches(self, status: str | None, message: str | None) -> bool:
        """Allure's rule: the status is listed (an empty list matches any status) and the regex matches the
        **whole** message; with a regex, a missing message never matches."""
        if self.statuses and status not in self.statuses:
            return False
        if self.message_regex is None:
            return True
        return message is not None and self.message_regex.fullmatch(message) is not None


def load_categories(path: Path = CATEGORIES_PATH) -> list[Category]:
    """Parse ``allure-categories.json`` (Allure's format: ``name``, ``matchedStatuses``, ``messageRegex``)."""
    entries: list[Mapping[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    categories: list[Category] = []
    for entry in entries:
        regex = entry.get("messageRegex")
        categories.append(
            Category(
                name=str(entry["name"]),
                statuses=frozenset(entry.get("matchedStatuses") or ()),
                message_regex=re.compile(regex) if regex is not None else None,
            )
        )
    return categories


def categorize(
    status: str | None, message: str | None, categories: Sequence[Category] | None = None
) -> list[str]:
    """The names of every category a result with ``status`` and ``message`` lands in (Allure semantics)."""
    selected = load_categories() if categories is None else categories
    return [category.name for category in selected if category.matches(status, message)]


def categorize_result(result: Mapping[str, Any], categories: Sequence[Category] | None = None) -> list[str]:
    """:func:`categorize` for one ``*-result.json`` object."""
    details: Mapping[str, Any] = result.get("statusDetails") or {}
    return categorize(result.get("status"), details.get("message"), categories)


def copy_categories(results_dir: Path, source: Path = CATEGORIES_PATH) -> Path:
    """Copy ``source`` into ``results_dir`` as ``categories.json`` (creating the directory)."""
    results_dir.mkdir(parents=True, exist_ok=True)
    target = results_dir / CATEGORIES_FILE
    shutil.copyfile(source, target)
    return target


# Strict XPASS


def strict_xpass_message(longrepr: object) -> str | None:
    """The status message for a strict-XPASS report (``longrepr`` starts with ``[XPASS(strict)]``), else
    ``None``."""
    text = str(longrepr or "").strip()
    if not text.startswith(XPASS_PREFIX):
        return None
    return f"{text}\n\n{XPASS_HINT}"


def describe_strict_xpass(item: Any, report: Any) -> bool:
    """Give a strict XPASS a status message in the Allure result (allure-pytest leaves it empty, so no
    category could match). Call it after allure-pytest's own ``pytest_runtest_makereport`` (an outer
    hookwrapper). Returns whether a message was set.

    This uses allure-pytest's listener (``allure_listener`` plugin: ``_cache`` and ``allure_logger``); if
    that API changes, nothing is set and the unit test fails."""
    if getattr(report, "when", None) != "call" or not getattr(report, "failed", False):
        return False
    message = strict_xpass_message(getattr(report, "longrepr", None))
    if message is None:
        return False
    listener = item.config.pluginmanager.get_plugin("allure_listener")
    if listener is None:
        return False
    cache = getattr(listener, "_cache", None)
    logger = getattr(listener, "allure_logger", None)
    if cache is None or logger is None:
        return False
    uuid_ = cache.get(item.nodeid)
    test_result = logger.get_test(uuid_) if uuid_ else None
    if test_result is None:
        return False
    from allure_commons.model2 import StatusDetails  # allure-pytest's model, imported only when needed

    test_result.statusDetails = StatusDetails(message=message, trace=str(report.longrepr))
    return True


# Environment


def image_reference(compose_path: Path = COMPOSE_PATH, service: str = "petstore") -> str:
    """The ``image`` of ``service`` in ``docker-compose.yml`` (pinned by digest), or ``"unknown"``."""
    try:
        data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        return str(data["services"][service]["image"])
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        return "unknown"


def package_versions(names: Iterable[str] = PACKAGES) -> dict[str, str]:
    """``{distribution: version}``; ``"not installed"`` for a missing one."""
    versions: dict[str, str] = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def environment_properties(
    *,
    env: str,
    base_url: str,
    spec_version: str,
    run_id: str,
    seed: object,
    workers: object,
    image: str | None = None,
    versions: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The ``environment.properties`` entries, in display order."""
    props = {
        "env": env,
        "base.url": base_url,
        "spec.version": spec_version,
        "image": image if image is not None else image_reference(),
        "run.id": run_id,
        "randomly.seed": "off" if seed is None else str(seed),
        "workers": "0 (no xdist)" if workers in (None, 0) else str(workers),
        "python": platform.python_version(),
    }
    for name, version in (package_versions() if versions is None else versions).items():
        props[f"version.{name}"] = version
    return props


def _escape(text: str, *, key: bool = False) -> str:
    """Java ``.properties`` escaping for one key or value."""
    text = text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
    if key:
        text = re.sub(r"([=: ])", r"\\\1", text)
    return text


def render_properties(props: Mapping[str, str]) -> str:
    return "".join(f"{_escape(k, key=True)}={_escape(v)}\n" for k, v in props.items())


def write_environment(results_dir: Path, props: Mapping[str, str]) -> Path:
    """Write ``environment.properties`` into ``results_dir`` (replacing an older one)."""
    results_dir.mkdir(parents=True, exist_ok=True)
    target = results_dir / ENVIRONMENT_FILE
    target.write_text(render_properties(props), encoding="utf-8")
    return target


# Session-report results (not pytest items)


def write_session_result(
    results_dir: Path,
    *,
    report_id: str,
    name: str,
    status: str,
    message: str | None,
    attachment_name: str,
    attachment: str,
    labels: Sequence[tuple[str, str]] = (),
    start_ms: int | None = None,
) -> Path:
    """Write one Allure result (``<uuid>-result.json``) with a text attachment for a session report.

    ``report_id`` becomes the ``as_id`` label and the history ID, so Allure keeps a trend across runs."""
    results_dir.mkdir(parents=True, exist_ok=True)
    now = int(time.time() * 1000)
    result_uuid = str(uuid.uuid4())
    source = f"{uuid.uuid4()}-attachment.txt"
    (results_dir / source).write_text(attachment, encoding="utf-8")
    history = hashlib.md5(f"session-report::{report_id}".encode(), usedforsecurity=False).hexdigest()
    result: dict[str, Any] = {
        "uuid": result_uuid,
        "historyId": history,
        "testCaseId": history,
        "name": name,
        "fullName": f"session-report::{report_id}",
        "status": status,
        "stage": "finished",
        "start": start_ms if start_ms is not None else now,
        "stop": now,
        "labels": [{"name": "as_id", "value": report_id}]
        + [{"name": key, "value": value} for key, value in labels],
        "attachments": [{"name": attachment_name, "source": source, "type": "text/plain"}],
    }
    if message is not None:
        result["statusDetails"] = {"message": message}
    target = results_dir / f"{result_uuid}-result.json"
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return target
