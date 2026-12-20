"""Where the project's own files are, and how a path is shown in alerts and reports."""

from pathlib import Path

#: The project's folder: the one holding ``src``.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: The project's clients folder, wherever a command is run from.
CLIENTS_DIR = PROJECT_ROOT / "clients"

#: The project's environment file: the API key, each role's model and prices, and how a run
#: opens its Hand-offs.
ENV_FILE = PROJECT_ROOT / ".env"


def shown_path(path: Path) -> str:
    """A path as alerts and reports show it: from the project's folder, with forward slashes,
    when it is inside it, such as ``clients/perfect-score/fact-sheet.csv``; otherwise in full."""
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(path)
