"""A Client's data files, as Setup changes them: the Fact sheet, the do-not-contact list, and each
inbox date's business list, Fact changes and replies.

Every save is checked first by the readers a run uses, on a copy of the Client's files with the
change made, and writes nothing if they refuse it: the ClientFolderError raised names the
Client's own file and the cause a run would stop with. Saves never touch memory, the Outbox file,
alerts or reports.
"""

import csv
import io
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path

from outreach.client import (
    ALERTS_DIR,
    DO_NOT_CONTACT_FILE,
    FACT_CHANGES_FILE,
    FACT_SHEET_FILE,
    INBOX_DIR,
    OUTBOX_FILE,
    PROSPECTS_FILE,
    REPLIES_FILE,
    REPORTS_DIR,
    ClientFolderError,
    read_do_not_contact_list,
    read_fact_sheet_in_force,
    read_inbox_dates,
    read_inbox_files,
    read_rules,
)
from outreach.domain import RefusedError, RunStatus
from outreach.memory import DATABASE_FILE
from outreach.reads import list_runs
from outreach.simulation import changing_files


class InboxFile(StrEnum):
    """One of an inbox date's files, named as Setup names it."""

    #: The day's Prospects, in the columns the Client's rules map.
    BUSINESS_LIST = "business list"
    #: Facts changed from that date on.
    FACT_CHANGES = "fact changes"
    REPLIES = "replies"


#: The file in an inbox folder that holds each.
_INBOX_FILE_NAMES = {
    InboxFile.BUSINESS_LIST: PROSPECTS_FILE,
    InboxFile.FACT_CHANGES: FACT_CHANGES_FILE,
    InboxFile.REPLIES: REPLIES_FILE,
}


@dataclass(frozen=True)
class DataFile:
    """One of the Client's data files as it stands."""

    #: Word for word.
    text: str
    #: How many rows it has under its header; None when it does not read as CSV.
    rows: int | None


@dataclass(frozen=True)
class InboxDay:
    """One inbox date and the files it has."""

    run_date: date
    #: Whether a run has decided from it, so its files can no longer change.
    already_run: bool
    #: Only the files it has, in the order of InboxFile.
    files: dict[InboxFile, DataFile]


@dataclass(frozen=True)
class DataFiles:
    """The Client's data files, as Setup edits them."""

    #: The Fact sheet file as supplied, with no Fact change applied. None when it is missing.
    fact_sheet: DataFile | None
    #: None when it is missing.
    do_not_contact_list: DataFile | None
    #: Oldest first.
    inbox_days: tuple[InboxDay, ...]
    #: The date a new inbox date starts at: the day after the last. None with no inbox dates.
    new_date: date | None


#: What runs and approvals write into a Client folder: never copied to check a change.
_WRITTEN_BY_RUNS = shutil.ignore_patterns(f"{DATABASE_FILE}*", ALERTS_DIR, REPORTS_DIR, OUTBOX_FILE)


def read_data_files(client_folder: Path) -> DataFiles:
    """The Client's Fact sheet, do-not-contact list and inbox dates, read fresh, each file word
    for word with its count of rows. Reading changes nothing, and makes no memory where there
    is none."""
    dates = read_inbox_dates(client_folder)
    run = _dates_run(client_folder)
    return DataFiles(
        fact_sheet=_data_file(client_folder / FACT_SHEET_FILE),
        do_not_contact_list=_data_file(client_folder / DO_NOT_CONTACT_FILE),
        inbox_days=tuple(
            InboxDay(
                run_date=day,
                already_run=day in run,
                files={
                    file: data
                    for file, name in _INBOX_FILE_NAMES.items()
                    if (data := _data_file(client_folder / INBOX_DIR / day.isoformat() / name))
                },
            )
            for day in dates
        ),
        new_date=dates[-1] + timedelta(days=1) if dates else None,
    )


def save_fact_sheet(client_folder: Path, text: str) -> None:
    """Replace the Client's Fact sheet file with ``text``, word for word, once the readers a run
    uses accept it with every inbox date's Fact changes applied.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with;
    refused while a run of the Client is going.
    """
    _replace(
        client_folder,
        FACT_SHEET_FILE,
        text,
        lambda staged: read_fact_sheet_in_force(staged, date.max),
    )


def save_do_not_contact_list(client_folder: Path, text: str) -> None:
    """Replace the Client's do-not-contact list with ``text``, word for word, once the reader a
    run uses accepts it.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with;
    refused while a run of the Client is going.
    """
    _replace(client_folder, DO_NOT_CONTACT_FILE, text, read_do_not_contact_list)


def save_inbox_date(
    client_folder: Path, run_date: date, files: Mapping[InboxFile, str | None]
) -> None:
    """Change the files of the Client's inbox for ``run_date``, adding the date if it has none:
    each file given text is replaced by it whole, word for word; each given None is removed; the
    rest are kept. The date is checked as a run of it reads it: the business list with the
    column mapping of the Client's rules, the replies, and any Fact changes given against the
    Fact sheet.

    A date left with none of its files is removed, so it is no longer an inbox date.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with.
    Refused, with the reason, when a run has decided from the date ("Already run: Start over
    first"), when a new date is given no file, and while a run of the Client is going.
    """
    day = Path(INBOX_DIR) / run_date.isoformat()
    changes = {day / _INBOX_FILE_NAMES[file]: text for file, text in files.items()}

    def check(staged: Path) -> None:
        read_inbox_files(staged, read_rules(staged).columns, run_date)
        if files.get(InboxFile.FACT_CHANGES) is not None:
            read_fact_sheet_in_force(staged, date.max)

    with changing_files(client_folder):
        if run_date in _dates_run(client_folder):
            raise RefusedError("Already run: Start over first")
        if not (client_folder / day).is_dir() and all(text is None for text in files.values()):
            raise RefusedError(
                f"Give {run_date.isoformat()} at least one of a business list, Fact changes "
                "and replies"
            )
        _change(client_folder, changes, check)
        folder = client_folder / day
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def _data_file(path: Path) -> DataFile | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        records = [record for record in csv.reader(io.StringIO(text), strict=True) if record]
    except csv.Error:
        return DataFile(text=text, rows=None)
    return DataFile(text=text, rows=max(len(records) - 1, 0))


def _dates_run(client_folder: Path) -> set[date]:
    """Each date a run has decided from: every run's but a stopped one's, which decided
    nothing. Memory is only read, and not made when there is none."""
    if not (client_folder / DATABASE_FILE).is_file():
        return set()
    return {run.run_date for run in list_runs(client_folder) if run.status is not RunStatus.STOPPED}


def _replace(client_folder: Path, file: str, text: str, check: Callable[[Path], object]) -> None:
    """Replace one of the Client's files with ``text`` once ``check``, given a copy of the
    Client's files with the change made, accepts it."""
    with changing_files(client_folder):
        _change(client_folder, {Path(file): text}, check)


def _change(
    client_folder: Path, changes: Mapping[Path, str | None], check: Callable[[Path], object]
) -> None:
    """Make ``changes`` to the Client's files (by path within the folder: text replaces a file
    whole, None removes it) once ``check``, given a copy of the Client's files with them made,
    accepts them."""
    with _staged(client_folder) as staged:
        _make(staged, changes)
        check(staged)
    _make(client_folder, changes)


def _make(folder: Path, changes: Mapping[Path, str | None]) -> None:
    for file, text in changes.items():
        if text is None:
            (folder / file).unlink(missing_ok=True)
        else:
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            _write(folder / file, text)


@contextmanager
def _staged(client_folder: Path) -> Iterator[Path]:
    """A copy of the Client's own files in a temporary folder, to make a change in and read back
    with the readers a run uses. A ClientFolderError raised in the block names the Client's own
    file, not the copy's."""
    with tempfile.TemporaryDirectory(prefix="outreach-") as scratch:
        staged = Path(scratch) / client_folder.name
        shutil.copytree(client_folder, staged, ignore=_WRITTEN_BY_RUNS)
        try:
            yield staged
        except ClientFolderError as error:
            raise ClientFolderError(
                client_folder / error.path.relative_to(staged), error.cause
            ) from None


def _write(path: Path, text: str) -> None:
    """Write a file whole, exactly as given, so it is never left half-written."""
    saving = path.with_name(f"{path.name}.saving")
    saving.write_text(text, encoding="utf-8", newline="")
    saving.replace(path)
