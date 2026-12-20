"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and the time of
an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel

from outreach.checks import check_draft
from outreach.client import (
    Client,
    ClientFolderError,
    Identity,
    append_to_outbox_file,
    load_client,
    read_do_not_contact,
    read_fact_sheet,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.client import read_identity as read_identity_file
from outreach.domain import (
    Alert,
    Business,
    CheckResult,
    Decision,
    Draft,
    DraftStatus,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    NotFoundError,
    OutboxEntry,
    Outcome,
    Prospect,
    RefusedError,
    RoleUsage,
    Run,
    RunStatus,
    Thread,
    ThreadSummary,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest, Role, Usage
from outreach.roles import decide_prospect, review_draft, write_first_email
from outreach.rules import SystemRule, check_prospects, contact_refusal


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
    #: For each role the run asked, in role order: calls, tokens and cost.
    usage: tuple[RoleUsage, ...] = ()

    @property
    def nothing_new(self) -> bool:
        """Every item for the date was already processed, so nothing changed."""
        return self.run_id is None


class _Meter:
    """Passes each question on to a model, and keeps what every call cost by role."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._calls: list[tuple[Role, Usage]] = []

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        try:
            reply = self._model.ask(request)
        except ModelError as error:
            if error.usage is not None:
                self._calls.append((request.role, error.usage))
            raise
        self._calls.append((request.role, reply.usage))
        return reply

    def usage(self) -> tuple[RoleUsage, ...]:
        """Calls, tokens and cost for each role and the model that answered, in role order."""
        totals: dict[tuple[Role, str], RoleUsage] = {}
        for role, call in sorted(self._calls, key=lambda c: list(Role).index(c[0])):
            total = totals.get((role, call.model), RoleUsage(role, call.model, 0, 0, 0, 0.0))
            totals[role, call.model] = RoleUsage(
                role=role,
                model=call.model,
                calls=total.calls + 1,
                input_tokens=total.input_tokens + call.input_tokens,
                output_tokens=total.output_tokens + call.output_tokens,
                cost_usd=total.cost_usd + call.cost_usd,
            )
        return tuple(totals.values())


@dataclass(frozen=True)
class _FirstEmail:
    prospect: Prospect
    subject: str
    text: str
    facts_used: tuple[str, ...]
    #: Every check's result, passes included.
    checks: tuple[CheckResult, ...]

    @property
    def failed(self) -> tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if not check.passed)


@dataclass(frozen=True)
class _NewHandOff:
    """A Hand-off a run opens for a Prospect, with the failed first email it carries, if any."""

    prospect: Prospect
    cause: HandOffCause
    summary: str
    email: _FirstEmail | None = None


def run_day(client_folder: Path, run_date: date, model: Model) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.

    Every item is processed once per run date. When every item for the date already has
    been, the run reports nothing new: nothing is decided, changed or logged.

    Each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    A first email that passes the code checks and the Reviewer is queued; one that fails
    either, and a Prospect the Decider is unsure about, goes to a person as a Hand-off.

    A Prospect a model gives no usable answer about is deferred: it gets no Draft and is not
    marked processed, the rest of the run carries on, and the run completes with deferred
    items. A later run of the same date takes up only the deferred ones.
    """
    require_client_folder(client_folder)
    try:
        facts = read_fact_sheet(client_folder)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    with open_memory(client_folder) as memory:
        processed = memory.processed(run_date, ItemKind.PROSPECT)
        businesses = memory.businesses()
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    if not prospects:
        return RunResult(
            run_id=None,
            client_name=client.identity.name,
            run_date=run_date,
            status=RunStatus.COMPLETED,
            decisions=(),
        )
    first_email_facts = {
        name: detail
        for name, detail in facts.items()
        if name not in client.rules.first_email_leaves_out
    }
    decisions = check_prospects(
        prospects, client.rules.field_rules, client.do_not_contact, businesses
    )
    meter = _Meter(model)
    queued: list[_FirstEmail] = []
    handoffs: list[_NewHandOff] = []
    for index, prospect in enumerate(prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        try:
            decision = decide_prospect(meter, prospect, client.rules.judgement_rules)
            email = None
            if decision.outcome is Outcome.DRAFT:
                email = _first_email(meter, client, first_email_facts, prospect)
        except ModelError as error:
            decisions[index] = _deferred(prospect, error)
            continue
        if email is not None and email.failed:
            handoff = _failed_draft(email)
            decision = _handed_off(decision, handoff)
            handoffs.append(handoff)
        elif email is not None:
            queued.append(email)
        elif decision.outcome is Outcome.HAND_OFF:
            handoffs.append(_NewHandOff(prospect, HandOffCause.DECIDER_UNSURE, decision.reason))
        decisions[index] = decision
    deferred = {d.item_id for d in decisions if d.outcome is Outcome.DEFERRED}
    status = RunStatus.COMPLETED_WITH_DEFERRED if deferred else RunStatus.COMPLETED
    usage = meter.usage()
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_usage(run_id, usage)
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        for email in queued:
            _add_first_email(memory, run_id, email, DraftStatus.QUEUED)
        for handoff in handoffs:
            draft_id = None
            if handoff.email is not None:
                draft_id = _add_first_email(memory, run_id, handoff.email, DraftStatus.FAILED)
            memory.add_handoff(
                run_id,
                ItemKind.PROSPECT,
                handoff.prospect.id,
                thread=handoff.prospect.id,
                business=handoff.prospect.business_name,
                cause=handoff.cause,
                summary=handoff.summary,
                draft_id=draft_id,
            )
        memory.mark_processed(
            run_date, ItemKind.PROSPECT, [p.id for p in prospects if p.id not in deferred]
        )
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
        usage=usage,
    )


def _first_email(
    model: Model, client: Client, facts: Mapping[str, str], prospect: Prospect
) -> _FirstEmail:
    """The Writer writes the email; code sets the subject, appends the unsubscribe line and
    runs the code checks; the Reviewer then checks it against the Facts it was written from.
    The Reviewer is not asked about an email a code check failed."""
    written = write_first_email(model, client.skill.body, client.identity, facts, prospect)
    text = f"{written.body.rstrip()}\n\n{client.identity.unsubscribe_line}"
    checks = check_draft(
        text,
        client_name=client.identity.name,
        unsubscribe_line=client.identity.unsubscribe_line,
        promise_wording=client.rules.promise_wording,
    )
    if all(check.passed for check in checks):
        checks = (*checks, review_draft(model, client.identity, facts, text))
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=text,
        facts_used=tuple(written.facts_used),
        checks=checks,
    )


def _failed_draft(email: _FirstEmail) -> _NewHandOff:
    """The Hand-off for a first email that failed its checks, with the one-line reason.

    The Reviewer is asked only once every code check has passed, so a failed Reviewer is the
    one failure there is."""
    reviewer_failed = email.failed[0].name == SystemRule.REVIEWER
    return _NewHandOff(
        prospect=email.prospect,
        cause=HandOffCause.REVIEWER if reviewer_failed else HandOffCause.DRAFT_CHECK,
        summary="; ".join(check.reason for check in email.failed),
        email=email,
    )


#: The rule a decision names when an item's Draft failed, for each cause.
_FAILED_DRAFT_RULE = {
    HandOffCause.DRAFT_CHECK: SystemRule.DRAFT_CHECK,
    HandOffCause.REVIEWER: SystemRule.REVIEWER,
}


def _handed_off(decision: Decision, handoff: _NewHandOff) -> Decision:
    """The decision on an item whose Draft failed, so went to a person instead of the queue."""
    return replace(
        decision,
        outcome=Outcome.HAND_OFF,
        rule=str(_FAILED_DRAFT_RULE[handoff.cause]),
        reason=handoff.summary,
    )


def _add_first_email(memory: Memory, run_id: int, email: _FirstEmail, status: DraftStatus) -> int:
    return memory.add_first_email(
        run_id,
        email.prospect,
        email.subject,
        email.text,
        email.facts_used,
        email.checks,
        status,
    )


def _deferred(prospect: Prospect, error: ModelError) -> Decision:
    """A Prospect a model gave no usable answer about: no Draft, and the error as the reason."""
    return Decision(
        item_kind=ItemKind.PROSPECT,
        item_id=prospect.id,
        subject=prospect.business_name,
        outcome=Outcome.DEFERRED,
        rule=SystemRule.MODEL_ERROR,
        reason=" ".join(str(error).split()),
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


def read_identity(client_folder: Path) -> Identity:
    """How the Client appears: its identity file, read fresh. Raises ClientFolderError naming
    the problem when the file is missing or invalid."""
    return read_identity_file(require_client_folder(client_folder))


def list_threads(client_folder: Path) -> list[ThreadSummary]:
    """One row per Business with at least one message or a queued Draft, each saying whether a
    Draft waits on its Thread, in the order the Businesses were first drafted for."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.threads()


def read_thread(client_folder: Path, thread: str) -> Thread:
    """A Business's Thread, named as replies name it: its messages in order, every Draft written
    for it whatever its status, and each of the Business's Prospects with its decision.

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


def list_handoffs(client_folder: Path) -> list[HandOff]:
    """The open Hand-offs, oldest first, each with any failed Draft it carries."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.handoffs(HandOffStatus.OPEN)


def resolve_handoff(client_folder: Path, handoff_id: int, note: str) -> HandOff:
    """Close an open Hand-off with a person's note. No email is drafted.

    Raises RefusedError, saying why, for a Hand-off that does not exist or is not open, or for a
    note with nothing in it.
    """
    note = note.strip()
    if not note:
        raise RefusedError(f"Hand-off {handoff_id} needs a note to be resolved")
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        handoff = memory.handoff(handoff_id)
        if handoff is None:
            raise RefusedError(f"There is no Hand-off {handoff_id}")
        if handoff.status is not HandOffStatus.OPEN:
            raise RefusedError(f"Hand-off {handoff_id} is already {handoff.status}")
        memory.resolve_handoff(handoff_id, note)
    return replace(handoff, status=HandOffStatus.RESOLVED, note=note)


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first: its status, any alert, the Prospects and replies
    it read, its counts by outcome, and each role's calls, tokens and cost."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.runs()


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
