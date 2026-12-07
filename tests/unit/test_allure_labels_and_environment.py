"""Allure labels and environment (brief M4.3 item 2): severity from the catalogue, suite-marker tags,
``environment.properties``."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from petstore.utils.allure_labels import (
    CATALOGUE_PATH,
    UnknownScenarioError,
    load_priorities,
    severity_of,
)
from petstore.utils.allure_report import (
    CATEGORIES_PATH,
    environment_properties,
    image_reference,
    package_versions,
    render_properties,
    write_environment,
)

pytestmark = pytest.mark.unit

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


# Catalogue priorities and severity


def test_catalogue_has_every_scenario_with_a_priority() -> None:
    priorities = load_priorities(CATALOGUE_PATH)
    assert len(priorities) == 59  # catalogue heading: 59 IDs (CON-01 added at M4.1)
    assert set(priorities.values()) == {"P1", "P2", "P3"}
    assert priorities["PET-01"] == "P1"
    assert priorities["PET-13"] == "P3"
    assert priorities["E2E-02"] == "P2"
    assert priorities["NFR-01"] == "P3"


def test_severity_mapping_and_unknown_id() -> None:
    table = {"PET-01": "P1", "PET-03": "P2", "PET-13": "P3"}
    assert [severity_of(i, table) for i in ("PET-01", "PET-03", "PET-13")] == ["critical", "normal", "minor"]
    with pytest.raises(UnknownScenarioError, match="PET-99"):
        severity_of("PET-99", table)


def test_inconsistent_catalogue_is_an_error(tmp_path: Path) -> None:
    twice = tmp_path / "twice.md"
    twice.write_text("| PET-01 | a | P1 |\n| PET-01 | b | P2 |\n")
    with pytest.raises(UnknownScenarioError, match="two priorities"):
        load_priorities(twice)
    bad = tmp_path / "bad.md"
    bad.write_text("| PET-01 | a | P7 |\n")
    with pytest.raises(UnknownScenarioError, match="unknown priority"):
        load_priorities(bad)


# Wired: the root conftest labels suite items at collection; environment.properties at session start

SUITE_MODULE = """
import allure
import pytest

from petstore.utils.known_issues import known_issue


@allure.id("PET-01")
@pytest.mark.smoke
def test_p1():
    pass


@allure.id("PET-13")
@pytest.mark.regression
@pytest.mark.negative
def test_p3():
    pass


@allure.id("PET-03")
@known_issue("DEV-15")
def test_known():
    assert False
"""


def run_session(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    (root / "conftest.py").write_text(ROOT_CONFTEST.read_text())
    (root / "pytest.ini").write_text(
        "[pytest]\nmarkers =\n    smoke\n    regression\n    negative\n    known_issue\n    writes\n"
        "    local_only\n    contract\n    e2e\n"
    )
    env = {**os.environ, "PETSTORE_COVERAGE": "0", "RUN_ID": "unitrun1"}
    env.pop("PETSTORE_BASE_URL", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def labels(result: dict[str, Any]) -> set[tuple[str, str]]:
    return {(label["name"], label["value"]) for label in result["labels"]}


def test_wired_labels_and_environment(tmp_path: Path) -> None:
    (tmp_path / "suite").mkdir()
    (tmp_path / "suite" / "test_suite.py").write_text(textwrap.dedent(SUITE_MODULE))
    done = run_session(tmp_path, "-n", "2", f"--alluredir={tmp_path / 'ar'}")
    assert done.returncode == 0, done.stdout + done.stderr
    results = {
        data["name"]: data
        for data in (json.loads(p.read_text()) for p in (tmp_path / "ar").glob("*-result.json"))
    }
    assert ("severity", "critical") in labels(results["test_p1"])
    assert ("tag", "smoke") in labels(results["test_p1"])
    assert {("severity", "minor"), ("tag", "regression"), ("tag", "negative")} <= labels(results["test_p3"])
    known = labels(results["test_known"])
    assert {("severity", "normal"), ("tag", "known_issue"), ("tag", "DEV-15")} <= known
    for result in results.values():  # one severity each, tags not duplicated
        names = [(label["name"], label["value"]) for label in result["labels"]]
        assert len([n for n in names if n[0] == "severity"]) == 1
        assert len(names) == len(set(names))

    props = dict(
        line.split("=", 1) for line in (tmp_path / "ar" / "environment.properties").read_text().splitlines()
    )
    assert props["env"] == "local"
    assert props["base.url"] == "http://localhost:8080/api"
    assert props["spec.version"] == "1.0.9"
    assert props["image"].startswith("swaggerapi/petstore@sha256:")
    assert props["run.id"] == "unitrun1"
    assert props["randomly.seed"].isdigit()
    assert props["workers"] == "2"
    assert props["version.pytest"]
    assert props["version.allure-pytest"]


def test_clean_alluredir_with_xdist_keeps_environment_and_categories(tmp_path: Path) -> None:
    """CI ran ``-n 1 --clean-alluredir`` until M6.2b; a local run may still. Each xdist worker's allure-pytest
    cleans the directory when it starts, after the controller's session start wrote the two files; the
    controller writes them again at session finish (found in M5.3: the CI artifacts had neither file)."""
    (tmp_path / "suite").mkdir()
    (tmp_path / "suite" / "test_suite.py").write_text(textwrap.dedent(SUITE_MODULE))
    results = tmp_path / "ar"
    results.mkdir()
    (results / "stale-result.json").write_text("{}")
    done = run_session(tmp_path, "-n", "1", "--clean-alluredir", f"--alluredir={results}")
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (results / "stale-result.json").exists()
    assert len(list(results.glob("*-result.json"))) == 3
    props = (results / "environment.properties").read_text()
    assert "run.id=unitrun1\n" in props
    assert "workers=1\n" in props
    assert (results / "categories.json").read_text() == CATEGORIES_PATH.read_text()


def test_wired_unknown_id_fails_collection(tmp_path: Path) -> None:
    (tmp_path / "suite").mkdir()
    (tmp_path / "suite" / "test_bad.py").write_text(
        "import allure, pytest\n\n@allure.id('PET-99')\n@pytest.mark.smoke\ndef test_x():\n    pass\n"
    )
    done = run_session(tmp_path, "-p", "no:xdist", "--collect-only")
    assert done.returncode != 0
    assert "PET-99" in done.stdout + done.stderr
    assert "not in the scenario catalogue" in done.stdout + done.stderr


# environment.properties pieces


def test_render_properties_escapes() -> None:
    text = render_properties({"a key": "x=y:z", "b": "back\\slash\nnew"})
    assert text == "a\\ key=x=y:z\nb=back\\\\slash\\nnew\n"


def test_environment_properties_defaults(tmp_path: Path) -> None:
    props = environment_properties(
        env="local",
        base_url="http://h/api",
        spec_version="1.0.9",
        run_id="r1",
        seed=None,
        workers=None,
        image="img@sha256:1",
        versions={"pytest": "9"},
    )
    assert props["randomly.seed"] == "off"
    assert props["workers"] == "0 (no xdist)"
    assert props["version.pytest"] == "9"
    path = write_environment(tmp_path / "ar", props)
    assert path.read_text().startswith("env=local\nbase.url=http://h/api\n")


def test_image_reference_and_versions(tmp_path: Path) -> None:
    assert image_reference().startswith("swaggerapi/petstore@sha256:0e1dfe75")
    assert image_reference(tmp_path / "missing.yml") == "unknown"
    assert package_versions(["pytest", "no-such-distribution-x"])["no-such-distribution-x"] == "not installed"
