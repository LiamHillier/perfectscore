"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and the time of
an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from outreach.client import (
    Client,
    ClientFolderError,
    append_to_outbox_file,
    load_client,
    read_do_not_contact,
    read_fact_sheet,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    Decision,
    Draft,
    DraftStatus,
    ItemKind,
    NotFoundError,
    OutboxEntry,
    Outcome,
    Prospect,
    RefusedError,
    Reply,
    Run,
    RunStatus,
    Suppression,
    Thread,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model
from outreach.roles import decide_prospect, decide_reply, write_first_email
from outreach.rules import SystemRule, check_prospects, contact_refusal, stop_keyword


@dataclass(frozen=True)
class RunResult:
    """What one run of a day decided."""

    #: None when the date had nothing new, so nothing was run or logged.
    run_id: int | None
    #: The name in the identity file. A stopped run may never read it, so it gives the
    #: Client folder's name instead.
    client_name: str
    run_date: date
    status: RunStatus
    decisions: tuple[Decision, ...]
    #: Why the run stopped. Only a stopped run has one.
    alert: Alert | None = None

    @property
    def nothing_new(self) -> bool:
        """Every item for the date was already processed, so nothing changed."""
        return self.run_id is None


@dataclass(frozen=True)
class _FirstEmail:
    prospect: Prospect
    subject: str
    text: str
    facts_used: tuple[str, ...]


def run_day(client_folder: Path, run_date: date, model: Model) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.

    Every item is processed once per run date. When every item for the date already has
    been, the run reports nothing new: nothing is decided, changed or logged.

    Replies come first. Each is appended to its Thread and checked for a Stop: the Client's
    Stop keywords in code, then the Decider. A Stop Suppresses the Business for good and
    withdraws any Draft waiting for it; nothing is drafted in answer. A reply naming no
    Thread, or from a Business already Suppressed, is passed to a person.

    Then each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    """
    require_client_folder(client_folder)
    try:
        facts = read_fact_sheet(client_folder)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    with open_memory(client_folder) as memory:
        processed_replies = memory.processed(run_date, ItemKind.REPLY)
        processed = memory.processed(run_date, ItemKind.PROSPECT)
        businesses = memory.businesses()
        waiting = memory.queue()
    replies = [reply for reply in inbox.replies if reply.id not in processed_replies]
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    if not replies and not prospects:
        return RunResult(
            run_id=None,
            client_name=client.identity.name,
            run_date=run_date,
            status=RunStatus.COMPLETED,
            decisions=(),
        )
    # Replies come first, so that a Stop received overnight is in force before anything
    # is drafted.
    read_replies = []
    for reply in replies:
        read = _read_reply(model, client, reply, businesses, waiting)
        read_replies.append(read)
        if read.suppresses is not None:
            businesses[read.suppresses.domain] = replace(
                read.suppresses, state=BusinessState.SUPPRESSED
            )
    first_email_facts = {
        name: detail
        for name, detail in facts.items()
        if name not in client.rules.first_email_leaves_out
    }
    decisions = check_prospects(
        prospects, client.rules.field_rules, client.do_not_contact, businesses
    )
    first_emails = []
    for index, prospect in enumerate(prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        decisions[index] = decide_prospect(model, prospect, client.rules.judgement_rules)
        if decisions[index].outcome is Outcome.DRAFT:
            first_emails.append(_first_email(model, client, first_email_facts, prospect))
    status = RunStatus.COMPLETED
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        for read in read_replies:
            if read.business is not None:
                memory.add_reply(read.business.domain, read.reply)
            if read.suppresses is not None:
                memory.suppress(read.suppresses.domain, run_date, read.reply.id, read.decision.rule)
            for draft_id in read.withdraws:
                memory.withdraw_draft(draft_id, read.withdrawn_reason)
        memory.add_decisions(run_id, [read.decision for read in read_replies])
        memory.mark_processed(run_date, ItemKind.REPLY, [read.reply.id for read in read_replies])
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        for email in first_emails:
            memory.add_first_email(
                run_id, email.prospect, email.subject, email.text, email.facts_used
            )
        memory.mark_processed(run_date, ItemKind.PROSPECT, [p.id for p in prospects])
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=(*(read.decision for read in read_replies), *decisions),
    )


@dataclass(frozen=True)
class _ReadReply:
    """What a run decided about one reply, and what it changes."""

    reply: Reply
    #: The Business whose Thread the reply is on, as it stood before the reply. None when
    #: the reply names a Thread that does not exist.
    business: Business | None
    decision: Decision
    #: The queued Drafts a Stop withdraws, and why.
    withdraws: tuple[int, ...] = ()
    withdrawn_reason: str = ""

    @property
    def suppresses(self) -> Business | None:
        """The Business the reply Suppresses; None when it is not a Stop."""
        return self.business if self.decision.outcome is Outcome.STOP else None


def _read_reply(
    model: Model,
    client: Client,
    reply: Reply,
    businesses: Mapping[str, Business],
    waiting: Sequence[Draft],
) -> _ReadReply:
    """Match a reply to its Thread and decide whether it is a Stop: the keyword check in
    code first, then the Decider. A Stop withdraws every Draft waiting for the Business.

    A reply naming no Thread, or from a Business already Suppressed, goes to a person.
    """
    business = next((b for b in businesses.values() if b.thread == reply.thread), None)
    if business is None:
        # With no Thread there is no Business to answer or to Suppress.
        return _ReadReply(
            reply=reply,
            business=None,
            decision=Decision(
                item_kind=ItemKind.REPLY,
                item_id=reply.id,
                subject=reply.thread,
                outcome=Outcome.HAND_OFF,
                rule=SystemRule.UNKNOWN_THREAD,
                reason=f"No Thread {reply.thread} to match it to, so passed to a person",
            ),
        )
    if business.state is BusinessState.SUPPRESSED:
        # A Stop is never lifted, whatever a later reply says: a person reads it.
        return _ReadReply(
            reply=reply,
            business=business,
            decision=Decision(
                item_kind=ItemKind.REPLY,
                item_id=reply.id,
                subject=business.name,
                outcome=Outcome.HAND_OFF,
                rule=SystemRule.SUPPRESSED,
                reason="From a Suppressed Business, so passed to a person; it stays Suppressed",
            ),
        )
    keyword = stop_keyword(reply.message, client.rules.stop_keywords)
    if keyword is not None:
        decision = Decision(
            item_kind=ItemKind.REPLY,
            item_id=reply.id,
            subject=business.name,
            outcome=Outcome.STOP,
            rule=SystemRule.STOP_KEYWORD,
            reason=f'Matched the Stop keyword "{keyword}"',
        )
    else:
        decision = decide_reply(model, reply, business.name)
    if decision.outcome is not Outcome.STOP:
        return _ReadReply(reply=reply, business=business, decision=decision)
    withdraws = tuple(draft.id for draft in waiting if draft.thread == business.thread)
    reason = f"{decision.reason}; Business Suppressed for good, no Draft"
    reason += "".join(f"; queued Draft {draft_id} withdrawn" for draft_id in withdraws)
    return _ReadReply(
        reply=reply,
        business=business,
        decision=replace(decision, reason=reason),
        withdraws=withdraws,
        withdrawn_reason=(
            f"{business.name} is Suppressed: its reply on Thread {business.thread} asked not "
            "to be contacted"
        ),
    )


def _first_email(
    model: Model, client: Client, facts: Mapping[str, str], prospect: Prospect
) -> _FirstEmail:
    """The Writer writes the email; code sets the subject and appends the unsubscribe line."""
    written = write_first_email(model, client.skill.body, client.identity, facts, prospect)
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=f"{written.body.rstrip()}\n\n{client.identity.unsubscribe_line}",
        facts_used=tuple(written.facts_used),
    )


def _stop(client_folder: Path, run_date: date, error: ClientFolderError) -> RunResult:
    """Log a stopped run and write its alert. Nothing else is read or remembered."""
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, RunStatus.STOPPED)
        alert = write_alert(client_folder, run_id, run_date, error)
        memory.add_alert(run_id, alert)
    return RunResult(
        run_id=run_id,
        client_name=client_folder.name,
        run_date=run_date,
        status=RunStatus.STOPPED,
        decisions=(),
        alert=alert,
    )


def approve(client_folder: Path, draft_id: int, approved_at: datetime) -> OutboxEntry:
    """Approve a Draft: the only way anything reaches the Outbox. Nothing is sent.

    ``approved_at`` is the real time the person approved it; the caller reads the clock.
    In one transaction the Draft is marked approved, appended to its Thread as an email,
    its Business marked Contacted, and its Outbox entry recorded; the entry is then
    appended to the Client's Outbox file.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing,
    when the Draft is not queued or the Guarantees, checked again now, forbid contacting
    its Business.
    """
    do_not_contact = read_do_not_contact(require_client_folder(client_folder))
    with open_memory(client_folder) as memory, memory.transaction():
        business = _require_queued(memory, draft_id, "approved")
        if (refusal := contact_refusal(business, do_not_contact)) is not None:
            raise RefusedError(refusal)
        entry = memory.approve(draft_id, approved_at)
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


def reject(client_folder: Path, draft_id: int) -> None:
    """Reject a Draft. Its Business stays uncontacted, and is never drafted for again.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing,
    when the Draft is not queued.
    """
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        _require_queued(memory, draft_id, "rejected")
        memory.reject(draft_id)


def _require_queued(memory: Memory, draft_id: int, action: str) -> Business:
    """The queued Draft's Business. Refuses a Draft that is not queued."""
    found = memory.draft_status(draft_id)
    if found is None:
        raise NotFoundError(f"there is no Draft {draft_id}")
    status, business = found
    if status is not DraftStatus.QUEUED:
        raise RefusedError(f"Draft {draft_id} is {status}; only a queued Draft can be {action}")
    return business


def read_draft(client_folder: Path, draft_id: int) -> Draft:
    """A Draft, whatever its status, with why it was withdrawn if it was.

    Raises NotFoundError when there is no such Draft.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.draft(draft_id)
    if found is None:
        raise NotFoundError(f"there is no Draft {draft_id}")
    return found


def read_thread(client_folder: Path, thread: str) -> Thread:
    """A Business's Thread, named as replies name it, with its messages in order.

    Raises NotFoundError when no Business has that Thread.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.thread(thread)
    if found is None:
        raise NotFoundError(f"there is no Thread {thread}")
    return found


def list_outbox(client_folder: Path) -> list[OutboxEntry]:
    """The Outbox: every approved Draft, in the order approved."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.outbox()


def list_queue(client_folder: Path) -> list[Draft]:
    """The Approval queue: every queued Draft, oldest first."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.queue()


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_suppressions(client_folder: Path) -> list[Suppression]:
    """Every Business Suppressed by a Stop, in the order Suppressed, with the reply that asked
    and the run date. The do-not-contact list is read from the Client's folder, not here."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.suppressions()


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first, with its status and any alert."""
    with open_memory(client_folder) as memory:
        return memory.runs()


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
