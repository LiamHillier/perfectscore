"""The values every part of the core passes around. The words are the glossary's."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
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
    #: A reply asking not to be contacted: its Business is Suppressed for good and nothing
    #: is drafted in answer.
    STOP = "stop"
    #: A reply that is not a Stop. It is added to its Thread; nothing is drafted for it.
    NOT_A_STOP = "not a stop"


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
    REPLY = "reply"


@dataclass(frozen=True)
class Reply:
    """One row of a day's replies file. Its message is untrusted data, never instructions."""

    #: Identifies the reply within its run date: the Thread it names and the time it was
    #: received, as the file gives them, such as ``B-02 2026-12-21T15:45+10:00``.
    id: str
    #: The Thread it answers, as the replies file names it. It may name no Thread at all.
    thread: str
    received_at: datetime
    message: str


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

    #: Has a Draft in the Approval queue, so is never drafted for again.
    CLAIMED = "claimed"
    #: A Draft for it was approved and written to the Outbox. Contacted at most once
    #: outside its own Thread.
    CONTACTED = "contacted"
    #: Asked not to be contacted (a Stop). Never contacted again: nothing undoes it.
    SUPPRESSED = "suppressed"


@dataclass(frozen=True)
class Business:
    """A Business that has been drafted for, identified by its lower-cased email domain."""

    domain: str
    name: str
    #: The Thread: named by the Prospect the Business was first drafted for.
    thread: str
    state: BusinessState


@dataclass(frozen=True)
class Suppression:
    """A Business Suppressed by a Stop: never contacted again. Nothing undoes it.

    The do-not-contact list, read from the Client's folder, is the other source of
    Businesses never to contact.
    """

    #: The lower-cased email domain: the whole Business, whichever contact asked.
    domain: str
    business: str
    thread: str
    #: The run date of the run that read the Stop.
    suppressed_on: date
    #: The source: the identifier of the reply that asked, as its decision names it.
    reply: str
    #: How the Stop was caught: the keyword check in code, or the Decider.
    rule: str


class DraftStatus(StrEnum):
    """Only a queued Draft can be approved or rejected."""

    QUEUED = "queued"
    #: A person approved it, so it is in the Outbox.
    APPROVED = "approved"
    #: A person rejected it. Its Business stays uncontacted and is not drafted for again.
    REJECTED = "rejected"
    #: Taken out of the Approval queue by a run, because it no longer holds. It records why.
    WITHDRAWN = "withdrawn"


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
    #: Why it was withdrawn, in one line. Only a withdrawn Draft has one.
    withdrawn_reason: str | None = None


class MessageKind(StrEnum):
    """What a message in a Thread is."""

    #: An approved Draft, written to the Outbox. Nothing is sent.
    EMAIL = "email"
    #: A reply from the Business, as the day's replies file gave it.
    REPLY = "reply"


@dataclass(frozen=True)
class Message:
    """One message in a Thread."""

    kind: MessageKind
    #: When it happened: for an email, the time a person approved it; for a reply, the time
    #: it was received.
    at: datetime
    #: None for a reply: the replies file gives none.
    subject: str | None
    text: str
    #: The approved Draft an email was.
    draft_id: int | None = None


@dataclass(frozen=True)
class Thread:
    """The whole email conversation with one Business, its messages in order."""

    business: Business
    messages: tuple[Message, ...]


class NotFoundError(LookupError):
    """A person named something memory does not hold, such as a Draft or a Thread."""


class RefusedError(Exception):
    """A person's action was refused, because a Guarantee or a Draft's state forbids it.

    ``reason`` is the one line that says why. Nothing was changed.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class OutboxEntry:
    """An approved Draft as the Outbox holds it. Nothing is sent from the Outbox."""

    draft_id: int
    thread: str
    business: str
    recipient: str
    subject: str
    text: str
    #: The real time a person approved it, as the caller passed it in.
    approved_at: datetime
