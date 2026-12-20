"""The dashboard's tooling, as `check.py`, `build_dashboard.py` and `export_openapi.py` run it."""

import shutil
import subprocess
import sys
from pathlib import Path

from outreach.api import OPENAPI_FILE, openapi_document

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"


def write_openapi() -> None:
    """Write the API's OpenAPI document to ``dashboard/openapi.json``, which the dashboard's
    TypeScript types are generated from. No server is started."""
    OPENAPI_FILE.write_text(openapi_document(), encoding="utf-8", newline="\n")
    sys.stdout.write(f"wrote {OPENAPI_FILE}\n")


def npm(*args: str) -> None:
    """Run npm in the dashboard folder, installing its packages first when they are missing.

    Raises CalledProcessError when npm fails.
    """
    executable = shutil.which("npm")
    if executable is None:
        raise SystemExit("npm was not found: install Node.js (see dashboard/package.json)")
    if not (DASHBOARD / "node_modules").is_dir():
        subprocess.run([executable, "ci"], cwd=DASHBOARD, check=True)  # noqa: S603 (fixed commands)
    subprocess.run([executable, *args], cwd=DASHBOARD, check=True)  # noqa: S603 (fixed commands)


def files_under(folder: Path) -> dict[str, bytes]:
    """Every file under a folder, by its path relative to the folder, with its bytes."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
