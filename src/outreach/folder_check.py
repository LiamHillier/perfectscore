"""The check of a Client folder: every file in it a run would stop on, by the part of the Client it
is and its path within the folder, with the cause the run's alert would give. Setup shows what it
finds, every save is refused by it, and New Client is checked by it, so all three say what a run
says.

It reads the folder exactly as runs do, with each kind of file's own reader, by two rules:

- **As at the last date.** The Fact sheet is read with every Fact change in the folder applied, as
  the run of the last inbox date reads it: a Fact changes file is read by the run of its date and
  by every run after it.
- **The inbox dates still to be read.** Each inbox date no run has decided from has its business
  list, read with the rules' column mapping, and its replies checked. A date a run has decided
  from does not: its run read its files, they no longer change from Setup ("Already run"), and the
  rules may change after it without its list having to fit them. Its Fact changes are still
  checked, by the first rule.

A part's file that fails hides nothing else: a business list is still read without the column
mapping while the rules fail, and every other part is read whatever fails.
"""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import partial
from pathlib import Path

from outreach.csv_files import (
    FACT_CHANGES_FILE,
    PROSPECTS_FILE,
    read_business_list,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_replies,
)
from outreach.identity_file import read_identity
from outreach.own_files import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    IDENTITY_FILE,
    INBOX_DIR,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    read_inbox_dates,
)
from outreach.rules_file import read_rules
from outreach.skill_file import read_skill


class ClientPart(StrEnum):
    """A part of a Client, as Setup and New Client show it: each read from its own file or files,
    and a new Client's folder name."""

    #: The name of a new Client's folder in the clients folder.
    FOLDER = "folder"
    IDENTITY = "identity"
    SKILL = "skill"
    RULES = "rules"
    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"
    #: Every inbox date's business list, Fact changes and replies.
    INBOX = "inbox"


#: The file each part is that is one file, by its path within the Client's folder. The inbox is
#: every file in an inbox date's folder, and the folder is a name, not a file.
PART_FILES = {
    ClientPart.IDENTITY: IDENTITY_FILE,
    ClientPart.SKILL: SKILL_FILE,
    ClientPart.RULES: RULES_FILE,
    ClientPart.FACT_SHEET: FACT_SHEET_FILE,
    ClientPart.DO_NOT_CONTACT_LIST: DO_NOT_CONTACT_FILE,
}


def part_of(file: str) -> ClientPart:
    """The part a Client's own file is, by its path within the Client's folder."""
    for part, name in PART_FILES.items():
        if file == name:
            return part
    if file.startswith(f"{INBOX_DIR}/"):
        return ClientPart.INBOX
    raise ValueError(f"{file} is not one of a Client's own files")


@dataclass(frozen=True)
class FolderProblem:
    """A file a run would stop on: the part of the Client it is, the file by its path within the
    Client's folder, and the cause the run's alert gives."""

    part: ClientPart
    file: str
    cause: str
    #: The part whose file it was read with, when the cause may lie there instead: the rules,
    #: for a business list that lacks a column they map. None otherwise.
    read_with: ClientPart | None = None


def check_folder(folder: Path, decided: Collection[date] = ()) -> tuple[FolderProblem, ...]:
    """Every file in the Client folder ``folder`` a run would stop on, read by the module's two
    rules, in the order of ClientPart and then as found; none when every run still to come would
    read them all. ``decided`` holds the dates a run has decided from; give the Client's own,
    from its memory, when ``folder`` is a candidate of its files. Writes nothing."""
    problems: list[FolderProblem] = []

    def read[T](reader: Callable[[], T], read_with: ClientPart | None = None) -> T | None:
        try:
            return reader()
        except ClientFolderError as error:
            file = error.path.relative_to(folder).as_posix()
            problems.append(FolderProblem(part_of(file), file, error.cause, read_with))
            return None

    read(partial(read_identity, folder))
    read(partial(read_skill, folder))
    rules = read(partial(read_rules, folder))
    if read(partial(read_fact_sheet, folder)) is not None:
        read(partial(read_fact_sheet_in_force, folder, date.max))
    read(partial(read_do_not_contact_list, folder))
    for run_date in read_inbox_dates(folder):
        if run_date in decided:
            continue
        listed = read(partial(read_business_list, folder, {}, run_date))
        if listed is not None and rules is not None:
            read(partial(read_business_list, folder, rules.columns, run_date), ClientPart.RULES)
        read(partial(read_replies, folder, run_date))
    order = list(ClientPart)
    return tuple(sorted(problems, key=lambda problem: order.index(problem.part)))


#: An inbox file's name -> the file of the Client's it is read with.
_READ_WITH = {PROSPECTS_FILE: RULES_FILE, FACT_CHANGES_FILE: FACT_SHEET_FILE}


def refusal(
    before: Sequence[FolderProblem], after: Sequence[FolderProblem], written: Collection[str]
) -> FolderProblem | None:
    """Why a change to a Client's own files is refused, if it is: of the problems the check
    finds with the change made (``after``), the first that is in a file the change writes, or in
    the file one of those is read with (the rules, for a business list; the Fact sheet, for Fact
    changes), or that the Client's folder did not have, by file and cause, before it
    (``before``). None when the change can be made: it leaves the Client no worse than it was."""
    held = set(written) | {
        _READ_WITH[name]
        for file in written
        if file.startswith(f"{INBOX_DIR}/") and (name := file.rsplit("/", 1)[-1]) in _READ_WITH
    }
    had = {(problem.file, problem.cause) for problem in before}
    return next(
        (
            problem
            for problem in after
            if problem.file in held or (problem.file, problem.cause) not in had
        ),
        None,
    )
