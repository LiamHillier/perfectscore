"""Where the project's own files are, and how a path is shown in alerts and reports."""

from pathlib import Path

#: The project's folder: the one holding ``src``.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: The project's clients folder, wherever a command is run from.
CLIENTS_DIR = PROJECT_ROOT / "clients"

#: The project's environment file: the API key, each role's model and prices, and how a run
#: opens its Hand-offs.
ENV_FILE = PROJECT_ROOT / ".env"


def shown_path(path: Path, within: Path | None = None) -> str:
    """A path as alerts and reports show it: from the project's folder, with forward slashes,
    when it is inside it, such as ``clients/perfect-score/fact-sheet.csv``; otherwise in full.
    Given a Client's folder as ``within``, a file inside it is shown from there instead, as the
    dashboard shows a Client's own files, such as ``inbox/2027-02-08/prospects.csv``."""
    resolved = path.resolve()
    for folder in (within, PROJECT_ROOT):
        if folder is not None and resolved.is_relative_to(folder.resolve()):
            return resolved.relative_to(folder.resolve()).as_posix()
    return str(path)
