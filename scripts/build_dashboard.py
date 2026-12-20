"""Rebuild the dashboard's committed files. Usage: ``uv run scripts/build_dashboard.py``.

Writes the API's OpenAPI document to ``dashboard/openapi.json``, generates the dashboard's
TypeScript types from it (``dashboard/src/lib/api/schema.d.ts``), and builds ``dashboard/dist``,
which ``outreach serve`` serves. Needs Node and npm only here, never at run time; it installs the
dashboard's packages first (``npm ci``) when they are missing. Commit what it changes.
"""

import subprocess
import sys

from dashboard_tools import DASHBOARD, npm, write_openapi


def main() -> int:
    write_openapi()
    try:
        npm("run", "api:types")
        npm("run", "build")
    except subprocess.CalledProcessError as error:
        return error.returncode
    sys.stdout.write(f"built {DASHBOARD / 'dist'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
