"""The Client's setup: what the pipeline works from, read from the Client's folder each time it
is asked for, each part in the shape a person edits it in, and changed only by writing the
Client's files (see ``client_files``).

Each part is read on its own, so a file that fails validation hides only its own part, and the
rest still shows. What fails is what the check of a Client folder finds (``folder_check``), the
inbox files a run will still read among them: each with the path and cause a run would stop with,
and the file's text so it can be fixed there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from outreach.csv_files import (
    DATA_FILES,
    DataFileFormat,
    InboxFile,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
)
from outreach.domain import Fact
from outreach.folder_check import ClientPart, check_folder
from outreach.identity_file import SetupIdentity, read_identity
from outreach.memory import dates_decided
from outreach.own_files import ClientFolderError, require_client_folder, shown_text
from outreach.reads import list_runs, list_suppressions
from outreach.rules import GUARANTEES, OPERATOR_TAKES, OPERATORS, Operator, ValueKind
from outreach.rules_file import REQUIRED_FIELDS, SetupRules, read_rules
from outreach.skill_file import Skill, read_skill


@dataclass(frozen=True)
class OperatorFormat:
    """A Field rule's operator, and what it takes as its value."""

    operator: Operator
    takes: ValueKind


@dataclass(frozen=True)
class Formats:
    """What every Client's files have in common, as the forms that edit them need it."""

    #: Each kind of data file: its file name and the header row every Client's has.
    data_files: tuple[DataFileFormat, ...]
    #: The files an inbox date can have, in the order a date lists them.
    inbox_files: tuple[InboxFile, ...]
    #: The operators a Field rule can use, in the order a person is shown them.
    operators: tuple[OperatorFormat, ...]
    #: The fields every column mapping must name.
    required_fields: tuple[str, ...]


FORMATS = Formats(
    data_files=DATA_FILES,
    inbox_files=tuple(InboxFile),
    operators=tuple(OperatorFormat(operator, OPERATOR_TAKES[operator]) for operator in OPERATORS),
    required_fields=REQUIRED_FIELDS,
)


@dataclass(frozen=True)
class SetupFactSheet:
    """The Fact sheet in force: the Fact sheet file with every Fact change dated on or before
    the latest run's date applied. The file itself is never rewritten."""

    #: The date of the latest run, which it is in force for. None before the first run, when
    #: it is the Fact sheet file as it stands.
    as_at: date | None
    #: In Fact sheet order, each changed one with the date of its change and its detail before.
    facts: tuple[Fact, ...]


class NeverContactSource(StrEnum):
    """Why a Business must never be contacted."""

    #: The Client's do-not-contact list, as supplied.
    DO_NOT_CONTACT_LIST = "do-not-contact list"
    #: It asked not to be, in a reply: a Stop, which is permanent.
    STOP = "stop"


@dataclass(frozen=True)
class NeverContact:
    """A Business that must never be contacted, by its lower-cased email domain."""

    domain: str
    source: NeverContactSource
    #: Since when: the date the do-not-contact list gives, or the run date of the run that
    #: read the Stop. None when the list gives no date.
    since: date | None
    #: For a Stop: the Business, its Thread, and the reply that asked.
    business: str | None = None
    thread: str | None = None
    reply: str | None = None


@dataclass(frozen=True)
class SetupProblem:
    """A Client file a run would stop on: the file and the cause, as the run's alert gives
    them, and the part of the Client it is."""

    part: ClientPart
    path: Path
    cause: str
    #: The file's text as it stands, to fix it as text; None when it is missing or unreadable.
    text: str | None = None


@dataclass(frozen=True)
class Setup:
    """What the pipeline works from for one Client, as its folder holds it now, each part in the
    shape a person edits it in, so it can be saved as it is. A part is None when its file fails
    validation; ``problems`` says why."""

    identity: SetupIdentity | None
    #: The Skill the Writer loads on every Draft, as its file gives it.
    skill: Skill | None
    rules: SetupRules | None
    #: Fixed in code for every Client: no file and no setting switches one off.
    guarantees: tuple[str, ...]
    fact_sheet: SetupFactSheet | None
    #: The do-not-contact list in file order, then the Businesses Suppressed by a Stop, in the
    #: order Suppressed.
    never_contact: tuple[NeverContact, ...]
    #: Every file a run would stop on, as the check of the Client's folder finds them: by the
    #: order of the parts, each inbox file after them.
    problems: tuple[SetupProblem, ...]


def read_setup(client_folder: Path) -> Setup:
    """The Client's setup, read fresh from its folder: its identity, Skill, rules, the
    Guarantees, the Fact sheet in force for its latest run, every Business never to contact, and
    every file a run would stop on, as the check of a Client folder finds them (``folder_check``),
    with its text. A part whose file fails is None, and the rest still shows.

    Raises ClientFolderError only when there is no Client folder.
    """
    folder = require_client_folder(client_folder)
    return Setup(
        identity=_shown(lambda: SetupIdentity.of(read_identity(folder))),
        skill=_shown(lambda: read_skill(folder)),
        rules=_shown(lambda: SetupRules.of(read_rules(folder))),
        guarantees=GUARANTEES,
        fact_sheet=_shown(lambda: _fact_sheet_in_force(folder)),
        never_contact=(_shown(lambda: _do_not_contact_list(folder)) or ()) + _stopped(folder),
        problems=tuple(
            SetupProblem(
                problem.part,
                folder / problem.file,
                problem.cause,
                shown_text(folder / problem.file),
            )
            for problem in check_folder(folder, dates_decided(folder))
        ),
    )


def _shown[T](read: Callable[[], T]) -> T | None:
    """A part as its file gives it, or None when its file fails: the check says why."""
    try:
        return read()
    except ClientFolderError:
        return None


def _fact_sheet_in_force(folder: Path) -> SetupFactSheet:
    """The Fact sheet as the latest run worked from it, read fresh from the Client's files."""
    as_at = max((run.run_date for run in list_runs(folder)), default=None)
    if as_at is None:
        facts = tuple(Fact(name, detail) for name, detail in read_fact_sheet(folder).items())
    else:
        facts = read_fact_sheet_in_force(folder, as_at).facts
    return SetupFactSheet(as_at=as_at, facts=facts)


def _do_not_contact_list(folder: Path) -> tuple[NeverContact, ...]:
    return tuple(
        NeverContact(entry.domain, NeverContactSource.DO_NOT_CONTACT_LIST, entry.added)
        for entry in read_do_not_contact_list(folder)
    )


def _stopped(folder: Path) -> tuple[NeverContact, ...]:
    return tuple(
        NeverContact(
            domain=suppression.domain,
            source=NeverContactSource.STOP,
            since=suppression.suppressed_on,
            business=suppression.business,
            thread=suppression.thread,
            reply=suppression.reply,
        )
        for suppression in list_suppressions(folder)
    )
