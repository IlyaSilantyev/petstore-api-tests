"""Generate the pydantic models in ``src/petstore/models/_generated.py`` from ``openapi/swagger.json``.

Run it with ``make models``. The spec is Swagger 2.0, which datamodel-code-generator does not accept as
``openapi`` input, so this script copies the spec's ``definitions`` block verbatim into a JSON Schema
document (keeping the top-level ``definitions`` key, so ``$ref: #/definitions/X`` still resolves) and runs
the generator on it with ``--input-file-type jsonschema``. The output is then formatted with the project's
ruff configuration. The result is deterministic: the same spec and tool versions give the same bytes, which
``tests/unit/test_models.py`` checks.

Usage: ``python scripts/generate_models.py [--output PATH]``
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "openapi" / "swagger.json"
DEFAULT_OUTPUT = ROOT / "src" / "petstore" / "models" / "_generated.py"
# ruff resolves its configuration from this path, so formatting is the same wherever the output is written.
FORMAT_AS = DEFAULT_OUTPUT.relative_to(ROOT)

HEADER = (
    "# Generated from openapi/swagger.json by `make models` (scripts/generate_models.py).\n"
    "# Do not edit by hand: change the spec or the generator options and run `make models` again."
)

GENERATOR_OPTIONS: tuple[str, ...] = (
    "--input-file-type",
    "jsonschema",
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--target-python-version",
    "3.12",
    "--use-standard-collections",
    "--use-union-operator",
    "--use-annotated",
    "--field-constraints",
    "--snake-case-field",
    "--allow-population-by-field-name",
    "--use-specialized-enum",
    "--naming-strategy",
    "enclosing-model",
    "--skip-root-model",
    "--use-double-quotes",
    "--keep-model-order",
    "--disable-timestamp",
    "--formatters",
    "builtin",
    "--custom-file-header",
    HEADER,
)


def extract_schema(spec_path: Path) -> dict[str, object]:
    """Return a JSON Schema document holding the spec's ``definitions`` unchanged."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    return {"$schema": "http://json-schema.org/draft-04/schema#", "definitions": spec["definitions"]}


def run_generator(schema: dict[str, object]) -> str:
    """Run datamodel-code-generator on ``schema`` and return the unformatted module source."""
    with tempfile.TemporaryDirectory() as tmp:
        schema_path = Path(tmp) / "definitions.json"
        out_path = Path(tmp) / "_generated.py"
        schema_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "datamodel_code_generator",
                "--input",
                str(schema_path),
                "--output",
                str(out_path),
                *GENERATOR_OPTIONS,
            ],
            check=True,
        )
        return out_path.read_text(encoding="utf-8")


def ruff(args: list[str], source: str) -> str:
    """Pipe ``source`` through ruff using the project configuration."""
    result = subprocess.run(
        [sys.executable, "-m", "ruff", *args, "--stdin-filename", str(FORMAT_AS), "-"],
        input=source,
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    )
    return result.stdout


def generate(spec_path: Path = SPEC) -> str:
    """Return the formatted source of ``_generated.py`` for ``spec_path``."""
    source = run_generator(extract_schema(spec_path))
    source = ruff(["check", "--fix-only", "--exit-zero", "--quiet"], source)
    return ruff(["format", "--quiet"], source)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="where to write the module")
    args = parser.parse_args()
    output: Path = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(generate(), encoding="utf-8")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
