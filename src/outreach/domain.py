"""The values every part of the core passes around. The words are the glossary's."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

from outreach.addresses import AddressProblem, EmailAddress, read_address
from outreach.model import Role

#: The field holding a Prospect's free text, which only the Decider is ever shown.
NOTES_FIELD = "notes"


def thread_key(name: str) -> str:
    """A Thread's id as it is compared when a file or a list names it: trimmed, and ignoring
    case, so ``x-1 `` names Thread ``X-1``. A blank one names no Thread."""
    return name.strip().casefold()


@dataclass(frozen=True)
class Prospect:
    """One row of an incoming list. Every field is untrusted data, never instructions.

    ``fields`` holds each field the Client's column mapping names, keyed by field name, in the
    rules file's order, so it includes ``id``, ``business`` and ``email``, and ``notes`` when
    mapped.
    """

    fields: Mapping[str, str]

    @property
    def fields_shown(self) -> dict[str, str]:
        """Every field but its notes, in the rules file's order: all the Writer, the Reviewer
        and a person on the dashboard are shown of a Prospect."""
        return {name: value for name, value in self.fields.items() if name != NOTES_FIELD}

    @property
    def id(self) -> str:
        """Its id, trimmed: what names its Business's Thread if it is the first drafted for.
        Blank when the list gives none, and then it is never drafted for."""
        return self.fields["id"].strip()

    @property
    def business_name(self) -> str:
        return self.fields["business"]

    @property
    def address(self) -> EmailAddress | AddressProblem:
        """The one bare email address its email cell gives, as addresses.py reads it, or why
        the cell gives none: it is blank, holds no address, or holds more than one."""
        return read_address(self.fields["email"])

    @property
    def email(self) -> str:
        """Its bare email address: what a Draft to it is addressed to. The cell as the list gave
        it, trimmed, when it gives no one address, and then it is never drafted for."""
        address = self.address
        return str(address) if isinstance(address, EmailAddress) else self.fields["email"].strip()

    @property
    def domain(self) -> str | None:
        """The lower-cased domain of its email address, which identifies the Business. None
        when its email cell gives no one address."""
        address = self.address
        return address.domain if isinstance(address, EmailAddress) else None


@dataclass(frozen=True)
class ProspectField:
    """One of a Prospect's fields as a person is shown it: its name, as the Client's rules file
    maps it, and its value as the list gave it."""

    name: str
    value: str


def shown_fields(prospect: Prospect) -> tuple[ProspectField, ...]:
    """A Prospect's fields as a person is shown them: all but its notes, in the rules file's
    order."""
    return tuple(ProspectField(name, value) for name, value in prospect.fields_shown.items())


@dataclass(frozen=True)
class Fact:
    """One named entry in the Fact sheet in force: its name and the detail it gives."""

    name: str
    detail: str
    #: The date of the Fact change that set this detail; None when the Fact sheet file's stands.
    changed_on: date | None = None
    #: Its detail before that change, word for word.
    was: str | None = None


@dataclass(frozen=True)
class FactChange:
    """One row of a dated Fact changes file: a Fact's new detail from that date on."""

    #: The date of the inbox it arrived in.
    dated: date
    fact: str
    detail: str
    #: The detail in force just before it, word for word.
    was: str

    @property
    def id(self) -> str:
        """Its identifier as an item: its date and the Fact. A file changes a Fact once."""
        return f"{self.dated.isoformat()} {self.fact}"


@dataclass(frozen=True)
class FactSheet:
    """The effective Fact sheet for a run date: the Fact sheet file with every Fact change
    dated on or before it applied in order."""

    #: In Fact sheet order.
    facts: tuple[Fact, ...]
    #: Every Fact change applied, in the order applied.
    changes: tuple[FactChange, ...]

    def details(self) -> dict[str, str]:
        """Fact name -> detail, in Fact sheet order: what the Writer is shown."""
        return {fact.name: fact.detail for fact in self.facts}


@dataclass(frozen=True)
class FactsNoLongerInForce:
    """The Facts a Draft used that are no longer in force with the detail it was written from,
    each in the order the Draft named them. A Draft holds only while there are none: it is true
    when there are any."""

    #: Still on the Fact sheet in force, with another detail.
    changed: tuple[str, ...] = ()
    #: No longer on the Fact sheet in force.
    removed: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.changed or self.removed)

    def said(self) -> str:
        """What the Draft used, as said after "used": "A and B, which have changed since it was
        written, and C, which is no longer on the Fact sheet"."""
        parts = []
        if self.changed:
            have = "has" if len(self.changed) == 1 else "have"
            parts.append(f"{', '.join(self.changed)}, which {have} changed since it was written")
        if self.removed:
            are = "is" if len(self.removed) == 1 else "are"
            parts.append(f"{', '.join(self.removed)}, which {are} no longer on the Fact sheet")
        return ", and ".join(parts)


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
    #: A reply with questions the Fact sheet covers, answered in a Draft, and others it does
    #: not, each passed to a person as a Hand-off.
    DRAFT_AND_HAND_OFF = "draft and hand off"
    #: A model gave no usable answer. Not processed: a later run of its date takes it up.
    DEFERRED = "deferred"
    #: A Fact change was applied: the Fact's new detail is in force from this run on.
    FACT_CHANGED = "fact changed"
    #: A queued Draft no longer held, so it was withdrawn and can never be approved.
    WITHDRAWN = "withdrawn"


class RunStatus(StrEnum):
    COMPLETED = "completed"
    #: Completed, but a model gave no usable answer for at least one item.
    COMPLETED_WITH_DEFERRED = "completed with deferred items"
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
class RoleUsage:
    """What one role's calls in a run cost, with the model that answered them.

    A call that failed counts as a call; it reports the tokens it used, if any.
    """

    role: Role
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    #: In US dollars, at the prices the environment file gives for the role.
    cost_usd: float


@dataclass(frozen=True)
class Run:
    """One run of the pipeline as the run log keeps it."""

    run_id: int
    run_date: date
    status: RunStatus
    #: Why the run stopped. Only a stopped run has one.
    alert: Alert | None = None
    #: The new Prospects and replies the run took up: each has one decision in the run.
    prospects_read: int = 0
    replies_read: int = 0
    #: How many decisions had each outcome. An outcome no decision had is left out.
    outcomes: Mapping[Outcome, int] = field(default_factory=dict)
    #: For each role the run asked, in role order: calls, tokens and cost.
    usage: tuple[RoleUsage, ...] = ()

    @property
    def cost_usd(self) -> float:
        """The run's total cost in US dollars."""
        return math.fsum(role.cost_usd for role in self.usage)


class ItemKind(StrEnum):
    """What a decision is about."""

    PROSPECT = "prospect"
    REPLY = "reply"
    #: A row of a Fact changes file, decided by the first run dated on or after it.
    FACT_CHANGE = "fact change"
    #: A queued Draft, when a run withdraws it. Its identifier is the Draft's number.
    DRAFT = "draft"
    #: A whole Thread. No run decides one: it is what a Hand-off opened outside a run is about,
    #: such as one another agent opens through the MCP server. Its identifier is the Thread's.
    THREAD = "thread"


@dataclass(frozen=True)
class Reply:
    """One row of a day's replies file. Its message is untrusted data, never instructions."""

    #: Identifies the reply: the Thread it names, a space, and the time it was received, as the
    #: file gives them, with " #2" after them for a second reply at that time in one file. A
    #: later date's file that repeats a reply gives it the same identifier, so it is read once.
    id: str
    #: The Thread it answers, as the replies file names it. It may name no Thread at all.
    thread: str
    received_at: datetime
    message: str


@dataclass(frozen=True)
class Question:
    """A question a reply asks, as the Decider read it.

    The Fact sheet covers it when Facts answer it and it is on no Hand-off topic. One on a
    Hand-off topic is never covered, whatever Facts the Decider named.
    """

    #: The identifier of the reply that asks it.
    reply: str
    #: The question in one line.
    summary: str
    #: The words it was asked in, quoted from the reply. They may not be word for word.
    quote: str
    #: The names of the Facts that answer it; none when the Fact sheet does not cover it.
    facts: tuple[str, ...] = ()
    #: The Hand-off topic it is on, as the rules file spells it; None when it is on none.
    topic: str | None = None

    @property
    def covered(self) -> bool:
        """Whether the Fact sheet answers it, so that a Draft can."""
        return bool(self.facts) and self.topic is None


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
    #: For a deferred item, the role whose call gave no usable answer, when known.
    role: Role | None = None


@dataclass(frozen=True)
class RunDecision:
    """One of a run's decisions as a person reads it: with the Thread its item's Business has
    now, the Prospect it was about, and when a reply was received."""

    decision: Decision
    #: The Thread of the item's Business as it stands now; None when it has none, as for a
    #: Prospect skipped before anything was drafted for its Business, or a Fact change.
    thread: str | None
    #: For a Prospect, its fields as the run's list gave them, but its notes, in the rules file's
    #: order. Empty for any other item.
    fields: tuple[ProspectField, ...] = ()
    #: For a reply, the time it was received, as its identifier gives it.
    received_at: datetime | None = None


class BusinessState(StrEnum):
    """Where a Business stands. A Business never drafted for is new and has no record."""

    #: Never drafted for, so memory keeps no record of it. A Thread shows one only while a
    #: Hand-off is on it: a Prospect the Decider was unsure about, or a reply that named a Thread
    #: that does not exist.
    NEW = "new"
    #: Has a Draft in the Approval queue, or one that failed its checks and went to a person,
    #: so is never drafted for again.
    CLAIMED = "claimed"
    #: A Draft for it was approved and written to the Outbox. Contacted at most once
    #: outside its own Thread.
    CONTACTED = "contacted"
    #: Asked not to be contacted (a Stop). Never contacted again: nothing undoes it.
    SUPPRESSED = "suppressed"


@dataclass(frozen=True)
class Business:
    """A Business, identified by its lower-cased email domain. One that has been drafted for has
    a record; a new one is known only from a Hand-off on its Thread."""

    #: Empty for a new Business known only from a reply naming a Thread that does not exist: the
    #: replies file gives no address.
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
    #: The one-line reason of the decision on that reply, such as the Stop keyword it matched.
    reason: str


class DraftStatus(StrEnum):
    """Only a queued Draft can be approved or rejected."""

    QUEUED = "queued"
    #: A person approved it, so it is in the Outbox.
    APPROVED = "approved"
    #: A person rejected it. Its Business stays uncontacted and is not drafted for again.
    REJECTED = "rejected"
    #: Failed a code check or the Reviewer, so it went to a person as a Hand-off instead of
    #: the Approval queue. It can never be approved.
    FAILED = "failed"
    #: It no longer held, so a run withdrew it, with a reason. It can never be approved.
    WITHDRAWN = "withdrawn"


@dataclass(frozen=True)
class CheckResult:
    """One check a Draft was put through: its name, whether it passed, and why in one line."""

    name: str
    passed: bool
    reason: str


@dataclass(frozen=True)
class Guidance:
    """What a person typed on a Hand-off to tell the Writer what to say: their own answer, used
    for one Draft only. It never becomes a Fact, and no later Draft is given it."""

    #: The Hand-off it was given on.
    handoff_id: int
    #: The person's words, as they typed them.
    text: str


class DraftKind(StrEnum):
    """What a Draft is in its Thread. Decided once, when the Draft enters its Thread, and stored
    with it: nothing works it out again from the Draft's subject or what it answers."""

    #: The first email to a Prospect's Business. Its Business is Claimed until it is approved.
    FIRST_EMAIL = "first email"
    #: An answer to the Business's latest reply.
    REPLY = "reply"
    #: A Follow-up: written when the Thread's latest message is the Client's own approved email,
    #: so it follows that email up and does not repeat it, as when a person's Guidance answers a
    #: Hand-off after the reply Draft for the same reply was approved.
    FOLLOW_UP = "follow-up"


@dataclass(frozen=True)
class Draft:
    """A proposed email in a Thread, awaiting a person's approval."""

    id: int
    #: The Thread: named by the Prospect its Business was first drafted for, as replies name it.
    thread: str
    #: The Business's name, as its Prospect gave it.
    business: str
    #: A first email, a reply or a Follow-up, as it was when it entered its Thread.
    kind: DraftKind
    recipient: str
    #: Set by code, never by the Writer.
    subject: str
    #: The Writer's email, or a person's edit of it, with the Client's unsubscribe line appended
    #: by code: what approving it writes to the Outbox.
    text: str
    #: The names of the Facts the Writer used. An edit by a person leaves them as they were.
    facts_used: tuple[str, ...]
    status: DraftStatus
    #: Every check the Draft was put through, passes included: the code checks in order, then
    #: the Reviewer's verdict. The Reviewer is not asked about a Draft a code check failed. For a
    #: Draft a person edited, the code checks are those run on the edit, and the Reviewer's
    #: verdict is still the one on the Writer's text: the Reviewer is not asked again.
    checks: tuple[CheckResult, ...]
    #: Why it was withdrawn. Only a withdrawn Draft has one.
    withdrawn_reason: str | None = None
    #: The Writer's own text, kept when a person edited it. None for a Draft not edited.
    writer_text: str | None = None
    #: When a person last edited its text. None for a Draft not edited.
    edited_at: datetime | None = None
    #: For a reply, every question it answers from the Fact sheet, each with the reply that
    #: asked it, in the order asked. A first email answers none.
    answers: tuple[Question, ...] = ()
    #: Every Guidance the Writer wrote it from, in the order given, each with the Hand-off it was
    #: given on: what in it came from a person and not the Fact sheet. Approving it resolves
    #: each of those Hand-offs, with its Guidance as the note.
    guidance: tuple[Guidance, ...] = ()
    #: When it was written, for a Draft written outside a run (from Guidance); None for a Draft a
    #: run wrote: the run's date says when.
    written_at: datetime | None = None
    #: For a Draft written outside a run, the calls, tokens and cost of writing and checking it,
    #: by role. Empty for a Draft a run wrote: the run's figures hold them.
    usage: tuple[RoleUsage, ...] = ()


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
    #: The approved Draft an email was. None for a reply.
    draft_id: int | None = None
    #: An email's kind: its Draft's. None for a reply.
    draft_kind: DraftKind | None = None
    #: A reply's identifier, the one its decision, its Hand-offs and any Stop it caused name it
    #: by (their item id), so each is matched to its reply by it alone. None for an email.
    reply_id: str | None = None


@dataclass(frozen=True)
class ThreadDraft:
    """A Draft written for a Thread, whatever its status, with where it came from."""

    draft: Draft
    #: The date of the run that wrote it. None for a Draft written outside a run.
    run_date: date | None
    #: Why it was drafted: the one-line reason of the decision that drafted it, if one did.
    reason: str | None
    #: The Draft's text without the Thread's unsubscribe line, which code appended to it: what
    #: a person edits.
    body: str


@dataclass(frozen=True)
class ThreadProspect:
    """A Prospect of a Thread's Business, as its list gave it, and what was decided about it."""

    #: Its fields, but its notes, in the rules file's order.
    fields: tuple[ProspectField, ...]
    #: The run date whose list it came in.
    run_date: date
    decision: Decision


@dataclass(frozen=True)
class Thread:
    """The whole email conversation with one Business, its messages in order."""

    business: Business
    messages: tuple[Message, ...]
    #: Every Draft written for the Thread, in the order written, whatever its status.
    drafts: tuple[ThreadDraft, ...]
    #: Every Prospect of the Business, in the order read, with what was decided about each.
    prospects: tuple[ThreadProspect, ...]
    #: Every Hand-off on the Thread, open or resolved, in the order opened.
    handoffs: tuple[HandOff, ...] = ()
    #: The Stop that Suppressed the Business, for good. None for a Business not Suppressed by one.
    stop: Suppression | None = None
    #: The Client's unsubscribe line, which code appends to every Draft and keeps through an
    #: edit. Empty when the Thread was read without it.
    unsubscribe_line: str = ""


@dataclass(frozen=True)
class ThreadSummary:
    """One row of the list of Threads: a Business, and whether a Draft or a Hand-off waits on
    its Thread."""

    business: Business
    #: The Draft waiting in the Approval queue for the Thread, if there is one.
    waiting_draft: Draft | None
    #: How many messages the Thread holds.
    message_count: int
    #: The Thread's latest message, if it has any.
    last_message: Message | None
    #: The Thread's open Hand-offs, oldest first.
    handoffs: tuple[HandOff, ...] = ()
    #: The identifiers of the Business's replies that an approved email in the Thread answered:
    #: a reply it answered a question from, or one whose Hand-off's Guidance it was written
    #: from. That email told the Business a member of the team would follow up on each open
    #: Hand-off on a question from one of them.
    answered_replies: tuple[str, ...] = ()


class NotFoundError(LookupError):
    """A person named something memory does not hold, such as a Draft or a Thread."""


class RefusedError(Exception):
    """A person's action was refused, because a Guarantee, a Draft's state or a Hand-off's
    state forbids it.

    ``reason`` is the one line that says why. Nothing was changed.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RefusedWithAlertError(RefusedError):
    """A person's request refused because a Client file is missing or invalid, such as the Fact
    sheet. ``alert`` is the alert written for it, as a run that stops on the same file writes."""

    def __init__(self, reason: str, alert: Alert) -> None:
        super().__init__(reason)
        self.alert = alert


@dataclass(frozen=True)
class OutboxEntry:
    """An approved Draft as the Outbox holds it. Nothing is sent from the Outbox."""

    draft_id: int
    thread: str
    business: str
    #: Its Draft's kind: a first email, a reply or a Follow-up.
    kind: DraftKind
    recipient: str
    subject: str
    text: str
    #: The real time a person approved it, as the caller passed it in.
    approved_at: datetime


@dataclass(frozen=True)
class LoggedContact:
    """A contact with a Business made outside the pipeline, such as by another agent, and logged
    through the core so that the pipeline never contacts the Business again. Nothing was drafted,
    approved or written to the Outbox for it."""

    #: The Business, now Contacted. Its Thread is named by its email domain.
    business: Business
    #: One line: what the contact was.
    summary: str
    #: When it happened, as the caller passed it in.
    contacted_at: datetime


class HandOffCause(StrEnum):
    """What sent an item to a person."""

    #: Its Draft failed a code check.
    DRAFT_CHECK = "draft check"
    #: Its Draft failed the Reviewer.
    REVIEWER = "reviewer"
    #: The Decider was unsure about it.
    DECIDER_UNSURE = "decider unsure"
    #: A reply named a Thread that does not exist, or one the pipeline never emailed in (a
    #: Business whose contact was logged from outside it), so there is no email to answer in.
    UNKNOWN_THREAD = "unknown thread"
    #: A reply came from a Suppressed Business: by a Stop, or on the do-not-contact list.
    SUPPRESSED_SENDER = "suppressed sender"
    #: A reply asked a question on one of the rules file's Hand-off topics.
    HANDOFF_TOPIC = "hand-off topic"
    #: A reply asked a question the Fact sheet does not cover, on no Hand-off topic.
    UNCOVERED_QUESTION = "uncovered question"
    #: A reply that is not a Stop asked nothing, so there is nothing to answer from the Fact sheet;
    #: a person reads it.
    NOTHING_ASKED = "nothing asked"
    #: Another agent passed it to a person, through the MCP server, with its own summary.
    AGENT = "agent"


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
    #: The question it carries, for a Hand-off caused by a reply's question the Fact sheet
    #: does not cover: with the reply that asked it, the words it was asked in, and the
    #: Hand-off topic it is on, if any. Its summary is the Hand-off's.
    question: Question | None = None
    #: The Guidance a person last gave on it to draft from. None when none has been given.
    guidance: str | None = None
    #: The latest Draft written from its Guidance, whatever its status: queued while it waits
    #: (the Hand-off stays open meanwhile), failed when it failed its checks. A Draft that
    #: replaces it on its Thread and keeps its Guidance becomes the latest.
    guidance_draft: Draft | None = None
    #: Why the Draft written from the Guidance last given on it failed its checks; None when it
    #: passed, or no Draft has been written from Guidance on it.
    guidance_failure: str | None = None


@dataclass(frozen=True)
class HandOffRequest:
    """A Hand-off to open: all a Hand-off records when it opens, before any note or Guidance.

    The pipeline asks for one for each item it passes to a person; another agent can ask for
    one through the MCP server. The fields mean what the Hand-off's do.
    """

    thread: str
    #: None takes the name of the Business that has the Thread. When a Business has it, its own
    #: name is used whatever this says.
    business: str | None
    cause: HandOffCause
    summary: str
    run_id: int | None
    item_kind: ItemKind
    item_id: str
    #: The failed Draft it carries, if any.
    draft_id: int | None = None
    question: Question | None = None
