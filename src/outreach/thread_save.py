"""A checked Draft enters its Thread one way, for a run and for drafting from Guidance alike.

Writing and checking a Draft take model calls, and a person may act on a Thread meanwhile. So the
caller takes a :class:`Snapshot` of every Thread before the models are asked (its Business, if it
has been drafted for, and the Draft waiting on it), and saves afterwards inside :func:`saving`:
one transaction, which first compares every Thread with the snapshot. Through the
:class:`ThreadSave` it yields:

- a Thread that changed since the snapshot (its waiting Draft approved, rejected, withdrawn or
  edited, a Draft queued on it, or its Business drafted for or contacted, at its domain or one
  that is the same Business) takes no new Draft. The caller sees what changed first, as one
  line; a run defers what it planned for the Thread, and drafting from Guidance is refused.
- a Draft that passed its checks is queued. When a Draft is waiting on its Thread it takes its
  place: the waiting one is withdrawn first, then the new one added. A Thread never has two
  Drafts waiting, and a second one is refused.
- a Draft that failed its checks is kept as failed, replaces nothing, and goes to a person. One
  written outside a run from Guidance is recorded on the Hand-off it answers, with why it failed;
  one a run wrote comes back with a Hand-off of its own to open on the run's item, carrying it
  (the run opens its Hand-offs itself, or through an opener once everything else is saved).
- a Draft records the Guidance it was written from. A failed one records only the Guidance given
  on the Hand-off it answers: Guidance it carried over from the Draft waiting stays with that
  Draft, so a Hand-off's latest Draft changes only when a person answers that Hand-off.
- the first Draft for a Business makes it Claimed, whether it passed or failed.
- a Draft's kind is decided here, once, and stored with it: a first email is one; any other is
  a Follow-up when the Thread's latest message is the Client's own approved email (it follows
  that email up, as when Guidance answers a Hand-off after the reply Draft for the same reply
  was approved), and a reply otherwise. A run appends the replies it read to their Threads
  before its Drafts enter, so a reply Draft answering one finds it there. Nothing works the
  kind out again: an email approved from the Draft, and its Outbox entry, carry the same kind.

A Draft the run withdraws because it no longer holds (its Business Suppressed, a Fact it used
no longer in force with the detail it was written from) goes through :meth:`ThreadSave.withdraw`,
before any Draft written in its place enters. A Business Suppressed since the snapshot is no
change to its Thread: only a run Suppresses one, saving the Stop as soon as it knows it, and that
run withdraws the Draft waiting there itself.

The interface is :func:`snapshot` before the model calls, :func:`saving` after, and the
``change``, ``enter`` and ``withdraw`` of the :class:`ThreadSave` it yields. It is internal to
the core: run.py and guidance.py use it, and its tests drive it against a real memory.
"""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime

from outreach.addresses import same_business
from outreach.domain import (
    Business,
    Draft,
    DraftKind,
    DraftStatus,
    Fact,
    HandOffRequest,
    ItemKind,
    MessageKind,
    RoleUsage,
)
from outreach.drafting import FirstEmail, ReplyEmail, check_failure
from outreach.memory import Memory


@dataclass(frozen=True)
class Snapshot:
    """Every Thread as read before the models were asked: what a save is planned against."""

    #: Every Business drafted for or contacted, by domain.
    businesses: Mapping[str, Business]
    #: The Draft waiting on each Thread that has one, by Thread, oldest first, as it stood: a
    #: person's later edit makes it a different Draft.
    waiting: Mapping[str, Draft]


def snapshot(memory: Memory) -> Snapshot:
    """Read every Thread as it stands, for a save to be planned against."""
    return Snapshot(
        businesses=memory.businesses(),
        waiting={draft.thread: draft for draft in memory.queue()},
    )


@dataclass(frozen=True)
class Change:
    """What changed on a Thread since the snapshot."""

    #: The Thread, as it is named now.
    thread: str
    #: One line, such as "Draft 4 was edited" or "Acme was drafted for or contacted".
    what: str


class ThreadChangedError(Exception):
    """A Draft was to enter a Thread that changed since the snapshot. Nothing was saved."""

    def __init__(self, change: Change) -> None:
        super().__init__(f"Thread {change.thread} changed ({change.what})")
        self.change = change


@dataclass(frozen=True)
class RunItem:
    """The item of a run a Draft was written for, as the run's decision names it. A failed Draft
    opens a Hand-off on it."""

    run_id: int
    kind: ItemKind
    id: str


@dataclass(frozen=True)
class OutsideRun:
    """A Draft written outside a run, from the Guidance a person gave on a Hand-off: when, the run
    date its Fact sheet was read as at, what writing and checking it cost, and the Facts in force
    it was written from, which say whether it still holds. A failed one is recorded on that
    Hand-off."""

    handoff_id: int
    written_at: datetime
    facts_as_at: date
    usage: tuple[RoleUsage, ...]
    #: In Fact sheet order.
    facts: tuple[Fact, ...]


@dataclass(frozen=True)
class Entered:
    """What a Draft entering its Thread did."""

    #: The Draft as saved: queued, or failed.
    draft: Draft
    #: The Draft that was waiting, withdrawn now that the new one takes its place. None when none
    #: was waiting, or the new one failed.
    replaced: Draft | None
    #: For a failed Draft a run wrote, the Hand-off to open, carrying it. None otherwise.
    handoff: HandOffRequest | None


class ThreadSave:
    """Drafts entering their Threads inside one transaction, against a snapshot taken before the
    models were asked. Made by :func:`saving`."""

    def __init__(self, memory: Memory, changes: Mapping[str, Change]) -> None:
        self._memory = memory
        self._changes = changes

    def change(self, domain: str) -> Change | None:
        """What changed on a Business's Thread since the snapshot; None when nothing did. A
        domain and its subdomains are one Business (addresses.py's ``same_business``), so a
        Business drafted for or contacted at either is a change to both."""
        if (change := self._changes.get(domain)) is not None:
            return change
        return next(
            (change for changed, change in self._changes.items() if same_business(changed, domain)),
            None,
        )

    def enter(
        self,
        email: FirstEmail | ReplyEmail,
        written_for: RunItem | OutsideRun,
        *,
        replacing: str | None = None,
    ) -> Entered:
        """Add a checked email to its Business's Thread, as the module describes.

        ``replacing`` is the reason the Draft waiting on the Thread is withdrawn with when this
        one passed its checks and takes its place; a failed one replaces nothing.

        Raises ThreadChangedError, saving nothing, when the Thread changed since the snapshot,
        and ValueError when this one passed, a Draft is waiting and no ``replacing`` says why it
        goes: a Thread never has two Drafts waiting.
        """
        if (change := self.change(email.domain)) is not None:
            raise ThreadChangedError(change)
        failed = bool(email.failed)
        replaced = None
        if not failed and (waiting := self._memory.waiting_draft(email.domain)) is not None:
            if replacing is None:
                raise ValueError(
                    f"Thread {waiting.thread} has Draft {waiting.id} waiting already, and a "
                    "Thread never has two"
                )
            self._memory.withdraw_draft(waiting.id, replacing)
            replaced = waiting.id
        business = self._memory.businesses().get(email.domain)
        if business is None:
            assert isinstance(email, FirstEmail), "only a first email is written to a new Business"
            business = self._memory.claim(email.prospect)
        guidance = email.guidance
        if failed:
            answered = written_for.handoff_id if isinstance(written_for, OutsideRun) else None
            guidance = tuple(given for given in guidance if given.handoff_id == answered)
        draft_id = self._memory.add_draft(
            run_id=written_for.run_id if isinstance(written_for, RunItem) else None,
            domain=business.domain,
            recipient=email.recipient,
            subject=email.subject,
            text=email.text,
            facts_used=email.facts_used,
            checks=email.checks,
            status=DraftStatus.FAILED if failed else DraftStatus.QUEUED,
            kind=self._kind(email),
            answers=email.answers,
            guidance=guidance,
        )
        handoff = None
        if isinstance(written_for, OutsideRun):
            self._memory.written_outside_run(
                draft_id,
                written_for.written_at,
                written_for.facts_as_at,
                written_for.usage,
                written_for.facts,
            )
            if failed:
                reason = check_failure(email.checks)[1]
                self._memory.guidance_failed(draft_id, written_for.handoff_id, reason)
        elif failed:
            cause, summary = check_failure(email.checks)
            handoff = HandOffRequest(
                thread=business.thread,
                business=business.name,
                cause=cause,
                summary=summary,
                run_id=written_for.run_id,
                item_kind=written_for.kind,
                item_id=written_for.id,
                draft_id=draft_id,
            )
        return Entered(
            draft=self._draft(draft_id),
            replaced=None if replaced is None else self._draft(replaced),
            handoff=handoff,
        )

    def _kind(self, email: FirstEmail | ReplyEmail) -> DraftKind:
        """What an email is in its Thread, as the module describes."""
        if isinstance(email, FirstEmail):
            return DraftKind.FIRST_EMAIL
        latest = self._memory.latest_message(email.domain)
        if latest is not None and latest.kind is MessageKind.EMAIL:
            return DraftKind.FOLLOW_UP
        return DraftKind.REPLY

    def withdraw(self, draft: Draft, reason: str) -> bool:
        """Withdraw a Draft that no longer holds, such as one whose Business was Suppressed or
        that used a Fact no longer in force with the detail it was written from, whatever a
        person did to it meanwhile. Returns whether it was still waiting: one that is not is left
        as it is."""
        return self._memory.withdraw_draft(draft.id, reason)

    def _draft(self, draft_id: int) -> Draft:
        found = self._memory.draft(draft_id)
        assert found is not None
        return found


@contextmanager
def saving(memory: Memory, planned: Snapshot) -> Iterator[ThreadSave]:
    """One transaction for Drafts to enter their Threads, against what was planned: every Thread
    is compared with the snapshot first. Everything written inside the block is kept together,
    or not at all."""
    with memory.transaction():
        yield ThreadSave(memory, _changes(memory, planned))


def _changes(memory: Memory, planned: Snapshot) -> dict[str, Change]:
    """Each Business's Thread that changed since the snapshot, by domain: one drafted for or
    contacted since, or whose waiting Draft was approved, rejected, withdrawn or edited, or that
    had none and has one now."""
    waiting = {draft.thread: draft for draft in memory.queue()}
    changes = {}
    for domain, business in memory.businesses().items():
        thread = business.thread
        if domain not in planned.businesses:
            changes[domain] = Change(thread, f"{business.name} was drafted for or contacted")
            continue
        before, after = planned.waiting.get(thread), waiting.get(thread)
        if before is None and after is None:
            continue
        if before is None:
            assert after is not None
            what = f"Draft {after.id} was queued"
        elif after is None or after.id != before.id:
            found = memory.draft(before.id)
            what = f"Draft {before.id} was {found.status if found else 'removed'}"
        elif after.edited_at != before.edited_at:
            what = f"Draft {before.id} was edited"
        else:
            continue
        changes[domain] = Change(thread, what)
    return changes
