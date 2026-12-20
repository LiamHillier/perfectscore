"""Run every check. Usage: ``uv run scripts/check.py``.

Python: lint, format, types and tests (the tests include the API and the committed OpenAPI
document). Dashboard: its TypeScript types are the ones generated from that document, it
typechecks, its smoke tests pass, and its committed built files are what a fresh build makes.
The dashboard checks need Node and npm; they install the dashboard's packages when missing.

Stops at the first check that fails and exits with its status. To rebuild the dashboard's
committed files, run ``uv run scripts/build_dashboard.py``.
"""

import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from dashboard_tools import DASHBOARD, files_under, npm

PYTHON_CHECKS = (
    ("ruff", "check", "."),
    ("ruff", "format", "--check", "."),
    ("mypy",),
    ("pytest",),
)

REBUILD = "run `uv run scripts/build_dashboard.py` and commit what it changes"


def main() -> int:
    for check in PYTHON_CHECKS:
        _heading(" ".join(check))
        status = subprocess.call([sys.executable, "-m", *check])  # noqa: S603 (fixed commands)
        if status != 0:
            return status
    dashboard_checks: tuple[tuple[str, Callable[[], None]], ...] = (
        ("dashboard: types generated from openapi.json", _types_are_generated),
        ("dashboard: tsc", lambda: npm("run", "typecheck")),
        ("dashboard: vitest", lambda: npm("test")),
        ("dashboard: committed build is current", _build_is_current),
    )
    for name, run_check in dashboard_checks:
        _heading(name)
        try:
            run_check()
        except subprocess.CalledProcessError as error:
            return error.returncode or 1
        except _StaleError as stale:
            sys.stderr.write(f"{stale}\n")
            return 1
    sys.stdout.write("\nAll checks passed.\n")
    return 0


class _StaleError(Exception):
    """A committed generated file is not what generating it again makes."""


def _types_are_generated() -> None:
    """The committed API types are exactly what openapi-typescript makes of openapi.json."""
    committed = DASHBOARD / "src" / "lib" / "api" / "schema.d.ts"
    with tempfile.TemporaryDirectory() as scratch:
        fresh = Path(scratch) / "schema.d.ts"
        npm("exec", "--", "openapi-typescript", "openapi.json", "-o", str(fresh))
        if _text(fresh) != _text(committed):
            raise _StaleError(f"{committed} is not generated from openapi.json: {REBUILD}")


def _build_is_current() -> None:
    """A fresh build of the dashboard makes exactly the committed dist/ and route tree."""
    route_tree = DASHBOARD / "src" / "routeTree.gen.ts"
    before = _text(route_tree)
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(scratch) / "dist"
        npm("exec", "--", "vite", "build", "--outDir", str(out), "--emptyOutDir", "-l", "warn")
        fresh, committed = files_under(out), files_under(DASHBOARD / "dist")
    if _text(route_tree) != before:
        raise _StaleError(f"{route_tree} was out of date and has been regenerated: {REBUILD}")
    if fresh != committed:
        differ = sorted(
            name
            for name in fresh.keys() | committed.keys()
            if fresh.get(name) != committed.get(name)
        )
        raise _StaleError(
            f"dashboard/dist differs from a fresh build in {', '.join(differ)}: {REBUILD}"
        )


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _heading(name: str) -> None:
    sys.stdout.write(f"\n== {name}\n")
    sys.stdout.flush()


if __name__ == "__main__":
    sys.exit(main())
