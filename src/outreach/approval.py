"""A person's actions on a waiting Draft (approving, editing, rejecting) and logging a
contact made outside the pipeline. The caller reads the clock and passes the time in."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from outreach.addresses import AddressProblem, read_domain, same_business
from outreach.client import append_to_outbox_file, load_client
from outreach.csv_files import read_do_not_contact, read_fact_sheet, read_fact_sheet_in_force
from outreach.domain import (
    Business,
    Draft,
    DraftStatus,
    HandOffStatus,
    LoggedContact,
    NotFoundError,
    OutboxEntry,
    RefusedError,
    thread_key,
)
from outreach.memory import Memory, open_memory
from outreach.own_files import require_client_folder
from outreach.reads import list_queue
from outreach.rules import (
    SystemRule,
    business_of,
    contact_refusal,
    logged_contact_refusal,
)


def approve(client_folder: Path, draft_id: int, approved_at: datetime) -> OutboxEntry:
    """Approve a Draft: the only way anything reaches the Outbox. Nothing is sent.

    ``approved_at`` is the real time the person approved it; the caller reads the clock.
    In one transaction the Draft is marked approved, appended to its Thread as an email,
    its Business marked Contacted, its Outbox entry recorded, and each open Hand-off whose
    Guidance it was written from resolved, with that Guidance as the note; the entry is then
    appended to the Client's Outbox file.

    A Draft holds only while every Fact it used is still in force with the detail it was written
    from. The Facts in force are read fresh, as a run reads them: the Fact sheet file with every
    Fact change dated on or before the Client's latest run date applied (see
    ``read_fact_sheet_in_force``). A Fact whose detail changed, by a Fact change or an edit of
    the Fact sheet, or that is no longer on the Fact sheet, no longer holds; every run withdraws
    a queued Draft that used one and redrafts it from the Facts in force.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing,
    when the Draft is not queued, the Guarantees, checked again now, forbid contacting its
    Business, or it no longer holds (the refusal names each Fact, and says the next run
    redrafts it). Raises ClientFolderError, changing nothing, when the do-not-contact list or
    the Facts in force cannot be read.
    """
    folder = require_client_folder(client_folder)
    do_not_contact = read_do_not_contact(folder)
    with open_memory(folder) as memory, memory.transaction():
        business = _require_queued(memory, draft_id, "approved")
        if (refusal := contact_refusal(business, do_not_contact)) is not None:
            raise RefusedError(refusal)
        in_force = _facts_in_force(folder, memory.latest_run_date())
        if no_longer := memory.facts_no_longer_in_force(draft_id, in_force):
            raise RefusedError(
                f"Draft {draft_id} used {no_longer.said()}; the next run withdraws it and "
                "redrafts it from the Facts in force"
            )
        entry = memory.approve(draft_id, approved_at)
        approved = memory.draft(draft_id)
        assert approved is not None
        for given in approved.guidance:
            handoff = memory.handoff(given.handoff_id)
            if handoff is not None and handoff.status is HandOffStatus.OPEN:
                memory.resolve_handoff(given.handoff_id, given.text)
    append_to_outbox_file(client_folder, entry)
    return entry


@dataclass(frozen=True)
class ApproveAllResult:
    """What approving every queued Draft did."""

    #: The Outbox entries written, in queue order.
    approved: tuple[OutboxEntry, ...]
    #: Draft id -> why its approval was refused. A refused Draft stays queued.
    refused: Mapping[int, str]


def approve_all(client_folder: Path, approved_at: datetime) -> ApproveAllResult:
    """Approve every queued Draft, oldest first, each through :func:`approve`.

    A refused approval leaves that Draft queued and does not stop the rest.
    """
    approved = []
    refused = {}
    for draft in list_queue(client_folder):
        try:
            approved.append(approve(client_folder, draft.id, approved_at))
        except RefusedError as refusal:
            refused[draft.id] = refusal.reason
    return ApproveAllResult(approved=tuple(approved), refused=refused)


#: The most characters a person's edit of a Draft's body may have: far more than an email here
#: needs.
MAX_BODY_LENGTH = 10_000


def edit_draft(client_folder: Path, draft_id: int, body: str, edited_at: datetime) -> Draft:
    """A person's edit of a queued Draft's body, saved if it passes every code check.

    ``edited_at`` is the real time the person saved it; the caller reads the clock. Code keeps
    the subject and appends the unsubscribe line to ``body``, so neither can be edited away; a
    body that holds the line already keeps it once, at the end. The Reviewer is not asked again:
    the Draft keeps its verdict on the Writer's text. The Writer's text is kept, and so are the
    Facts it used. Editing again replaces the edit. Returns the Draft as edited.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing, when
    the Draft is not queued, the Guarantees, checked again now, forbid contacting its Business,
    the body is longer than ``MAX_BODY_LENGTH`` characters, or the edit fails a code check
    (naming each check it failed and why).
    """
    client = load_client(client_folder)
    with open_memory(client_folder) as memory, memory.transaction():
        business = _require_queued(memory, draft_id, "edited")
        if (refusal := contact_refusal(business, client.do_not_contact)) is not None:
            raise RefusedError(refusal)
        if len(body) > MAX_BODY_LENGTH:
            raise RefusedError(
                f"The new body is {len(body):,} characters long; a Draft's body can be at most "
                f"{MAX_BODY_LENGTH:,}"
            )
        # A body pasted whole from the Draft holds the line code appends: it is kept once.
        text, checks = client.draft_standard.finish(body)
        if failed := [check for check in checks if not check.passed]:
            raise RefusedError(
                "; ".join(f"Failed the {check.name} check: {check.reason}" for check in failed)
            )
        draft = memory.draft(draft_id)
        assert draft is not None
        # The Reviewer judged the Writer's text and is not asked again: its verdict stays.
        reviewer = tuple(check for check in draft.checks if check.name == SystemRule.REVIEWER)
        memory.edit_draft(draft_id, text, (*checks, *reviewer), edited_at)
        edited = memory.draft(draft_id)
    assert edited is not None
    return edited


def reject(client_folder: Path, draft_id: int) -> None:
    """Reject a Draft. Its Business stays uncontacted, and is never drafted for again.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing,
    when the Draft is not queued.
    """
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        _require_queued(memory, draft_id, "rejected")
        memory.reject(draft_id)


def log_contact(
    client_folder: Path, email: str, business: str, summary: str, contacted_at: datetime
) -> LoggedContact:
    """Record a contact with a Business made outside the pipeline, such as by another agent, so
    that the pipeline never contacts that Business again. Nothing is drafted, approved or
    written to the Outbox.

    ``email`` is the address contacted, or just its domain, also written ``@domain``, read as
    addresses.py reads one: the domain, lower-cased, identifies the Business, and a domain and
    its subdomains are the same Business. ``business`` is its name and ``summary`` one line
    saying what the contact was. ``contacted_at`` is when it happened; the caller reads the
    clock. The Business becomes Contacted, with its Thread named by its domain.

    Raises RefusedError, changing nothing, when the Guarantees, checked against memory and the
    do-not-contact list read fresh, forbid it: the Business is Suppressed or on the
    do-not-contact list, or already Claimed or Contacted. So does a contact with no domain,
    more than one address, no name or no summary, and one whose domain already names another
    Business's Thread.
    """
    domain = read_domain(email)
    name, summary = business.strip(), summary.strip()
    if domain is AddressProblem.MISSING:
        raise RefusedError("A logged contact needs an email address or domain")
    if domain is AddressProblem.SEVERAL:
        raise RefusedError(f'More than one email address in "{email.strip()}": log each alone')
    if isinstance(domain, AddressProblem):
        raise RefusedError(f'No email domain in "{email.strip()}"')
    if not name:
        raise RefusedError("A logged contact needs the Business's name")
    if not summary:
        raise RefusedError("A logged contact needs a summary")
    do_not_contact = read_do_not_contact(require_client_folder(client_folder))
    with open_memory(client_folder) as memory, memory.transaction():
        known = business_of(domain, memory.businesses())
        if (refusal := logged_contact_refusal(name, domain, known, do_not_contact)) is not None:
            raise RefusedError(refusal)
        owner = next(
            (
                business
                for thread, business in memory.named_threads().items()
                if thread_key(thread) == thread_key(domain)
            ),
            None,
        )
        if owner is not None and owner.domain and not same_business(owner.domain, domain):
            raise RefusedError(
                f"Thread {owner.thread} is already {owner.name}'s, so {domain} cannot name the "
                "Thread of a logged contact"
            )
        logged = memory.add_contact(domain, name, summary, contacted_at)
    return LoggedContact(business=logged, summary=summary, contacted_at=contacted_at)


def _facts_in_force(folder: Path, latest_run_date: date | None) -> dict[str, str]:
    """The Facts in force, read fresh: as at the Client's latest run date; before its first run,
    the Fact sheet file alone."""
    if latest_run_date is None:
        return read_fact_sheet(folder)
    return read_fact_sheet_in_force(folder, latest_run_date).details()


def _require_queued(memory: Memory, draft_id: int, action: str) -> Business:
    """The queued Draft's Business. Refuses a Draft that is not queued."""
    found = memory.draft_status(draft_id)
    if found is None:
        raise NotFoundError(f"there is no Draft {draft_id}")
    status, business = found
    if status is not DraftStatus.QUEUED:
        raise RefusedError(f"Draft {draft_id} is {status}; only a queued Draft can be {action}")
    return business
