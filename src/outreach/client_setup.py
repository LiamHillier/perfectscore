"""The Client's setup: what the pipeline works from, read from the Client's folder each time it
is asked for. Reading it changes nothing; the Client's files are the only place it changes.

Each part is read on its own, so a file that fails validation hides only its own part: it is
reported with the path and cause a run would stop with, and the rest still shows.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from outreach.client import (
    ClientFolderError,
    Identity,
    Skill,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_identity,
    read_rules,
    read_skill,
    require_client_folder,
)
from outreach.domain import Fact
from outreach.reads import list_runs, list_suppressions
from outreach.rules import GUARANTEES, RuleValue


@dataclass(frozen=True)
class SetupFieldRule:
    """A Field rule as the rules file writes it."""

    name: str
    #: The field it checks, by the name the rules use.
    field: str
    #: One of the fixed operators, spelt as the rules file writes it.
    operator: str
    #: A list, one value, or none, as the operator takes.
    value: RuleValue
    #: Whether a later list's row failing it withdraws its Business's waiting Draft.
    withdraws_queued_draft: bool


@dataclass(frozen=True)
class SetupRules:
    """The Client's rules file. Its column mapping is left out: it stays in the file."""

    #: In file order, which is the order they run in.
    field_rules: tuple[SetupFieldRule, ...]
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: tuple[str, ...]
    #: What a reply may ask about that always goes to a person.
    handoff_topics: tuple[str, ...]
    #: Words that make a reply a Stop without a model call.
    stop_keywords: tuple[str, ...]
    #: Wording no Draft may use: a Draft that does fails its code check.
    promise_wording: tuple[str, ...]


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
            problems.append(SetupProblem(name, error.path, error.cause))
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
    rules = read_rules(folder)
    return SetupRules(
        field_rules=tuple(
            SetupFieldRule(
                rule.name, rule.field, rule.operator, rule.value, rule.withdraws_queued_draft
            )
            for rule in rules.field_rules
        ),
        judgement_rules=rules.judgement_rules,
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
