"""Coverage recorder: which operations, statuses and parameter names the tests reached (brief M2.4).

- :class:`CallRecord` is what :class:`petstore.client.base.BaseClient` hands to each response callback, once
  per operation call, on the final response. It carries parameter **names** grouped by location, never values.
- :class:`CoverageRecorder` is such a callback. It adds the current pytest node ID and ``allure.id`` to every
  record and writes them, one JSON object per line, to ``reports/coverage/raw-<worker>.jsonl`` at session end.
  Calls made inside :meth:`CoverageRecorder.cleanup_phase` (the ``cleanup`` fixture's teardown) are tagged
  ``cleanup=True``, and calls inside :meth:`CoverageRecorder.setup_phase` (the factories, decision C6) are
  tagged ``setup=True``; the report leaves both out of every metric and shows only their counts.
- xdist: every worker that recorded something writes its own file (``raw-gw0.jsonl``, ...;
  ``raw-main.jsonl`` without xdist); a worker with no records writes nothing. Only the controller (or a
  non-xdist run) empties the directory at session start (:func:`reset_output_dir`); workers never delete
  anything.
- ``PETSTORE_COVERAGE=0`` turns recording off (:func:`recording_enabled`).

``scripts/coverage_report.py`` (``make coverage``) turns the raw files into the report.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from petstore.config import REPO_ROOT

OUTPUT_DIR: Final = REPO_ROOT / "reports" / "coverage"
"""Where the raw files and the report live (``reports/`` is git-ignored)."""
RAW_PREFIX: Final = "raw-"
RAW_SUFFIX: Final = ".jsonl"
ENV_SWITCH: Final = "PETSTORE_COVERAGE"
"""``PETSTORE_COVERAGE=0`` turns recording off (and leaves ``reports/coverage/`` untouched)."""
ENV_DIR: Final = "PETSTORE_COVERAGE_DIR"
"""Overrides :data:`OUTPUT_DIR` (the unit tests point it at a temporary directory)."""
NOT_SENT_HEADERS: Final = frozenset({"accept", "content-type"})
"""Content negotiation headers: never spec parameters in this spec, so they are not recorded."""

Location = Literal["path", "query", "header", "formData", "body"]
LOCATIONS: Final[tuple[Location, ...]] = ("path", "query", "header", "formData", "body")
"""The Swagger 2.0 parameter locations, in report order."""


def _names(names: Iterable[str]) -> tuple[str, ...]:
    """Unique names in first-seen order (``status=a&status=b`` is one parameter)."""
    return tuple(dict.fromkeys(names))


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One operation call as the coverage callbacks see it: no parameter values, no bodies, no URLs."""

    method: str
    path_template: str
    operation_id: str
    status: int
    path: tuple[str, ...] = ()
    query: tuple[str, ...] = ()
    header: tuple[str, ...] = ()
    form_data: tuple[str, ...] = ()
    body: tuple[str, ...] = ()
    """``("body",)`` when a raw body was sent (the spec names every body parameter ``body``)."""

    @classmethod
    def build(
        cls,
        method: str,
        path_template: str,
        *,
        operation_id: str,
        status: int,
        path_params: Mapping[str, object] | None = None,
        params: Iterable[tuple[str, str]] | None = None,
        headers: Mapping[str, str] | None = None,
        content: bytes | None = None,
        data: Mapping[str, str] | None = None,
        files: Mapping[str, Any] | None = None,
    ) -> CallRecord:
        """Build a record from the arguments of :meth:`BaseClient.request`, keeping only the names."""
        return cls(
            method=method.upper(),
            path_template=path_template,
            operation_id=operation_id,
            status=status,
            path=_names(path_params or {}),
            query=_names(name for name, _ in params or ()),
            header=_names(name for name in headers or {} if name.lower() not in NOT_SENT_HEADERS),
            form_data=_names([*(data or {}), *(files or {})]),
            body=("body",) if content is not None else (),
        )

    def params(self) -> dict[Location, tuple[str, ...]]:
        """Parameter names by Swagger location (``formData`` for :attr:`form_data`)."""
        return {
            "path": self.path,
            "query": self.query,
            "header": self.header,
            "formData": self.form_data,
            "body": self.body,
        }


@dataclass(frozen=True, slots=True)
class RecordedCall:
    """A :class:`CallRecord` plus the test that made it; one line of a raw file."""

    call: CallRecord
    worker: str
    node_id: str | None = None
    allure_id: str | None = None
    cleanup: bool = False
    """Made by the ``cleanup`` fixture's teardown (``CleanupRegistry``); excluded from all metrics."""
    setup: bool = False
    """Made by a factory (``pet_factory``, ...; decision C6); excluded from all metrics."""

    def to_json(self) -> dict[str, Any]:
        """The raw-file object: ``method``, ``path``, ``operation_id``, ``status``, ``params``, the test,
        the worker, ``cleanup`` and ``setup``."""
        return {
            "method": self.call.method,
            "path": self.call.path_template,
            "operation_id": self.call.operation_id,
            "status": self.call.status,
            "params": {location: list(names) for location, names in self.call.params().items()},
            "node_id": self.node_id,
            "allure_id": self.allure_id,
            "worker": self.worker,
            "cleanup": self.cleanup,
            "setup": self.setup,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> RecordedCall:
        """Parse one raw-file object (the inverse of :meth:`to_json`; ``cleanup`` and ``setup`` default to
        ``False``)."""
        params: Mapping[str, list[str]] = data.get("params") or {}
        call = CallRecord(
            method=str(data["method"]).upper(),
            path_template=str(data["path"]),
            operation_id=str(data.get("operation_id") or ""),
            status=int(data["status"]),
            path=tuple(params.get("path", ())),
            query=tuple(params.get("query", ())),
            header=tuple(params.get("header", ())),
            form_data=tuple(params.get("formData", ())),
            body=tuple(params.get("body", ())),
        )
        return cls(
            call,
            str(data.get("worker") or "main"),
            data.get("node_id"),
            data.get("allure_id"),
            bool(data.get("cleanup", False)),
            bool(data.get("setup", False)),
        )


@dataclass
class CoverageRecorder:
    """A response callback that remembers each call with the test that made it.

    Register it on the client (``api.response_callbacks.append(recorder)``), set the test with
    :meth:`start_test` / :meth:`end_test`, wrap teardown deletes in :meth:`cleanup_phase` and factory calls in
    :meth:`setup_phase`, and call :meth:`write` at session end.
    """

    worker: str = "main"
    records: list[RecordedCall] = field(default_factory=list)
    node_id: str | None = None
    allure_id: str | None = None
    in_cleanup: bool = False
    """``True`` inside :meth:`cleanup_phase`: new records are tagged ``cleanup``."""
    in_setup: bool = False
    """``True`` inside :meth:`setup_phase`: new records are tagged ``setup``."""

    def __call__(self, call: CallRecord) -> None:
        self.records.append(
            RecordedCall(call, self.worker, self.node_id, self.allure_id, self.in_cleanup, self.in_setup)
        )

    @contextmanager
    def setup_phase(self) -> Iterator[None]:
        """Tag every call made inside the block as setup (factory calls; still attributed to the test)."""
        previous, self.in_setup = self.in_setup, True
        try:
            yield
        finally:
            self.in_setup = previous

    @contextmanager
    def cleanup_phase(self) -> Iterator[None]:
        """Tag every call made inside the block as cleanup (still attributed to the current test)."""
        previous, self.in_cleanup = self.in_cleanup, True
        try:
            yield
        finally:
            self.in_cleanup = previous

    def start_test(self, node_id: str, allure_id: str | None = None) -> None:
        """Attribute the next calls (including fixture setup and cleanup) to this test."""
        self.node_id, self.allure_id = node_id, allure_id

    def end_test(self) -> None:
        """Calls outside a test (session fixtures) are recorded without a node ID."""
        self.node_id = self.allure_id = None
        self.in_cleanup = self.in_setup = False

    @property
    def path(self) -> Path:
        """This worker's file name inside the output directory."""
        return Path(f"{RAW_PREFIX}{self.worker}{RAW_SUFFIX}")

    def write(self, directory: Path | None = None) -> Path | None:
        """Write ``raw-<worker>.jsonl`` into ``directory`` (default :func:`output_dir`), one object per line,
        and return its path. Without records nothing is written (``None``). Never deletes other files."""
        if not self.records:
            return None
        directory = output_dir() if directory is None else directory
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / self.path
        lines = "".join(json.dumps(record.to_json(), sort_keys=True) + "\n" for record in self.records)
        target.write_text(lines, encoding="utf-8")
        return target


def worker_id(config: object) -> str:
    """The xdist worker ID (``gw0``, ...) on a worker, else ``"main"`` (controller or non-xdist run)."""
    workerinput = getattr(config, "workerinput", None)
    if isinstance(workerinput, Mapping):
        return str(workerinput.get("workerid", "main"))
    return "main"


def is_worker(config: object) -> bool:
    """Whether this process is an xdist worker (workers never clean up)."""
    return getattr(config, "workerinput", None) is not None


def recording_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Recording is on unless ``PETSTORE_COVERAGE`` is ``0`` (also ``false``/``no``/``off``)."""
    value = (os.environ if environ is None else environ).get(ENV_SWITCH, "1")
    return value.strip().lower() not in {"0", "false", "no", "off"}


def output_dir(environ: Mapping[str, str] | None = None) -> Path:
    """``PETSTORE_COVERAGE_DIR`` if set, else :data:`OUTPUT_DIR` (``reports/coverage/`` in the repo)."""
    value = (os.environ if environ is None else environ).get(ENV_DIR, "").strip()
    return Path(value) if value else OUTPUT_DIR


def reset_output_dir(config: object, directory: Path | None = None) -> bool:
    """At session start: on the controller (or without xdist) delete the files in ``directory`` (default
    :func:`output_dir`: the previous raw files and report) and create it. On a worker do nothing.
    Returns whether the directory was emptied."""
    if is_worker(config):
        return False
    directory = output_dir() if directory is None else directory
    if directory.exists():
        for entry in directory.iterdir():
            if entry.is_file() or entry.is_symlink():
                entry.unlink()
    directory.mkdir(parents=True, exist_ok=True)
    return True


def allure_id_of(item: object) -> str | None:
    """The first ``@allure.id("...")`` on a pytest item (allure-pytest stores it as an ``allure_label``
    mark with ``label_type="as_id"``), or ``None``."""
    iter_markers = getattr(item, "iter_markers", None)
    if iter_markers is None:
        return None
    for mark in iter_markers(name="allure_label"):
        if mark.kwargs.get("label_type") == "as_id" and mark.args:
            return str(mark.args[0])
    return None


def read_raw_files(directory: Path) -> tuple[list[Path], list[RecordedCall]]:
    """The ``raw-*.jsonl`` files in ``directory`` that hold records (sorted) and those records. Blank lines
    and empty files (e.g. from runs before empty files were skipped) are ignored silently."""
    candidates = sorted(directory.glob(f"{RAW_PREFIX}*{RAW_SUFFIX}")) if directory.is_dir() else []
    files: list[Path] = []
    records: list[RecordedCall] = []
    for path in candidates:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if lines:
            files.append(path)
            records.extend(RecordedCall.from_json(json.loads(line)) for line in lines)
    return files, records
