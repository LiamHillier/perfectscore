"""The values every part of the core passes around. The words are the glossary's."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path

from outreach.model import Role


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
    #: A model gave no usable answer. Not processed: a later run of its date takes it up.
    DEFERRED = "deferred"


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
