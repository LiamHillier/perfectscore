"""Write the API's OpenAPI document to ``dashboard/openapi.json``.

Usage: ``uv run scripts/export_openapi.py``, then ``npm run api:types`` in ``dashboard/`` to
regenerate the dashboard's TypeScript types from it. No server is started.
"""

import sys

from outreach.api import OPENAPI_FILE, openapi_document


def main() -> int:
    OPENAPI_FILE.write_text(openapi_document(), encoding="utf-8", newline="\n")
    sys.stdout.write(f"wrote {OPENAPI_FILE}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
