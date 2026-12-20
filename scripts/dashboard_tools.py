"""The dashboard's Node tooling, as `check.py` and `build_dashboard.py` run it."""

import shutil
import subprocess
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"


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
