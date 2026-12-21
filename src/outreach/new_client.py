"""Making a new Client: a whole Client folder written at once from its parts, as New Client on the
dashboard makes one; and the review of a Brief that New Client starts from.

The folder is the same plain files a hand-made Client has, with the same comments. Every part is
checked with the readers a run uses, in the folder as it will be, and the Client is made only
when every part passes: otherwise nothing is written, and each failing part is reported with the
cause a run would stop with. The folder is made as a hidden candidate folder beside where it goes
and renamed into place, so a Client is never half-made and never overwrites another.

A Brief's review holds the new Client as a person checks it before Create. Its data always comes
from the Brief's CSV blocks, which code splits from it word for word; its rules, identity and
Skill are the Brief reader's proposal, or empty without one. A review writes nothing.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import partial
from pathlib import Path

from outreach.brief import UnplacedText, split_brief
from outreach.client_files import candidate_folder, check_rules, make_changes
from outreach.clients_folder import ListedClient, list_clients, require_clients_folder
from outreach.csv_files import (
    InboxFile,
    NewInboxFile,
    UndatedFile,
    data_file_format,
    inbox_file_path,
    read_business_list,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_replies,
    unwritable_inbox_files,
)
from outreach.identity_file import SetupIdentity, identity_file_text, read_identity
from outreach.model import Model, Usage
from outreach.own_files import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    IDENTITY_FILE,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
)
from outreach.roles import read_brief
from outreach.rules_file import REQUIRED_FIELDS, SetupColumn, SetupRules, rules_file_text
from outreach.simulation import changing_files
from outreach.skill_file import Skill, check_skill, skill_file_text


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
    require_clients_folder(clients_dir)
    with candidate_folder(inside=clients_dir) as candidate:
        problems = (*_folder_problems(clients_dir, new.folder), *_made_and_checked(candidate, new))
        if problems:
            raise NewClientRefusedError(problems)
        target = clients_dir / new.folder
        with changing_files(target):
            if target.exists():
                raise NewClientRefusedError(_folder_problems(clients_dir, new.folder))
            candidate.rename(target)
    return next(listed for listed in list_clients(clients_dir) if listed.client == new.folder)


def check_new_client(clients_dir: Path, new: NewClient) -> tuple[NewClientProblem, ...]:
    """Every part of ``new`` that Create would refuse, with the cause a run would stop with,
    checked exactly as :func:`create_client` checks it; none when it would make the Client.
    Nothing is written to the clients folder."""
    with candidate_folder() as candidate:
        return (*_folder_problems(clients_dir, new.folder), *_made_and_checked(candidate, new))


@dataclass(frozen=True)
class NewClientReview:
    """A new Client as New Client's review shows it, for a person to check and change before
    Create: its data from a Brief's CSV blocks, word for word, and its rules, identity and Skill
    as the Brief reader proposed them, or empty. Its folder is the person's to name."""

    client: NewClient
    #: The Brief's text that looks like data but was put in no file, each with why.
    unplaced: tuple[UnplacedText, ...]
    #: What a person should know about how the Brief was read, such as that it holds no
    #: do-not-contact list.
    notices: tuple[str, ...]
    #: Every part that fails, as Create checks it, its folder's name aside, each with the cause
    #: a run would stop with. None are given for a review with nothing proposed.
    problems: tuple[NewClientProblem, ...] = ()
    #: What reading the Brief cost: the model that answered, its tokens in and out, and their
    #: price. None when no model read it.
    usage: Usage | None = None


#: The notice for a Brief holding no do-not-contact list.
NO_DO_NOT_CONTACT_LIST = "No do-not-contact list found: the Client gets an empty one"


def review_brief(brief: str) -> NewClientReview:
    """The review of a Brief without the Brief reader: its data split from it by code, word for
    word, each day's file with the date the Brief gives it, and empty rules (the fields every
    Client maps, unmapped), identity and Skill. A Fact sheet or do-not-contact list the Brief does
    not hold is an empty file with its header, and a missing do-not-contact list is noticed. An
    empty Brief is an empty review. Code only: nothing is asked or written."""
    split = split_brief(brief)
    undated = {block.kind: block.text for block in split.blocks if block.day is None}
    notices = (
        (NO_DO_NOT_CONTACT_LIST,)
        if brief.strip() and UndatedFile.DO_NOT_CONTACT_LIST not in undated
        else ()
    )
    client = NewClient(
        folder="",
        identity=SetupIdentity(
            name="", sender_name="", sign_off="", unsubscribe_line="", first_email_subject=""
        ),
        skill=Skill(name="", description="", body=""),
        rules=SetupRules(columns=tuple(SetupColumn(field, "") for field in REQUIRED_FIELDS)),
        fact_sheet=undated.get(UndatedFile.FACT_SHEET, _empty(UndatedFile.FACT_SHEET)),
        do_not_contact_list=undated.get(
            UndatedFile.DO_NOT_CONTACT_LIST, _empty(UndatedFile.DO_NOT_CONTACT_LIST)
        ),
        inbox=tuple(
            NewInboxFile(block.run_date, block.kind, block.text, block.day, block.heading)
            for block in split.blocks
            if isinstance(block.kind, InboxFile)
        ),
    )
    return NewClientReview(client, split.unplaced, notices)


def propose_setup(model: Model, brief: str) -> NewClientReview:
    """The review of a Brief with the Brief reader's proposal of the new Client's rules, identity
    and Skill, which it reads from the whole Brief given to it in a data block. The data is as
    :func:`review_brief` gives it, never the model's.

    The proposal is checked as Create checks a Client made from it with the Brief's data, its
    folder's name aside. Nothing is written. Raises ModelError when the Brief reader gives no
    usable answer.
    """
    review = review_brief(brief)
    reply = read_brief(model, brief)
    reading = reply.output
    client = NewClient(
        folder="",
        identity=reading.identity,
        skill=reading.skill,
        rules=reading.rules,
        fact_sheet=review.client.fact_sheet,
        do_not_contact_list=review.client.do_not_contact_list,
        inbox=review.client.inbox,
    )
    with candidate_folder() as candidate:
        problems = _made_and_checked(candidate, client)
    return NewClientReview(client, review.unplaced, review.notices, problems, reply.usage)


def _empty(file: UndatedFile) -> str:
    """A data file with its header and no rows."""
    return f"{data_file_format(file).header}\n"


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


#: The part each of a new Client's undated files is.
_PART_OF_FILE = {
    IDENTITY_FILE: NewClientPart.IDENTITY,
    SKILL_FILE: NewClientPart.SKILL,
    RULES_FILE: NewClientPart.RULES,
    FACT_SHEET_FILE: NewClientPart.FACT_SHEET,
    DO_NOT_CONTACT_FILE: NewClientPart.DO_NOT_CONTACT_LIST,
}


def _made_and_checked(folder: Path, new: NewClient) -> tuple[NewClientProblem, ...]:
    """Make the new Client's files in the empty candidate ``folder`` and read each back with the
    reader a run uses. Returns every part that fails, in the order of NewClientPart. A business
    list without a column the rules map fails both: the rules, naming the list, and the list."""
    unwritable = unwritable_inbox_files(new.inbox)
    #: Which inbox file given each written inbox file is, by its path in the Client's folder.
    inbox_files = {
        inbox_file_path(given.run_date, given.file): index
        for index, given in enumerate(new.inbox)
        if given.run_date is not None and index not in unwritable
    }
    make_changes(
        folder,
        {
            # The rules file's heading names the Client, by its folder's name while it has none.
            RULES_FILE: rules_file_text(new.identity.name.strip() or new.folder, new.rules),
            IDENTITY_FILE: identity_file_text(new.identity),
            SKILL_FILE: skill_file_text(new.skill),
            FACT_SHEET_FILE: new.fact_sheet,
            DO_NOT_CONTACT_FILE: new.do_not_contact_list,
            **{name: new.inbox[index].text for name, index in inbox_files.items()},
        },
    )
    problems = [
        NewClientProblem(NewClientPart.INBOX, cause, inbox_file=index)
        for index, cause in unwritable.items()
    ]

    def failed(error: ClientFolderError, part: NewClientPart | None = None) -> None:
        """Report a file failing: as ``part``, or else as the part the file is."""
        file = error.path.relative_to(folder).as_posix()
        index = inbox_files.get(file)
        if part is None:
            part = NewClientPart.INBOX if index is not None else _PART_OF_FILE[file]
        problems.append(
            NewClientProblem(
                part, error.cause, file, index if part is NewClientPart.INBOX else None
            )
        )

    def check(read: Callable[[], object]) -> bool:
        try:
            read()
        except ClientFolderError as error:
            failed(error)
            return False
        return True

    check(lambda: read_identity(folder))
    check(lambda: check_skill(folder, new.skill))
    fact_sheet_read = check(lambda: read_fact_sheet(folder))
    check(lambda: read_do_not_contact_list(folder))
    if fact_sheet_read:
        check(lambda: read_fact_sheet_in_force(folder, date.max))
    try:
        rules = check_rules(folder, ())
    except ClientFolderError as error:
        failed(error, NewClientPart.RULES)
    else:
        for run_date in sorted({given.run_date for given in new.inbox if given.run_date}):
            try:
                check_rules(folder, (run_date,))
            except ClientFolderError as error:
                # The mapping names a column the list lacks: the rules and the list both fail.
                failed(error, NewClientPart.RULES)
                failed(error)
                continue
            check(partial(read_business_list, folder, rules.columns, run_date))
            check(partial(read_replies, folder, run_date))
    order = list(NewClientPart)
    return tuple(sorted(problems, key=lambda problem: order.index(problem.part)))
