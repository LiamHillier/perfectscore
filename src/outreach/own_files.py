"""A Client's own files: what a person writes in a Client's folder and a run reads. Where each is in
the folder, the one way any of them is read as text, the Client's inbox dates, and how one is
replaced whole.

Each kind of file has its own module, which reads it as a run does, gives the shape a person edits
it in, writes it with its standard comments, and says why it fails: ``identity_file``,
``rules_file``, ``skill_file``, and ``csv_files`` for the Fact sheet, the do-not-contact list and
the inbox dates' files. Every reader raises ClientFolderError naming the file and the cause a run
stops with, and nothing else.
"""

from datetime import date
from pathlib import Path

# The files of a Client folder.
IDENTITY_FILE = "identity.toml"
RULES_FILE = "rules.toml"
SKILL_FILE = "SKILL.md"
FACT_SHEET_FILE = "fact-sheet.csv"
DO_NOT_CONTACT_FILE = "do-not-contact.csv"
#: One folder per run date, named as the date is written: YYYY-MM-DD.
INBOX_DIR = "inbox"
#: What a person writes in a Client folder: everything a run reads, and nothing a run writes.
OWN_FILES = (IDENTITY_FILE, RULES_FILE, SKILL_FILE, FACT_SHEET_FILE, DO_NOT_CONTACT_FILE, INBOX_DIR)


class ClientFolderError(Exception):
    """A file in a Client folder is missing or invalid: ``path`` is the file, ``cause`` why."""

    def __init__(self, path: Path, cause: str) -> None:
        super().__init__(f"{path}: {cause}")
        self.path = path
        self.cause = cause


def require_client_folder(folder: Path) -> Path:
    """The folder, if it is there. Raises ClientFolderError naming it if not."""
    if not folder.is_dir():
        raise ClientFolderError(folder, "there is no Client folder here")
    return folder


def read_text(path: Path) -> str:
    """A Client file's text, as every reader of a Client file reads it: UTF-8, without a byte-order
    mark, each line ending as written. Raises ClientFolderError naming the file when it is
    missing, is not UTF-8 text, or cannot be read."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise ClientFolderError(path, "file is missing") from None
    except OSError as error:
        raise ClientFolderError(path, f"cannot be read: {error.strerror}") from None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ClientFolderError(path, "not UTF-8 text") from None


def shown_text(path: Path) -> str | None:
    """A Client file's text as it stands, to be seen and fixed even when a run would stop on it:
    each byte that is not UTF-8 replaced. None when it is missing or cannot be read."""
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None


def read_inbox_dates(folder: Path) -> tuple[date, ...]:
    """The Client's inbox dates, oldest first: each folder in its inbox named as its date is
    written, YYYY-MM-DD. Nothing else there is an inbox date, and no file in it is ever read."""
    inbox = folder / INBOX_DIR
    if not inbox.is_dir():
        return ()
    return tuple(sorted(dated for day in inbox.iterdir() if (dated := _inbox_date(day))))


def inbox_folder(folder: Path, run_date: date) -> Path:
    """The inbox folder of a run date, whether or not the Client has it."""
    return folder / INBOX_DIR / run_date.isoformat()


def _inbox_date(day: Path) -> date | None:
    """The date an inbox folder is named as, written exactly as :func:`inbox_folder` writes it."""
    if not day.is_dir():
        return None
    try:
        dated = date.fromisoformat(day.name)
    except ValueError:
        return None
    return dated if dated.isoformat() == day.name else None


def replace_file(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole and exactly as given, or leave the file as it was: it is
    written beside the file first and then renamed over it, so nothing ever reads it
    half-written."""
    written = path.with_name(f"{path.name}.saving")
    try:
        written.write_text(text, encoding="utf-8", newline="")
        written.replace(path)
    finally:
        written.unlink(missing_ok=True)
