"""NFR-01: response times of the smoke suite, p95 under 800 ms on ``local`` (soft). Brief M4.3 item 3 and
``docs/test-cases/e2e-nfr.md`` (binding).

- **Population:** every attempt of every call a smoke test made itself, from the coverage raw files
  (``reports/coverage/raw-*.jsonl``, all xdist workers): factory (``setup``) and ``cleanup`` calls and calls
  outside a test are left out. The time is ``BaseClient``'s ``perf_counter`` time around ``send``
  (``CallRecord.attempts``); a retried 502/503/504 attempt is its own sample.
- **Statistic:** nearest-rank percentile (:func:`nearest_rank`) over all samples.
- **Verdict:** ``not applicable`` on any environment but ``local``; ``insufficient samples`` under
  :data:`MIN_SAMPLES`; else ``pass`` when p95 < :data:`THRESHOLD_MS`, ``breach`` otherwise.
- **Soft:** nothing here fails the run. ``tests/conftest.py`` prints the report in the terminal summary
  (a warning on a breach), writes it to ``reports/nfr/nfr-01.json`` (``"id": "NFR-01"``) and appends it to
  ``reports/nfr/history.jsonl``, and adds an Allure session result with the attachment
  ``NFR-01 response times``.
- **Q-16:** NFR-01 is a session report, not a test item, so the one-``@allure.id``-per-item rule is not
  involved; the ID lives in the JSON report and in the Allure result's ``as_id`` label.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from petstore.config import REPO_ROOT
from petstore.utils.coverage_recorder import RecordedCall

NFR_ID: Final = "NFR-01"
TITLE: Final = "Response time of the smoke suite: p95 under 800 ms locally (soft)"
ATTACHMENT_NAME: Final = "NFR-01 response times"
THRESHOLD_MS: Final = 800.0
PERCENTILE: Final = 95
MIN_SAMPLES: Final = 10
"""Fewer samples give no verdict (G4, M4.5: lowered from 20)."""
SLOWEST_SHOWN: Final = 5
LOCAL_ENV: Final = "local"
SMOKE_MARKEXPR: Final = "smoke"
OUTPUT_DIR: Final = REPO_ROOT / "reports" / "nfr"
ENV_DIR: Final = "PETSTORE_NFR_DIR"
"""Overrides :data:`OUTPUT_DIR` (the unit tests point it at a temporary directory)."""
REPORT_FILE: Final = "nfr-01.json"
HISTORY_FILE: Final = "history.jsonl"

PASS: Final = "pass"
BREACH: Final = "breach"
INSUFFICIENT: Final = "insufficient samples"
NOT_APPLICABLE: Final = "not applicable"


@dataclass(frozen=True, slots=True)
class Sample:
    """One attempt that got a response."""

    method: str
    path: str
    status: int
    ms: float

    @property
    def label(self) -> str:
        """``METHOD path-template -> status (ms)``."""
        return f"{self.method} {self.path} -> {self.status} ({self.ms:.0f} ms)"


def samples_from(records: Iterable[RecordedCall]) -> list[Sample]:
    """The NFR-01 population: one sample per attempt of each call made by a test itself."""
    return [
        Sample(record.call.method, record.call.path_template, status, ms)
        for record in records
        if record.node_id is not None and not record.setup and not record.cleanup
        for status, ms in record.call.attempts
    ]


def nearest_rank(values: Sequence[float], percentile: float) -> float:
    """The nearest-rank percentile: the value at rank ``ceil(p/100 * n)`` (1-based) of the sorted values."""
    if not values:
        raise ValueError("no values")
    if not 0 < percentile <= 100:
        raise ValueError("percentile must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(percentile / 100 * len(ordered))
    return ordered[max(rank, 1) - 1]


@dataclass(frozen=True, slots=True)
class NfrReport:
    """The NFR-01 result of one session."""

    env: str
    samples: tuple[Sample, ...]
    run_id: str = ""
    generated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    @property
    def count(self) -> int:
        return len(self.samples)

    def _stat(self, percentile: float) -> float | None:
        return nearest_rank([s.ms for s in self.samples], percentile) if self.samples else None

    @property
    def p50(self) -> float | None:
        return self._stat(50)

    @property
    def p95(self) -> float | None:
        return self._stat(PERCENTILE)

    @property
    def max(self) -> float | None:
        return self._stat(100)

    @property
    def slowest(self) -> tuple[Sample, ...]:
        return tuple(sorted(self.samples, key=lambda s: s.ms, reverse=True)[:SLOWEST_SHOWN])

    @property
    def verdict(self) -> str:
        if self.env != LOCAL_ENV:
            return NOT_APPLICABLE
        if self.count < MIN_SAMPLES:
            return INSUFFICIENT
        p95 = self.p95
        assert p95 is not None  # count >= MIN_SAMPLES > 0
        return PASS if p95 < THRESHOLD_MS else BREACH

    @property
    def message(self) -> str:
        """One line; a breach starts with ``NFR-01 soft breach:`` (the Allure category's pattern)."""
        p95 = "n/a" if self.p95 is None else f"{self.p95:.0f} ms"
        verdict = self.verdict
        if verdict == NOT_APPLICABLE:
            return (
                f"{NFR_ID} not applicable: env {self.env!r} (the threshold applies to local only); p95 {p95}"
            )
        if verdict == INSUFFICIENT:
            return f"{NFR_ID} insufficient samples: {self.count} < {MIN_SAMPLES}, no verdict; p95 {p95}"
        if verdict == PASS:
            return f"{NFR_ID} pass: p95 {p95} < {THRESHOLD_MS:.0f} ms over {self.count} samples"
        return (
            f"{NFR_ID} soft breach: p95 {p95} >= {THRESHOLD_MS:.0f} ms over {self.count} samples "
            "(soft: the run is not failed)"
        )

    @property
    def allure_status(self) -> str:
        """``passed``, ``failed`` (breach; the run still passes) or ``skipped`` (no verdict)."""
        return {PASS: "passed", BREACH: "failed"}.get(self.verdict, "skipped")

    def to_json(self) -> dict[str, Any]:
        def rounded(value: float | None) -> float | None:
            return None if value is None else round(value, 1)

        return {
            "id": NFR_ID,
            "title": TITLE,
            "generated_at": self.generated_at,
            "run_id": self.run_id,
            "env": self.env,
            "verdict": self.verdict,
            "message": self.message,
            "soft": True,
            "threshold_ms": THRESHOLD_MS,
            "statistic": f"p{PERCENTILE} nearest-rank",
            "min_samples": MIN_SAMPLES,
            "samples": self.count,
            "p50_ms": rounded(self.p50),
            "p95_ms": rounded(self.p95),
            "max_ms": rounded(self.max),
            "slowest": [s.label for s in self.slowest],
        }

    def render_text(self) -> str:
        """The attachment / terminal text."""

        def ms(value: float | None) -> str:
            return "n/a" if value is None else f"{value:.0f} ms"

        lines = [
            f"{NFR_ID}: {TITLE}",
            f"verdict: {self.verdict}",
            self.message,
            f"env: {self.env}   run id: {self.run_id or '-'}",
            f"samples: {self.count}   p50: {ms(self.p50)}   p95: {ms(self.p95)}   max: {ms(self.max)}",
            "slowest:",
            *(f"  {s.label}" for s in self.slowest),
        ]
        if not self.slowest:
            lines.append("  (none)")
        return "\n".join(lines)


def build_report(records: Iterable[RecordedCall], env: str, run_id: str = "") -> NfrReport:
    return NfrReport(env=env, samples=tuple(samples_from(records)), run_id=run_id)


def output_dir(environ: Mapping[str, str] | None = None) -> Path:
    """``PETSTORE_NFR_DIR`` if set, else :data:`OUTPUT_DIR` (``reports/nfr/``)."""
    value = (os.environ if environ is None else environ).get(ENV_DIR, "").strip()
    return Path(value) if value else OUTPUT_DIR


def is_smoke_run(markexpr: str | None) -> bool:
    """NFR-01 measures a run selected with ``-m smoke`` (exactly)."""
    return (markexpr or "").strip() == SMOKE_MARKEXPR


def write_report(report: NfrReport, directory: Path | None = None) -> Path:
    """Write ``nfr-01.json`` (replaced each run) and append one line to ``history.jsonl`` (the trend)."""
    directory = output_dir() if directory is None else directory
    directory.mkdir(parents=True, exist_ok=True)
    data = report.to_json()
    target = directory / REPORT_FILE
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    with (directory / HISTORY_FILE).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, sort_keys=True) + "\n")
    return target
