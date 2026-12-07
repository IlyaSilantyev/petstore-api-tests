"""Shared fixtures. Logic lives in ``src/petstore`` (unit-tested there); these fixtures only wire it up.

- ``settings`` / ``run_id`` / ``api``: session scope (one ``PetstoreClient`` per xdist worker).
- ``cleanup``: a ``CleanupRegistry``; deletes everything registered, newest first, even when the test fails.
- ``pet_factory`` / ``order_factory`` / ``user_factory``: build, create, validate, register, return the model
  (on ``public``, also wait until a GET returns it).
- Coverage (M2.4): ``coverage_recorder`` (session, one per worker) is registered on ``api`` and writes
  ``reports/coverage/raw-<worker>.jsonl`` at session end; an autouse fixture tags each call with the test's
  node ID and ``allure.id``; ``cleanup`` teardown deletes are tagged cleanup and factory calls setup (C6);
  both are excluded from the metrics.
  The controller empties ``reports/coverage/`` at session start.
  ``PETSTORE_COVERAGE=0`` turns all of it off. ``make coverage`` builds the report.
- Collection (G2 F6, C8): outside ``tests/unit`` every item needs exactly one valid ``@allure.id``, a suite
  marker, and ``writes`` when it uses a factory or ``cleanup`` (:mod:`petstore.utils.collection_rules`); on a
  ``read_only`` environment (``public``) the ``writes`` items are skipped; on any environment but ``local``
  the ``local_only`` items are skipped (M3.1b, Q-02).
- Rule (C5): any fixture teardown that calls the API runs inside ``coverage_recorder.cleanup_phase()``.
- Coverage follow-ups (M4.3): each call also records the test's DEV-ID when it is a ``known_issue`` test, and
  the recorder appends to its raw file after **every** test (F15), not only at session end.
- Allure (M4.3, :mod:`petstore.utils.allure_report`, :mod:`petstore.utils.allure_labels`): with
  ``--alluredir``, the controller copies ``config/allure-categories.json`` as ``categories.json`` and writes
  ``environment.properties`` at session start; every suite item gets ``severity`` (catalogue priority) and
  suite-marker ``tag`` labels at collection (an ID missing from the catalogue fails the collection); a strict
  XPASS gets a status message so the "deviation fixed?" category can match it.
- NFR-01 (M4.3, :mod:`petstore.utils.nfr`): after a ``-m smoke`` run the controller computes p95 from the
  coverage raw files, writes ``reports/nfr/nfr-01.json``, adds an Allure session result and prints the
  verdict in the terminal summary. Soft: it never changes the exit code.
"""

from collections.abc import Generator, Iterator
from contextlib import nullcontext
from pathlib import Path

import pytest

from petstore.client import PetstoreClient
from petstore.config import Settings, available_envs, load_settings
from petstore.data import CleanupRegistry, OrderFactory, PetFactory, ResourceFactory, UserFactory
from petstore.data import run_id as current_run_id
from petstore.utils import nfr
from petstore.utils.allure_labels import UnknownScenarioError, apply_labels, severity_of
from petstore.utils.allure_report import (
    copy_categories,
    describe_strict_xpass,
    environment_properties,
    write_environment,
    write_session_result,
)
from petstore.utils.collection_rules import collection_report, skip_local_only, skip_writes
from petstore.utils.coverage_recorder import (
    CoverageRecorder,
    allure_id_of,
    is_worker,
    known_issue_of,
    output_dir,
    read_raw_files,
    recording_enabled,
    reset_output_dir,
    worker_id,
)
from petstore.utils.spec import spec

NFR_REPORT_KEY = pytest.StashKey[nfr.NfrReport]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--env", default="local", choices=available_envs(), help="Target environment")


UNIT_DIR = Path(__file__).resolve().parent / "unit"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Fail collection on rule-3 violations (not in ``tests/unit``); skip ``writes`` on a read-only env and
    ``local_only`` on any env but ``local``."""
    suite_items = [item for item in items if not item.path.is_relative_to(UNIT_DIR)]
    report = collection_report(suite_items)
    if report:
        raise pytest.UsageError(f"CLAUDE.md rule 3 / decision C8 violations:\n{report}")
    try:
        apply_labels(suite_items)
    except UnknownScenarioError as error:
        raise pytest.UsageError(f"Allure severity labels (M4.3): {error}") from error
    settings = load_settings(config.getoption("--env"))
    if settings.read_only:
        skip_writes(suite_items, settings.name)
    skip_local_only(suite_items, settings.name)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter, config: pytest.Config) -> None:
    """Print the pytest-randomly seed even under ``-q`` (decision C1), so a failing order can be replayed;
    print the NFR-01 report after a smoke run (a yellow warning on a breach; soft)."""
    seed = getattr(config.option, "randomly_seed", None)
    if isinstance(seed, int):
        terminalreporter.write_line(
            f"test order: pytest-randomly seed {seed} (replay with --randomly-seed={seed})"
        )
    report = config.stash.get(NFR_REPORT_KEY, None)
    if report is not None:
        breach = report.verdict == nfr.BREACH
        title = f"{nfr.NFR_ID} response times" + (" WARNING (soft, the run is not failed)" if breach else "")
        terminalreporter.write_sep("-", title, yellow=breach)
        for line in report.render_text().splitlines():
            terminalreporter.write_line(line, yellow=breach)


def _alluredir(config: pytest.Config) -> Path | None:
    value = getattr(config.option, "allure_report_dir", None)
    return Path(value) if value else None


def pytest_sessionstart(session: pytest.Session) -> None:
    """On the controller (or without xdist): remove the previous coverage files (workers never delete) and,
    with ``--alluredir``, write ``categories.json`` and ``environment.properties``."""
    config = session.config
    if recording_enabled():
        reset_output_dir(config)
    _write_allure_metadata(config)


def _write_allure_metadata(config: pytest.Config) -> None:
    """``categories.json`` and ``environment.properties`` into ``--alluredir``, on the controller only."""
    results = _alluredir(config)
    if results is None or is_worker(config):
        return
    copy_categories(results)
    settings = load_settings(config.getoption("--env"))
    write_environment(
        results,
        environment_properties(
            env=settings.name,
            base_url=settings.base_url,
            spec_version=str(spec().get("info", {}).get("version", "unknown")),
            run_id=current_run_id(),
            seed=getattr(config.option, "randomly_seed", None),
            workers=getattr(config.option, "numprocesses", None),
        ),
    )


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None]:
    """Outermost wrapper, so it runs after allure-pytest's: give a strict XPASS its status message."""
    outcome = yield
    describe_strict_xpass(item, outcome.get_result())


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Write the Allure metadata again: with xdist and ``--clean-alluredir`` (a local option; CI no longer
    uses it, M6.2 MAJ-1) every worker's allure-pytest cleans the directory when it starts, after
    :func:`pytest_sessionstart` wrote it (M5.3). In CI the stages of one job share ``allure-results/``, so
    the last stage's metadata wins.

    NFR-01 on the controller after a ``-m smoke`` run: merge every worker's samples (coverage raw files),
    write the report and the Allure session result; never changes the exit status (soft)."""
    config = session.config
    _write_allure_metadata(config)
    if is_worker(config) or not recording_enabled() or not nfr.is_smoke_run(config.option.markexpr):
        return
    settings = load_settings(config.getoption("--env"))
    report = nfr.build_report(read_raw_files(output_dir())[1], settings.name, current_run_id())
    nfr.write_report(report)
    config.stash[NFR_REPORT_KEY] = report
    results = _alluredir(config)
    if results is not None:
        write_session_result(
            results,
            report_id=nfr.NFR_ID,
            name=f"{nfr.NFR_ID}: {nfr.TITLE} (session report)",
            status=report.allure_status,
            message=report.message,
            attachment_name=nfr.ATTACHMENT_NAME,
            attachment=report.render_text(),
            labels=[
                ("severity", severity_of(nfr.NFR_ID)),
                ("tag", "smoke"),
                ("tag", "nfr"),
                ("suite", "session reports"),
            ],
        )


@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    """Settings for ``--env`` (``config/<env>.yaml``; ``PETSTORE_BASE_URL`` overrides ``base_url``)."""
    env: str = pytestconfig.getoption("--env")
    return load_settings(env)


@pytest.fixture(scope="session")
def run_id() -> str:
    """``RUN_ID`` if set, else one value per session shared by all xdist workers (``petstore.data.ids``)."""
    return current_run_id()


@pytest.fixture(scope="session")
def coverage_recorder(pytestconfig: pytest.Config) -> Iterator[CoverageRecorder | None]:
    """This worker's recorder (``None`` if ``PETSTORE_COVERAGE=0``); appends to its raw file after each test
    and at session end (nothing when it recorded no calls)."""
    if not recording_enabled():
        yield None
        return
    recorder = CoverageRecorder(worker=worker_id(pytestconfig))
    yield recorder
    recorder.write()


@pytest.fixture(autouse=True)
def _coverage_test_context(
    request: pytest.FixtureRequest, coverage_recorder: CoverageRecorder | None
) -> Iterator[None]:
    """Attribute every call of this test (fixture setup and cleanup too) to its node ID, ``allure.id`` and
    ``known_issue`` DEV-ID; append the test's records to the raw file afterwards (F15)."""
    if coverage_recorder is None:
        yield
        return
    node = request.node
    coverage_recorder.start_test(node.nodeid, allure_id_of(node), known_issue_of(node))
    yield
    coverage_recorder.end_test()
    coverage_recorder.flush()


@pytest.fixture(scope="session")
def api(settings: Settings, coverage_recorder: CoverageRecorder | None) -> Iterator[PetstoreClient]:
    """The API client for ``--env``; one per worker process. Every call is recorded for coverage."""
    with PetstoreClient(settings) as client:
        if coverage_recorder is not None:
            client.response_callbacks.append(coverage_recorder)
        yield client


@pytest.fixture
def cleanup(api: PetstoreClient, coverage_recorder: CoverageRecorder | None) -> Iterator[CleanupRegistry]:
    """``register_pet(id)``, ``register_order(id)``, ``register_user(username)``: deleted after the test,
    pass or fail. Failures become one ``CleanupWarning`` and never change the test's result.
    The deletes are recorded as cleanup calls and do not count for coverage."""
    registry = CleanupRegistry.for_client(api)
    yield registry
    with coverage_recorder.cleanup_phase() if coverage_recorder is not None else nullcontext():
        registry.close()


@pytest.fixture
def resources(
    api: PetstoreClient, cleanup: CleanupRegistry, coverage_recorder: CoverageRecorder | None
) -> ResourceFactory:
    """The factory behind ``pet_factory``, ``order_factory`` and ``user_factory`` (shares ``cleanup``).

    Factory calls are tagged ``setup`` for coverage (decision C6) and excluded from its metrics. On a
    ``read_only`` environment every factory refuses to write (decision C8).
    """
    if coverage_recorder is None:
        return ResourceFactory(api, cleanup)
    return ResourceFactory(api, cleanup, setup_phase=coverage_recorder.setup_phase)


@pytest.fixture
def pet_factory(resources: ResourceFactory) -> PetFactory:
    """``pet_factory(**overrides) -> Pet``: created, validated and cleaned up."""
    return resources.pet


@pytest.fixture
def order_factory(resources: ResourceFactory) -> OrderFactory:
    """``order_factory(pet_id=None, **overrides) -> Order``; creates a pet when ``pet_id`` is ``None``."""
    return resources.order


@pytest.fixture
def user_factory(resources: ResourceFactory) -> UserFactory:
    """``user_factory(**overrides) -> User`` (the model sent): created, validated and cleaned up."""
    return resources.user
