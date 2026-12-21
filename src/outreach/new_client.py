"""Making a new Client: a whole Client folder written at once from its parts, as New Client on the
dashboard makes one.

The folder is the same plain files a hand-made Client has, with the same comments. Every part is
checked with the readers a run uses, in the folder as it will be, and the Client is made only
when every part passes: otherwise nothing is written, and each failing part is reported with the
cause a run would stop with. The folder is written into a hidden temporary folder beside where it
goes and renamed into place, so a Client is never half-made and never overwrites another.
"""

import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import partial
from pathlib import Path

from outreach.client import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    IDENTITY_FILE,
    INBOX_DIR,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    Rules,
    Skill,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_inbox_files,
    read_rules,
)
from outreach.client_setup import (
    SetupIdentity,
    SetupRules,
    checked_identity_text,
    checked_rules_text,
    checked_skill_text,
)
from outreach.clients_folder import ListedClient, list_clients
from outreach.data_files import INBOX_FILE_NAMES, InboxFile
from outreach.simulation import changing_files


class NewClientPart(StrEnum):
    """A part of a new Client, as New Client's review shows it."""

    #: The Client's folder name.
    FOLDER = "folder"
    IDENTITY = "identity"
    SKILL = "skill"
    RULES = "rules"
    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"
    #: The inbox dates' files.
    INBOX = "inbox"


@dataclass(frozen=True)
class NewInboxFile:
    """One of a new Client's inbox files: a business list, Fact changes or replies."""

    #: The run date it arrives on, which names its inbox folder. None until a person gives one;
    #: a Client is not made with a file that has none.
    run_date: date | None
    file: InboxFile
    #: Written word for word.
    text: str


@dataclass(frozen=True)
class NewClient:
    """Everything a new Client's folder is made from."""

    #: The folder's name in the clients folder: lower-case letters, digits and hyphens.
    folder: str
    identity: SetupIdentity
    skill: Skill
    rules: SetupRules
    #: The Fact sheet file's text, written word for word.
    fact_sheet: str
    #: The do-not-contact list's text, written word for word.
    do_not_contact_list: str
    inbox: tuple[NewInboxFile, ...] = ()


@dataclass(frozen=True)
class NewClientProblem:
    """Why a part of a new Client fails, with the cause a run would stop with."""

    part: NewClientPart
    cause: str
    #: The file it is in, by its path within the Client's folder. None for the folder's name and
    #: for an inbox file with no date.
    file: str | None = None
    #: For an inbox file: its place in the inbox files given, counted from 0.
    inbox_file: int | None = None


class NewClientRefusedError(Exception):
    """A new Client not made, because a part of it fails; nothing was written."""

    def __init__(self, problems: tuple[NewClientProblem, ...]) -> None:
        first = problems[0]
        where = f"{first.file}: " if first.file else ""
        more = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
        super().__init__(f"Not created: {where}{first.cause}{more}")
        self.problems = problems


def create_client(clients_dir: Path, new: NewClient) -> ListedClient:
    """Make a new Client folder in the clients folder from ``new``, and return it as the clients
    folder lists it.

    Every part is checked with the readers a run uses: the identity, the Skill and the rules as
    their files; the Fact sheet with every Fact change applied; the do-not-contact list; and each
    inbox date as a run of it reads it, with the rules' column mapping. Raises
    NewClientRefusedError, writing nothing, with every part that fails; also when the folder name
    is not new or not a name, an inbox file has no date, or a date has two files of one kind.
    Raises ClientFolderError when there is no clients folder.
    """
    if not clients_dir.is_dir():
        raise ClientFolderError(clients_dir, "there is no clients folder here")
    staging = Path(tempfile.mkdtemp(prefix=".new-client-", dir=clients_dir))
    try:
        problems = (*_folder_problems(clients_dir, new.folder), *_write_checked(staging, new))
        if problems:
            raise NewClientRefusedError(problems)
        target = clients_dir / new.folder
        with changing_files(target):
            if target.exists():
                raise NewClientRefusedError(_folder_problems(clients_dir, new.folder))
            staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return next(listed for listed in list_clients(clients_dir) if listed.client == new.folder)


#: A new Client's folder name.
_FOLDER_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _folder_problems(clients_dir: Path, folder: str) -> tuple[NewClientProblem, ...]:
    if not _FOLDER_NAME.fullmatch(folder) or len(folder) > 64:
        cause = "Give the folder a name of lower-case letters, digits and single hyphens"
    elif (clients_dir / folder).exists():
        cause = f"The clients folder already has {folder}: give the new Client another name"
    else:
        return ()
    return (NewClientProblem(NewClientPart.FOLDER, cause),)


#: What a date may hold only one of.
_TWO_OF = {
    InboxFile.BUSINESS_LIST: "two business lists",
    InboxFile.FACT_CHANGES: "two Fact changes files",
    InboxFile.REPLIES: "two replies files",
}


def _write_checked(folder: Path, new: NewClient) -> list[NewClientProblem]:
    """Write the new Client's files into ``folder`` and read each back with the reader a run
    uses. Returns every part that fails, in the order of NewClientPart."""
    problems: list[NewClientProblem] = []
    #: Which inbox file given each written inbox path holds.
    inbox_paths: dict[Path, int] = {}

    def check[T](part: NewClientPart, read: Callable[[], T]) -> T | None:
        try:
            return read()
        except ClientFolderError as error:
            index = inbox_paths.get(error.path)
            problems.append(
                NewClientProblem(
                    part=part if index is None else NewClientPart.INBOX,
                    cause=error.cause,
                    file=error.path.relative_to(folder).as_posix(),
                    inbox_file=index,
                )
            )
            return None

    def written(name: str, text: str) -> None:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    identity = new.identity
    check(
        NewClientPart.IDENTITY,
        lambda: written(IDENTITY_FILE, checked_identity_text(identity, folder / IDENTITY_FILE)),
    )
    check(
        NewClientPart.SKILL,
        lambda: written(SKILL_FILE, checked_skill_text(new.skill, folder / SKILL_FILE)),
    )

    def rules_as_read() -> Rules:
        # The rules file's heading names the Client, by its folder's name while it has none.
        name = identity.name.strip() or new.folder
        written(RULES_FILE, checked_rules_text(name, new.rules, folder / RULES_FILE))
        return read_rules(folder)

    rules = check(NewClientPart.RULES, rules_as_read)
    written(FACT_SHEET_FILE, new.fact_sheet)
    fact_sheet = check(NewClientPart.FACT_SHEET, lambda: read_fact_sheet(folder))
    written(DO_NOT_CONTACT_FILE, new.do_not_contact_list)
    check(NewClientPart.DO_NOT_CONTACT_LIST, lambda: read_do_not_contact_list(folder))

    dates = _write_inbox(new.inbox, problems, written)
    inbox_paths.update(
        {
            folder / INBOX_DIR / run_date.isoformat() / INBOX_FILE_NAMES[file]: index
            for (run_date, file), index in dates.items()
        }
    )
    if fact_sheet is not None:
        check(NewClientPart.FACT_SHEET, lambda: read_fact_sheet_in_force(folder, date.max))
    if rules is not None:
        columns = rules.columns
        for run_date in sorted({run_date for run_date, _ in dates}):
            check(NewClientPart.INBOX, partial(read_inbox_files, folder, columns, run_date))
    return problems


def _write_inbox(
    inbox: tuple[NewInboxFile, ...],
    problems: list[NewClientProblem],
    written: Callable[[str, str], None],
) -> dict[tuple[date, InboxFile], int]:
    """Write each dated inbox file, and report each with no date and each second file of a kind
    on one date, which are not written. Returns which inbox file given each written one is."""
    dates: dict[tuple[date, InboxFile], int] = {}
    for index, given in enumerate(inbox):
        if given.run_date is None:
            cause = "It has no date: give the date it arrives on"
        elif (key := (given.run_date, given.file)) in dates:
            cause = (
                f"{given.run_date.isoformat()} has {_TWO_OF[given.file]}: change the date of one"
            )
        else:
            dates[key] = index
            day = given.run_date.isoformat()
            written(f"{INBOX_DIR}/{day}/{INBOX_FILE_NAMES[given.file]}", given.text)
            continue
        problems.append(NewClientProblem(NewClientPart.INBOX, cause, inbox_file=index))
    return dates
