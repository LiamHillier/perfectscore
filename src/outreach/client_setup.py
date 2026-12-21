"""The Client's setup: what the pipeline works from, read from the Client's folder each time it
is asked for, and changed only by writing the Client's files (see ``client_files``).

Each part is read on its own, so a file that fails validation hides only its own part: it is
reported with the path and cause a run would stop with, and the file's text so it can be fixed
there, and the rest still shows.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import Field

from outreach.client import (
    DATA_FILES,
    REQUIRED_FIELDS,
    ClientFolderError,
    DataFileFormat,
    Identity,
    InboxFile,
    Rules,
    Skill,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_file_text,
    read_identity,
    read_rules,
    read_skill,
    require_client_folder,
)
from outreach.domain import Fact
from outreach.reads import list_runs, list_suppressions
from outreach.rules import (
    GUARANTEES,
    OPERATOR_TAKES,
    OPERATORS,
    Operator,
    RuleValue,
    ValueKind,
    operators_taking,
)

# The rules file and the identity file as a person edits them, before the run's reader checks
# them: what Setup's forms edit, what a new Client is made from, and what the Brief reader
# proposes. Once read, a rules file's Field rule is ``FieldRule``, with the test it runs, and an
# identity is ``Identity``, every line checked; these hold what a person typed, even a blank, so
# it can be shown and fixed beside the part it is in.


@dataclass(frozen=True)
class SetupFieldRule:
    """A Field rule as the rules file writes it."""

    name: Annotated[str, Field(description="What the rule is called, in a few words.")]
    #: The field it checks, by the name the rules use.
    field: Annotated[str, Field(description="The mapped field it checks.")]
    operator: Operator
    #: A list, one value, or none, as the operator takes.
    value: Annotated[
        RuleValue,
        Field(
            description=(
                f"A list for {operators_taking(ValueKind.LIST)}; one value for "
                f"{operators_taking(ValueKind.ONE)}; null for {operators_taking(ValueKind.NONE)}."
            )
        ),
    ]
    #: The one-line reason for a skip; ``{value}`` becomes the Prospect's value for the field.
    reason: Annotated[
        str, Field(description="Why a row is skipped, in one short line; {value} is its value.")
    ]
    #: Whether a later list's row failing it withdraws its Business's waiting Draft.
    withdraws_queued_draft: Annotated[
        bool,
        Field(
            description="False for a rule about the contact rather than the business; else true."
        ),
    ] = True


@dataclass(frozen=True)
class SetupColumn:
    """One line of the column mapping: which column of the Prospect list holds a field."""

    #: The field's name, as the rules use it.
    field: Annotated[
        str, Field(description="The field's name, as the rules use it: lower case, with _.")
    ]
    #: The column's heading in the Prospect list.
    column: Annotated[
        str, Field(description="The column's heading, exactly as the business lists give it.")
    ]


@dataclass(frozen=True)
class SetupRules:
    """The Client's rules file, as a person edits it."""

    #: The column mapping, in file order. A field mapped twice fails the run's reader.
    columns: tuple[SetupColumn, ...]
    #: In file order, which is the order they run in.
    field_rules: Annotated[
        tuple[SetupFieldRule, ...], Field(description="In the order they run.")
    ] = ()
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: Annotated[tuple[str, ...], Field(description="Each one plain sentence.")] = ()
    #: Names of Facts the Writer is never shown when it writes a first email, in file order.
    first_email_leaves_out: Annotated[
        tuple[str, ...],
        Field(
            description="Names of Facts no first email uses, exactly as the fact sheet names them."
        ),
    ] = ()
    #: What a reply may ask about that always goes to a person.
    handoff_topics: tuple[str, ...] = ()
    #: Words that make a reply a Stop without a model call.
    stop_keywords: tuple[str, ...] = ()
    #: Wording no Draft may use: a Draft that does fails its code check.
    promise_wording: tuple[str, ...] = ()


@dataclass(frozen=True)
class SetupIdentity:
    """The identity file's lines as a person edits them, checked only when saved. A blank
    tagline is none."""

    name: Annotated[str, Field(description="The Client's name, as every email must give it.")]
    sender_name: Annotated[str, Field(description="Who the emails are from.")]
    sign_off: Annotated[str, Field(description="How every email is signed off.")]
    unsubscribe_line: Annotated[
        str, Field(description="The sentence code adds to the end of every email.")
    ]
    first_email_subject: Annotated[str, Field(description="The subject of every first email.")]
    tagline: Annotated[
        str | None, Field(description="A short line shown under the name, or null.")
    ] = None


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


class SetupPart(StrEnum):
    """A part of the setup, each read from its own file or files."""

    IDENTITY = "identity"
    SKILL = "skill"
    RULES = "rules"
    #: The Fact sheet file, and the Fact changes files applied to it.
    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"


@dataclass(frozen=True)
class SetupProblem:
    """A Client file a run would stop on: the file and the cause, as the run's alert gives
    them, and the part of the setup it leaves out."""

    part: SetupPart
    path: Path
    cause: str
    #: The file's text as it stands, to fix it as text; None when it is missing or unreadable.
    text: str | None = None


@dataclass(frozen=True)
class Setup:
    """What the pipeline works from for one Client, as its folder holds it now. A part is None
    when its file fails validation; ``problems`` says why."""

    identity: Identity | None
    #: The Skill the Writer loads on every Draft, as its file gives it.
    skill: Skill | None
    rules: SetupRules | None
    #: Fixed in code for every Client: no file and no setting switches one off.
    guarantees: tuple[str, ...]
    fact_sheet: SetupFactSheet | None
    #: The do-not-contact list in file order, then the Businesses Suppressed by a Stop, in the
    #: order Suppressed.
    never_contact: tuple[NeverContact, ...]
    #: Every file a run would stop on, in the order of the parts above.
    problems: tuple[SetupProblem, ...]


def read_setup(client_folder: Path) -> Setup:
    """The Client's setup, read fresh from its folder: its identity, Skill, rules, the
    Guarantees, the Fact sheet in force for its latest run, and every Business never to contact.

    Raises ClientFolderError only when there is no Client folder.
    """
    folder = require_client_folder(client_folder)
    problems: list[SetupProblem] = []

    def part[T](name: SetupPart, read: Callable[[], T]) -> T | None:
        try:
            return read()
        except ClientFolderError as error:
            text = read_file_text(error.path)
            problems.append(SetupProblem(name, error.path, error.cause, text))
            return None

    identity = part(SetupPart.IDENTITY, lambda: read_identity(folder))
    skill = part(SetupPart.SKILL, lambda: read_skill(folder))
    rules = part(SetupPart.RULES, lambda: _rules(folder))
    fact_sheet = part(SetupPart.FACT_SHEET, lambda: _fact_sheet_in_force(folder))
    listed = part(SetupPart.DO_NOT_CONTACT_LIST, lambda: _do_not_contact_list(folder))
    return Setup(
        identity=identity,
        skill=skill,
        rules=rules,
        guarantees=GUARANTEES,
        fact_sheet=fact_sheet,
        never_contact=(listed or ()) + _stopped(folder),
        problems=tuple(problems),
    )


def _rules(folder: Path) -> SetupRules:
    return _as_setup_rules(read_rules(folder))


def _as_setup_rules(rules: Rules) -> SetupRules:
    return SetupRules(
        columns=tuple(SetupColumn(field, column) for field, column in rules.columns.items()),
        field_rules=tuple(
            SetupFieldRule(
                name=rule.name,
                field=rule.field,
                operator=rule.operator,
                value=rule.value,
                reason=rule.reason,
                withdraws_queued_draft=rule.withdraws_queued_draft,
            )
            for rule in rules.field_rules
        ),
        judgement_rules=rules.judgement_rules,
        first_email_leaves_out=rules.first_email_leaves_out,
        handoff_topics=rules.handoff_topics,
        stop_keywords=rules.stop_keywords,
        promise_wording=rules.promise_wording,
    )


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
