"""A Client's data files, as Setup shows them: the Fact sheet, the do-not-contact list, and each
inbox date's business list, Fact changes and replies, each word for word; and later days pasted in
the Brief's shape, placed on dates before they are saved.

Reading and placing change nothing. Saving is ``client_files``'s: each save is checked first by
the check of a Client folder (``folder_check``).
"""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from outreach.brief import split_brief
from outreach.csv_files import (
    DataFile,
    InboxFile,
    NewInboxFile,
    UndatedFile,
    already_an_inbox_date,
    inbox_file_path,
    read_data_file,
    unwritable_inbox_files,
)
from outreach.memory import dates_decided
from outreach.own_files import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    read_inbox_dates,
    require_client_folder,
)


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


def read_data_files(client_folder: Path) -> DataFiles:
    """The Client's Fact sheet, do-not-contact list and inbox dates, read fresh, each file word
    for word with its count of rows. Reading changes nothing, and makes no memory where there
    is none."""
    folder = require_client_folder(client_folder)
    dates = read_inbox_dates(folder)
    decided = dates_decided(folder)
    return DataFiles(
        fact_sheet=read_data_file(folder / FACT_SHEET_FILE),
        do_not_contact_list=read_data_file(folder / DO_NOT_CONTACT_FILE),
        inbox_days=tuple(
            InboxDay(
                run_date=day,
                already_run=day in decided,
                files={
                    file: data
                    for file in InboxFile
                    if (data := read_data_file(folder / inbox_file_path(day, file)))
                },
            )
            for day in dates
        ),
        new_date=_after_the_last(dates),
    )


def _after_the_last(dates: tuple[date, ...]) -> date | None:
    """The day after the last of ``dates``: where a new inbox date starts."""
    return dates[-1] + timedelta(days=1) if dates else None


@dataclass(frozen=True)
class NotSaved:
    """Something pasted with later days that is not saved with them, and why."""

    #: The line of the pasted text it starts on, counted from 1.
    line: int
    why: str


@dataclass(frozen=True)
class PlacedFileProblem:
    """Why a placed file cannot be saved as it is placed."""

    #: Its place in the placed files, counted from 0.
    file: int
    cause: str


@dataclass(frozen=True)
class PlacedDays:
    """Later days pasted in the Brief's shape, placed on dates for a person to confirm or change
    before they are saved as new inbox dates."""

    #: Each day's business list, Fact changes and replies, word for word, in the order given.
    files: tuple[NewInboxFile, ...]
    #: What was pasted but is not saved from here, in the order given.
    not_saved: tuple[NotSaved, ...]
    #: Each placed file that cannot be saved on the date it is placed on, with why.
    problems: tuple[PlacedFileProblem, ...]


#: Why a file that belongs to no date is not saved with later days.
_UNDATED_NOT_SAVED = {
    UndatedFile.FACT_SHEET: "A Fact sheet: replace it in its own section",
    UndatedFile.DO_NOT_CONTACT_LIST: "A do-not-contact list: replace it in its own section",
}


def place_days(client_folder: Path, text: str) -> PlacedDays:
    """Later days of the Client's data, pasted in the Brief's shape, each CSV block placed by the
    same splitter as a whole Brief. A day the text gives no date for starts the day after the
    Client's last inbox date, each such day taking the next. A Fact sheet or do-not-contact list
    in the text is not saved from here, and nor is data the splitter cannot place. Each file that
    could not be saved where it is placed says why: one with no date, one on a date the Client
    already has, and each after the first of its kind on a date. Nothing is written."""
    folder = require_client_folder(client_folder)
    taken = read_inbox_dates(folder)
    split = split_brief(text, undated_from=_after_the_last(taken))
    files = tuple(
        NewInboxFile(block.run_date, block.kind, block.text, block.day, block.heading)
        for block in split.blocks
        if isinstance(block.kind, InboxFile)
    )
    not_saved = [
        NotSaved(block.line, _UNDATED_NOT_SAVED[block.kind])
        for block in split.blocks
        if isinstance(block.kind, UndatedFile)
    ]
    not_saved += [NotSaved(each.line, f"Not placed: {each.reason}") for each in split.unplaced]
    problems = unwritable_inbox_files(files)
    for index, given in enumerate(files):
        if given.run_date in taken and index not in problems:
            problems[index] = already_an_inbox_date(given.run_date)
    return PlacedDays(
        files=files,
        not_saved=tuple(sorted(not_saved, key=lambda each: each.line)),
        problems=tuple(
            PlacedFileProblem(index, cause) for index, cause in sorted(problems.items())
        ),
    )
