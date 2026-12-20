"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and the time of
an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from outreach.client import (
    Client,
    ClientFolderError,
    append_to_outbox_file,
    load_client,
    read_do_not_contact,
    read_fact_sheet_in_force,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.domain import (
    Alert,
    Business,
    Decision,
    Draft,
    DraftStatus,
    Fact,
    FactChange,
    ItemKind,
    NotFoundError,
    OutboxEntry,
    Outcome,
    Prospect,
    RefusedError,
    Run,
    RunStatus,
    Thread,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model
from outreach.roles import decide_prospect, write_first_email
from outreach.rules import SystemRule, check_prospects, closure, contact_refusal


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

    The run works from the effective Fact sheet: the Fact sheet file with every Fact change
    dated on or before the run date applied. Each Fact change not yet recorded is recorded
    as a decision, naming the queued Drafts and the approved emails that used the old
    detail. The Facts in force are kept with the run.

    Each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.

    Last, every Draft queued before the run that no longer holds is withdrawn with a reason:
    its Business is on the do-not-contact list, or a row of this run's list says it no
    longer holds (by a Field rule marked as withdrawing a queued Draft), or it used a Fact
    this run changes. The last is redrafted from the current Facts.
    """
    require_client_folder(client_folder)
    try:
        fact_sheet = read_fact_sheet_in_force(client_folder, run_date)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    with open_memory(client_folder) as memory:
        processed = memory.processed(run_date, ItemKind.PROSPECT)
        businesses = memory.businesses()
        fact_changes = [
            change
            for change in fact_sheet.changes
            if change.id not in memory.processed(change.dated, ItemKind.FACT_CHANGE)
        ]
        quoted = {change.fact: memory.outbox(using_fact=change.fact) for change in fact_changes}
        # Fact name -> the change this run applies to it, when the detail really changed.
        changed = {change.fact: change for change in fact_changes if change.detail != change.was}
        queued = _queued(memory, changed, businesses)
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    if not prospects and not fact_changes:
        return RunResult(
            run_id=None,
            client_name=client.identity.name,
            run_date=run_date,
            status=RunStatus.COMPLETED,
            decisions=(),
        )
    first_email_facts = {
        name: detail
        for name, detail in fact_sheet.details().items()
        if name not in client.rules.first_email_leaves_out
    }
    change_decisions = [
        _fact_change_decision(
            change,
            [item.draft for item in queued if change in item.changes_used],
            quoted[change.fact] if change.fact in changed else [],
        )
        for change in fact_changes
    ]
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
    withdrawals = []
    for item in queued:
        reason = contact_refusal(item.business, client.do_not_contact) or closure(
            item.business, prospects, client.rules.field_rules, run_date
        )
        if reason is not None:
            withdrawals.append(_Withdrawal(item.draft, item.business, reason, redraft=None))
        elif item.changes_used:
            assert item.prospect is not None
            withdrawals.append(
                _Withdrawal(
                    item.draft,
                    item.business,
                    _changed_facts_reason(item.changes_used),
                    redraft=_first_email(model, client, first_email_facts, item.prospect),
                )
            )
    decisions = change_decisions + decisions + [_withdrawal_decision(w) for w in withdrawals]
    status = RunStatus.COMPLETED
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_facts_in_force(run_id, fact_sheet.facts)
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        for email in first_emails:
            memory.add_first_email(
                run_id, email.prospect, email.subject, email.text, email.facts_used
            )
        for withdrawal in withdrawals:
            memory.withdraw_draft(withdrawal.draft.id, withdrawal.reason)
            if (redraft := withdrawal.redraft) is not None:
                memory.add_draft(
                    run_id,
                    withdrawal.business.domain,
                    withdrawal.draft.recipient,
                    redraft.subject,
                    redraft.text,
                    redraft.facts_used,
                )
        memory.mark_processed(run_date, ItemKind.PROSPECT, [p.id for p in prospects])
        for change in fact_changes:
            memory.mark_processed(change.dated, ItemKind.FACT_CHANGE, [change.id])
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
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


@dataclass(frozen=True)
class _Queued:
    """A Draft queued before this run, written from the Facts in force then."""

    draft: Draft
    business: Business
    #: The changes this run applies to Facts it used. It is redrafted when there are any.
    changes_used: list[FactChange]
    #: The Prospect its first email was written to, to redraft it for, when it must be.
    prospect: Prospect | None


@dataclass(frozen=True)
class _Withdrawal:
    """A queued Draft that no longer holds, why, and the Draft that replaces it, if any."""

    draft: Draft
    business: Business
    reason: str
    redraft: _FirstEmail | None


def _queued(
    memory: Memory, changed: Mapping[str, FactChange], businesses: Mapping[str, Business]
) -> list[_Queued]:
    """Every queued Draft, oldest first, with the changes this run applies to Facts it used."""
    by_thread = {business.thread: business for business in businesses.values()}
    queued = []
    for draft in memory.queue():
        business = by_thread[draft.thread]
        used = [changed[name] for name in draft.facts_used if name in changed]
        prospect = None
        if used:
            thread = memory.thread(business.thread)
            if thread is not None and thread.messages:
                # Only first emails are drafted so far: a Draft in a Thread that has an
                # approved email is a reply, which the reply Writer must redraft.
                raise NotImplementedError(f"redrafting the reply waiting in Thread {draft.thread}")
            prospect = memory.first_prospect(business)
        queued.append(_Queued(draft, business, used, prospect))
    return queued


def _changed_facts_reason(changes: Sequence[FactChange]) -> str:
    used = "; ".join(
        f"Used {change.fact}, which changed on {change.dated.isoformat()}" for change in changes
    )
    return f"{used}; redrafted from the current Facts"


def _withdrawal_decision(withdrawal: _Withdrawal) -> Decision:
    return Decision(
        item_kind=ItemKind.DRAFT,
        item_id=str(withdrawal.draft.id),
        subject=withdrawal.draft.business,
        outcome=Outcome.WITHDRAWN,
        rule=SystemRule.WITHDRAWN,
        reason=withdrawal.reason,
    )


def _fact_change_decision(
    change: FactChange, withdrawn: Sequence[Draft], quoted: Sequence[OutboxEntry]
) -> Decision:
    """A Fact change's decision: its new detail, every queued Draft that used the old one
    (each withdrawn), and every approved email that quoted the old one, or that none did.
    A change to the detail already in force changes nothing, and says so."""
    if change.detail == change.was:
        reason = f'Unchanged: "{change.detail}" was already in force'
    else:
        drafts = ", ".join(f"Draft {draft.id} ({draft.thread})" for draft in withdrawn)
        emails = ", ".join(
            f"Draft {entry.draft_id} to {entry.business} ({entry.thread}), approved "
            f"{entry.approved_at.isoformat()}"
            for entry in quoted
        )
        reason = "; ".join(
            [
                f'Now "{change.detail}"',
                f"queued Drafts that used it, withdrawn: {drafts}"
                if drafts
                else "no queued Draft used it",
                f"approved emails that quoted it: {emails}"
                if emails
                else "no approved email quoted it",
            ]
        )
    return Decision(
        item_kind=ItemKind.FACT_CHANGE,
        item_id=change.id,
        subject=change.fact,
        outcome=Outcome.FACT_CHANGED,
        rule=SystemRule.FACT_CHANGE,
        reason=reason,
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
    """A Draft, whatever its status; a withdrawn one with the reason it was withdrawn.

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


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first, with its status and any alert."""
    with open_memory(client_folder) as memory:
        return memory.runs()


def list_facts_in_force(client_folder: Path, run_id: int) -> list[Fact]:
    """The Facts a run worked from, in Fact sheet order, each changed one with the date of
    its change and its detail before. A stopped run has none."""
    with open_memory(client_folder) as memory:
        return memory.facts_in_force(run_id)


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
