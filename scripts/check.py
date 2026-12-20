"""Run every check: lint, format, types and tests. Usage: ``uv run scripts/check.py``.

Stops at the first check that fails and exits with its status.
"""

import subprocess
import sys

CHECKS = (
    ("ruff", "check", "."),
    ("ruff", "format", "--check", "."),
    ("mypy",),
    ("pytest",),
)


def main() -> int:
    for check in CHECKS:
        sys.stdout.write(f"\n== {' '.join(check)}\n")
        sys.stdout.flush()
        status = subprocess.call([sys.executable, "-m", *check])  # noqa: S603 (fixed commands)
        if status != 0:
            return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
