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

    ELIGIBLE = "eligible"
    SKIP = "skip"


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
