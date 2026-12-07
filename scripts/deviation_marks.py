"""The scenario IDs each deviation is linked from, derived from the collected test marks (M6.2 MIN-2).

Usage: ``uv run python scripts/deviation_marks.py [--check]``

Without options: print the collected DEV-ID -> scenario IDs table (``pytest --collect-only``; no SUT needed).
With ``--check``: compare it with ``docs/known-deviations.md`` (summary table and entries) and print every
difference. The logic is in :mod:`petstore.utils.deviation_marks`.

Exit codes: 0 = printed, or the document matches; 1 = differences; 2 = the collection failed.
"""

from __future__ import annotations

import argparse
import sys

from petstore.utils.deviation_marks import collect_marks, compare, documented, render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with docs/known-deviations.md")
    args = parser.parse_args(argv)
    try:
        marks = collect_marks()
    except RuntimeError as error:
        print(f"deviation_marks: {error}", file=sys.stderr)
        return 2
    if not args.check:
        print(render(marks))
        return 0
    problems = compare(documented(), marks)
    for problem in problems:
        print(problem)
    print(f"deviation_marks: {len(problems)} difference(s) with docs/known-deviations.md")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
