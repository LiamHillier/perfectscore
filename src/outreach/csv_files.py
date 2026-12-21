"""A Client's CSV files: the Fact sheet and the do-not-contact list, and each inbox date's business
list, Fact changes and replies. Each kind's name and header row, how a run reads it, and why a run
stops on it.

A person edits each as its text and it is written word for word, so a CSV file's text is both its
edit shape and what is written; read it with the reader of its kind to check it. An inbox file to
add is a ``NewInboxFile``: its text, its kind and the run date it arrives on.
"""

import csv
import io
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

from outreach.addresses import AddressProblem, read_domain
from outreach.domain import Fact, FactChange, FactSheet, Prospect, Reply
from outreach.own_files import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    INBOX_DIR,
    ClientFolderError,
    inbox_folder,
    read_inbox_dates,
    read_text,
    shown_text,
)

# The files of an inbox date's folder.
PROSPECTS_FILE = "prospects.csv"
REPLIES_FILE = "replies.csv"
#: Facts changed from that date on.
FACT_CHANGES_FILE = "fact-changes.csv"

# The columns of each data file whose columns are the same for every Client. A Prospect list's
# are the Client's own, mapped by its rules file.
FACT_SHEET_COLUMNS = ("fact", "detail")
FACT_CHANGES_COLUMNS = ("fact", "new detail")
#: The second, the date each was added, is optional.
DO_NOT_CONTACT_COLUMNS = ("email_domain", "added")
REPLY_COLUMNS = ("thread", "received_at", "message")


class InboxFile(StrEnum):
    """One of an inbox date's files, named as Setup names it."""

    #: The day's Prospects, in the columns the Client's rules map.
    BUSINESS_LIST = "business list"
    #: Facts changed from that date on.
    FACT_CHANGES = "fact changes"
    REPLIES = "replies"


class UndatedFile(StrEnum):
    """One of a Client's data files that belongs to no inbox date."""

    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"


@dataclass(frozen=True)
class DataFileFormat:
    """How one kind of a Client's data file is written."""

    kind: InboxFile | UndatedFile
    #: The file's name: in the Client's folder, or in an inbox date's folder for an inbox file.
    name: str
    #: The header row every Client's file of the kind has; None for a business list, whose
    #: columns are the Client's own.
    header: str | None


#: Every kind of data file a Client has, in the order Setup shows them.
DATA_FILES = (
    DataFileFormat(UndatedFile.FACT_SHEET, FACT_SHEET_FILE, ",".join(FACT_SHEET_COLUMNS)),
    DataFileFormat(
        UndatedFile.DO_NOT_CONTACT_LIST, DO_NOT_CONTACT_FILE, ",".join(DO_NOT_CONTACT_COLUMNS)
    ),
    DataFileFormat(InboxFile.BUSINESS_LIST, PROSPECTS_FILE, None),
    DataFileFormat(InboxFile.FACT_CHANGES, FACT_CHANGES_FILE, ",".join(FACT_CHANGES_COLUMNS)),
    DataFileFormat(InboxFile.REPLIES, REPLIES_FILE, ",".join(REPLY_COLUMNS)),
)


def data_file_format(kind: InboxFile | UndatedFile) -> DataFileFormat:
    """How a data file of the kind is written."""
    return next(written for written in DATA_FILES if written.kind == kind)


def inbox_file_path(run_date: date, file: InboxFile) -> str:
    """Where an inbox date's file is, within the Client's folder, such as
    ``inbox/2026-12-21/prospects.csv``."""
    return f"{INBOX_DIR}/{run_date.isoformat()}/{data_file_format(file).name}"


# --- The Fact sheet and Fact changes ---------------------------------------------------------


def read_fact_sheet(folder: Path) -> dict[str, str]:
    """The Client's Fact sheet, read fresh from its file: Fact name -> detail, in file order.

    Raises ClientFolderError when it cannot be read as text, is empty, does not parse or has no
    Facts, naming the cause. Nothing else stands in for it: there is no fallback to Facts
    remembered from a run.
    """
    path = folder / FACT_SHEET_FILE
    text = read_text(path)
    if not text.strip():
        raise ClientFolderError(path, "file is empty")
    facts = _parse_facts(text, path, FACT_SHEET_COLUMNS)
    if not facts:
        raise ClientFolderError(path, "file has no Facts")
    return facts


def read_fact_sheet_in_force(folder: Path, run_date: date) -> FactSheet:
    """The effective Fact sheet for a run date: the Fact sheet file, read fresh by
    :func:`read_fact_sheet`, with the Fact changes of every inbox date on or before the run date
    applied in date order, and in file order within a date. The Fact sheet file is never
    rewritten.

    The Facts in force are this as at the Client's latest run date: what approval checks a Draft
    against, what drafting from Guidance writes from, and what Setup shows. A run reads it as at
    the later of its own run date and the Client's latest run date, so a Fact change a run has
    applied stays applied: a missed earlier date run after a later one works from the newest
    Facts already in force, never from a detail a Fact change has replaced.

    Raises ClientFolderError as :func:`read_fact_sheet` does, and when a Fact changes file
    cannot be used: one that cannot be read as text, does not parse, or changes a Fact the Fact
    sheet does not have.
    """
    facts = {name: Fact(name, detail) for name, detail in read_fact_sheet(folder).items()}
    changes = []
    for dated in read_inbox_dates(folder):
        path = inbox_folder(folder, dated) / FACT_CHANGES_FILE
        if dated > run_date or not path.is_file():
            continue
        text = read_text(path)
        if not text.strip():
            continue
        for name, detail in _parse_facts(text, path, FACT_CHANGES_COLUMNS).items():
            if name not in facts:
                raise ClientFolderError(
                    path, f"changes the Fact {name!r}, which the Fact sheet does not have"
                )
            was = facts[name].detail
            changes.append(FactChange(dated=dated, fact=name, detail=detail, was=was))
            facts[name] = Fact(name, detail, changed_on=dated, was=was)
    return FactSheet(facts=tuple(facts.values()), changes=tuple(changes))


def _parse_facts(text: str, path: Path, columns: tuple[str, str]) -> dict[str, str]:
    """Every Fact named in the first of ``columns`` with its detail in the second, refusing
    anything that would lose or blur one: a detail cut short by an unquoted comma, a blank name
    or detail, or a Fact given twice."""
    fact_column, detail_column = columns
    reader = csv.DictReader(io.StringIO(text), strict=True)
    facts: dict[str, str] = {}
    try:
        header = reader.fieldnames or []
        missing = [column for column in columns if column not in header]
        if missing:
            raise ClientFolderError(path, f"no column {', '.join(map(repr, missing))}")
        for row in reader:
            line = reader.line_num
            if None in row:
                raise ClientFolderError(
                    path,
                    f"line {line} has more fields than the header; "
                    "a detail holding a comma must be in double quotes",
                )
            name, detail = (row[fact_column] or "").strip(), (row[detail_column] or "").strip()
            if not name:
                raise ClientFolderError(path, f"line {line} has no fact")
            if not detail:
                raise ClientFolderError(path, f"line {line} has no {detail_column}")
            if name in facts:
                raise ClientFolderError(path, f"line {line} repeats the Fact {name!r}")
            facts[name] = detail
    except csv.Error as error:
        raise ClientFolderError(path, f"not valid CSV: line {reader.line_num}: {error}") from None
    return facts


# --- The do-not-contact list -----------------------------------------------------------------


@dataclass(frozen=True)
class DoNotContactEntry:
    """One Business on the do-not-contact list, by its lower-cased email domain. The domain
    stands for its subdomains too, and for the domains it is a subdomain of: they are the same
    Business."""

    domain: str
    #: When it was added, from the list's optional ``added`` column (YYYY-MM-DD). None when the
    #: list gives no date, or one that is not a date.
    added: date | None


def read_do_not_contact(folder: Path) -> frozenset[str]:
    """The lower-cased email domains on the Client's do-not-contact list, read fresh."""
    return frozenset(entry.domain for entry in read_do_not_contact_list(folder))


def read_do_not_contact_list(folder: Path) -> tuple[DoNotContactEntry, ...]:
    """The Client's do-not-contact list, read fresh, in file order. An entry may be a domain,
    ``@domain`` or an email address: each counts as its domain, as addresses.py reads one. A
    blank entry is passed over.

    Raises ClientFolderError naming the problem when it cannot be read as text, has no
    ``email_domain`` column, or has an entry that names no one domain: one the list could not
    honour is never passed over."""
    path = folder / DO_NOT_CONTACT_FILE
    domain_column, added_column = DO_NOT_CONTACT_COLUMNS
    entries = []
    for row in _rows(read_text(path), path, [domain_column], optional=[added_column]):
        if not (written := row[domain_column].strip()):
            continue
        domain = read_domain(written)
        if domain is AddressProblem.SEVERAL:
            raise ClientFolderError(
                path, f'"{written}" holds more than one email address: give each its own row'
            )
        if isinstance(domain, AddressProblem):
            raise ClientFolderError(path, f'"{written}" is not an email domain or address')
        entries.append(DoNotContactEntry(domain=domain, added=_date_or_none(row[added_column])))
    return tuple(entries)


def _date_or_none(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


# --- The business list and the replies -------------------------------------------------------


def read_business_list(
    folder: Path, columns: Mapping[str, str], run_date: date
) -> tuple[Prospect, ...]:
    """The Prospects of a run date's business list, as a run reads them with the column mapping
    ``columns``; none when the date has no list. Raises ClientFolderError naming the list when
    it cannot be read as text, or lacks a column the mapping names."""
    path = inbox_folder(folder, run_date) / PROSPECTS_FILE
    if not path.exists():
        return ()
    rows = _rows(read_text(path), path, list(columns.values()))
    return tuple(Prospect({name: row[column] for name, column in columns.items()}) for row in rows)


def read_replies(folder: Path, run_date: date) -> tuple[Reply, ...]:
    """Every reply in a run date's replies file, in file order; none when the date has none. A
    repeat of a Thread and time is told apart by a number, so each reply has its own identifier.
    The message is the header's last column, so a message an export left unquoted is read whole:
    a row's fields beyond the header are the rest of its message, split at its commas.
    Raises ClientFolderError naming the file when it cannot be read as text, lacks a column, or
    gives a reply's time without its UTC offset."""
    path = inbox_folder(folder, run_date) / REPLIES_FILE
    if not path.exists():
        return ()
    replies = []
    seen: Counter[str] = Counter()
    message_column = REPLY_COLUMNS[-1]
    rows = _rows(read_text(path), path, list(REPLY_COLUMNS), rest_in=message_column)
    for number, row in enumerate(rows, 1):
        try:
            received_at = datetime.fromisoformat(row["received_at"])
        except ValueError:
            received_at = None
        if received_at is None or received_at.utcoffset() is None:
            raise ClientFolderError(
                path,
                f"reply {number}: received_at {row['received_at']!r} is not a date and time "
                "with its UTC offset, such as 2027-01-04T09:30+10:00",
            )
        key = f"{row['thread']} {row['received_at']}"
        seen[key] += 1
        replies.append(
            Reply(
                id=key if seen[key] == 1 else f"{key} #{seen[key]}",
                thread=row["thread"],
                received_at=received_at,
                message=row["message"],
            )
        )
    return tuple(replies)


def _rows(
    text: str,
    path: Path,
    columns: list[str],
    optional: Sequence[str] = (),
    rest_in: str | None = None,
) -> list[dict[str, str]]:
    """Every row of a CSV file's text, each value stripped. The named columns must be present;
    an optional column that is absent reads as blank.

    A row's fields beyond the header are left out, unless ``rest_in`` names the header's last
    column: then they are joined back into it with the commas they were split on, so a free-text
    last column with an unquoted comma is read whole."""
    reader = csv.DictReader(io.StringIO(text), restval="")
    header = reader.fieldnames or []
    missing = [column for column in columns if column not in header]
    if missing:
        raise ClientFolderError(path, f"no column {', '.join(map(repr, missing))}")
    last = rest_in if header and header[-1] == rest_in else None
    rows = []
    for row in reader:
        if last is not None and (rest := row.get(None)):
            row[last] = ",".join([row[last] or "", *rest])
        rows.append(
            {
                **{column: (row[column] or "").strip() for column in columns},
                **{column: (row.get(column) or "").strip() for column in optional},
            }
        )
    return rows


# --- As Setup shows them ---------------------------------------------------------------------


@dataclass(frozen=True)
class DataFile:
    """One of the Client's data files as it stands."""

    #: Word for word.
    text: str
    #: How many rows it has under its header; None when it does not read as CSV.
    rows: int | None


def read_data_file(path: Path) -> DataFile | None:
    """A data file of the Client's, word for word, with how many rows it has under its header;
    None when there is no such file. A file that is not UTF-8 is read with each bad byte
    replaced, so it can still be seen and replaced."""
    if not path.is_file() or (text := shown_text(path)) is None:
        return None
    try:
        records = [record for record in csv.reader(io.StringIO(text), strict=True) if record]
    except csv.Error:
        return DataFile(text=text, rows=None)
    return DataFile(text=text, rows=max(len(records) - 1, 0))


# --- Inbox files to add ----------------------------------------------------------------------


@dataclass(frozen=True)
class NewInboxFile:
    """An inbox file to add: a business list, Fact changes or replies, for one run date."""

    #: The run date it arrives on, which names its inbox folder. None until a person gives one;
    #: no file is written without one.
    run_date: date | None
    file: InboxFile
    #: Written word for word.
    text: str
    #: The day of the Brief it was read from, if it was; nothing is written from it.
    day: int | None = None
    #: The line over it in the Brief, such as its heading, if it was read from one; nothing is
    #: written from it.
    heading: str | None = None


#: How a date holding two files of one kind is said.
_TWO_FILES_OF_KIND = {
    InboxFile.BUSINESS_LIST: "two business lists",
    InboxFile.FACT_CHANGES: "two Fact changes files",
    InboxFile.REPLIES: "two replies files",
}


def already_an_inbox_date(run_date: date) -> str:
    """Why new files cannot be added on a date the Client already has."""
    return f"{run_date.isoformat()} is already an inbox date: change its files in its row"


def unwritable_inbox_files(files: Sequence[NewInboxFile]) -> dict[int, str]:
    """Why each inbox file that cannot be written cannot, by its place in ``files``: one with no
    date, and each after the first of its kind on one date."""
    problems: dict[int, str] = {}
    seen: set[tuple[date, InboxFile]] = set()
    for index, given in enumerate(files):
        if given.run_date is None:
            problems[index] = "It has no date: give the date it arrives on"
        elif (given.run_date, given.file) in seen:
            day = given.run_date.isoformat()
            problems[index] = f"{day} has {_TWO_FILES_OF_KIND[given.file]}: change the date of one"
        else:
            seen.add((given.run_date, given.file))
    return problems
