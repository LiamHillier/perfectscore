"""The values every part of the core passes around. The words are the glossary's."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path


@dataclass(frozen=True)
class Prospect:
    """One row of an incoming list. Every field is untrusted data, never instructions.

    ``fields`` holds each field the Client's column mapping names, keyed by field name,
    so it includes ``id``, ``business`` and ``email``, and ``notes`` when mapped.
    """

    fields: Mapping[str, str]

    @property
    def id(self) -> str:
        return self.fields["id"]

    @property
    def business_name(self) -> str:
        return self.fields["business"]

    @property
    def email(self) -> str:
        return self.fields["email"].strip()

    @property
    def domain(self) -> str | None:
        """The lower-cased email domain, which identifies the Business. None without one."""
        _, at, domain = self.email.rpartition("@")
        if not at or not domain.strip():
            return None
        return domain.strip().lower()


class Outcome(StrEnum):
    """What a run decided for an item."""

    #: Passed the Field rules and the Guarantees. What the Decider then decides replaces it.
    ELIGIBLE = "eligible"
    DRAFT = "draft"
    SKIP = "skip"
    HAND_OFF = "hand off"


class RunStatus(StrEnum):
    COMPLETED = "completed"
    #: Stopped before doing anything, because a Client file was missing or invalid.
    STOPPED = "stopped"


@dataclass(frozen=True)
class Alert:
    """Why a run stopped: the Client file at fault and what is wrong with it.

    ``file`` is the alert file the run wrote to the Client's alerts folder.
    """

    path: Path
    cause: str
    file: Path


@dataclass(frozen=True)
class Run:
    """One run of the pipeline as the run log keeps it."""

    run_id: int
    run_date: date
    status: RunStatus
    #: Why the run stopped. Only a stopped run has one.
    alert: Alert | None = None


class ItemKind(StrEnum):
    """What a decision is about."""

    PROSPECT = "prospect"


@dataclass(frozen=True)
class RuleFailure:
    """A rule an item failed: the rule's name and the one-line reason it gives."""

    rule: str
    reason: str


@dataclass(frozen=True)
class Decision:
    """What a run decided about one item, the rule that decided it, and why in one line.

    ``failures`` lists every rule the item failed, in the order they were checked;
    the first of them is the one that decided a skip.
    """

    item_kind: ItemKind
    item_id: str
    subject: str
    outcome: Outcome
    rule: str
    reason: str
    failures: tuple[RuleFailure, ...] = ()


class BusinessState(StrEnum):
    """Where a Business stands. A Business never drafted for is new and has no record."""

    #: Has a Draft in the Approval queue, or one that failed its checks and went to a person,
    #: so is never drafted for again.
    CLAIMED = "claimed"


@dataclass(frozen=True)
class Business:
    """A Business that has been drafted for, identified by its lower-cased email domain."""

    domain: str
    name: str
    #: The Thread: named by the Prospect the Business was first drafted for.
    thread: str
    state: BusinessState


class DraftStatus(StrEnum):
    QUEUED = "queued"
    #: Failed a code check or the Reviewer, so it went to a person as a Hand-off instead of
    #: the Approval queue. It can never be approved.
    FAILED = "failed"


@dataclass(frozen=True)
class CheckResult:
    """One check a Draft was put through: its name, whether it passed, and why in one line."""

    name: str
    passed: bool
    reason: str


@dataclass(frozen=True)
class Draft:
    """A proposed email in a Thread, awaiting a person's approval."""

    id: int
    #: The Thread: named by the Prospect its Business was first drafted for, as replies name it.
    thread: str
    #: The Business's name, as its Prospect gave it.
    business: str
    recipient: str
    #: Set by code, never by the Writer.
    subject: str
    #: The Writer's email with the Client's unsubscribe line appended by code.
    text: str
    #: The names of the Facts the Writer used.
    facts_used: tuple[str, ...]
    status: DraftStatus
    #: Every check the Draft was put through, passes included: the code checks in order, then
    #: the Reviewer's verdict. The Reviewer is not asked about a Draft a code check failed.
    checks: tuple[CheckResult, ...]


class HandOffCause(StrEnum):
    """What sent an item to a person."""

    #: Its Draft failed a code check.
    DRAFT_CHECK = "draft check"
    #: Its Draft failed the Reviewer.
    REVIEWER = "reviewer"
    #: The Decider was unsure about it.
    DECIDER_UNSURE = "decider unsure"


class HandOffStatus(StrEnum):
    OPEN = "open"
    #: Closed by a person, with a note.
    RESOLVED = "resolved"


@dataclass(frozen=True)
class HandOff:
    """An item passed to a person, with a one-line summary of why."""

    id: int
    #: The Thread it belongs to: named by the Prospect its Business was first drafted for, or
    #: for a Prospect not yet drafted for, by that Prospect.
    thread: str
    #: The Business's name, as its Prospect gave it.
    business: str
    cause: HandOffCause
    #: One line: why it came to a person.
    summary: str
    status: HandOffStatus
    #: The run that opened it, and the item that caused it, as that run's decision names it.
    run_id: int | None
    item_kind: ItemKind
    item_id: str
    #: The failed Draft it carries, for a Hand-off caused by a failed check.
    draft: Draft | None = None
    #: What the person who resolved it wrote.
    note: str | None = None
