"""Build the API coverage report: ``reports/coverage/index.html``, ``coverage.json`` and ``summary.md``.

Run it with ``make coverage`` after a suite run (the ``api`` fixture records every call into
``reports/coverage/raw-*.jsonl``). The logic lives in :mod:`petstore.utils.coverage_report`, so mypy --strict
and the unit tests cover it.

Usage: ``python scripts/coverage_report.py [--fail-under-operations PCT] [--fail-under-responses PCT]
[--input-dir DIR] [--output-dir DIR] [--spec PATH]``

Exit codes: 0 = report written and thresholds met; 1 = a threshold was missed; 2 = no raw records.
"""

from __future__ import annotations

import sys

from petstore.utils.coverage_report import main

if __name__ == "__main__":
    sys.exit(main())
