"""Write the API's OpenAPI document to ``dashboard/openapi.json``.

Usage: ``uv run scripts/export_openapi.py``, then ``npm run api:types`` in ``dashboard/`` to
regenerate the dashboard's TypeScript types from it. No server is started.
"""

import sys

from dashboard_tools import write_openapi


def main() -> int:
    write_openapi()
    return 0


if __name__ == "__main__":
    sys.exit(main())
