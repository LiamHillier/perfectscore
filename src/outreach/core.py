"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and the time of
an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping, Sequence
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
    read_fact_sheet_in_force,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.client import read_identity as read_identity_file
from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    CheckResult,
    Decision,
    Draft,
    DraftStatus,
    Fact,
    FactChange,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    MessageKind,
    NotFoundError,
    OutboxEntry,
    Outcome,
    Prospect,
    RefusedError,
    Reply,
    RoleUsage,
    Run,
    RunStatus,
    Suppression,
    Thread,
    ThreadSummary,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest, Role, Usage
from outreach.roles import decide_prospect, decide_reply, review_draft, write_first_email
from outreach.rules import SystemRule, check_prospects, closure, contact_refusal, stop_keyword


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

    The run works from the effective Fact sheet: the Fact sheet file with every Fact change
    dated on or before the run date applied. Each Fact change not yet recorded is recorded
    as a decision, naming the queued Drafts and the approved emails that used the old
    detail. The Facts in force are kept with the run.

    Replies come next, before any Prospect. Each is appended to its Thread and checked for a
    Stop: the Client's Stop keywords in code, then the Decider. A Stop Suppresses the
    Business for good; nothing is drafted in answer. A reply naming no Thread, or from a
    Business already Suppressed, is passed to a person.

    Then each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    A first email that passes the code checks and the Reviewer is queued; one that fails
    either, and a Prospect the Decider is unsure about, goes to a person as a Hand-off.

    A reply or Prospect a model gives no usable answer about is deferred: it changes nothing
    and is not marked processed, the rest of the run carries on, and the run completes with
    deferred items. A later run of the same date takes up only the deferred ones.

    Last, every Draft queued before the run that no longer holds is withdrawn with a reason:
    its Business is Suppressed by a Stop (this run's or an earlier one) or on the
    do-not-contact list, or a row of this run's list says it no
    longer holds (by a Field rule marked as withdrawing a queued Draft), or it used a Fact
    this run changes. The last is redrafted from the current Facts, through the same checks
    as any first email. When the model gives no usable answer for a redraft, the Fact change
    is deferred and its Draft stays queued, unapprovable, for a later run of the date.
    """
    require_client_folder(client_folder)
    try:
        fact_sheet = read_fact_sheet_in_force(client_folder, run_date)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    with open_memory(client_folder) as memory:
        processed_replies = memory.processed(run_date, ItemKind.REPLY)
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
        waiting = _waiting(memory, changed, businesses)
    replies = [reply for reply in inbox.replies if reply.id not in processed_replies]
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    if not replies and not prospects and not fact_changes:
        return RunResult(
            run_id=None,
            client_name=client.identity.name,
            run_date=run_date,
            status=RunStatus.COMPLETED,
            decisions=(),
        )
    meter = _Meter(model)
    # Replies come first, so that a Stop received overnight is in force before anything
    # is drafted.
    read_replies = []
    for reply in replies:
        read = _read_reply(meter, client, reply, businesses)
        read_replies.append(read)
        if read.suppresses is not None:
            businesses[read.suppresses.domain] = replace(
                read.suppresses, state=BusinessState.SUPPRESSED
            )
    # As the Businesses stand now, so that the last step withdraws every Draft waiting for a
    # Business a Stop above Suppressed.
    waiting = [replace(item, business=businesses[item.business.domain]) for item in waiting]
    first_email_facts = {
        name: detail
        for name, detail in fact_sheet.details().items()
        if name not in client.rules.first_email_leaves_out
    }
    decisions = check_prospects(
        prospects, client.rules.field_rules, client.do_not_contact, businesses
    )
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
            decisions[index] = _deferred(
                ItemKind.PROSPECT, prospect.id, prospect.business_name, error
            )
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
    withdrawals, not_redrafted = _withdrawals(
        meter, client, first_email_facts, waiting, prospects, run_date
    )
    change_decisions = [
        _fact_change_decision(
            change,
            [w.draft for w in withdrawals if change in w.changes_used],
            [
                (item.draft, not_redrafted[item.draft.id])
                for item in waiting
                if item.draft.id in not_redrafted and change in item.changes_used
            ],
            quoted[change.fact] if change.fact in changed else [],
        )
        for change in fact_changes
    ]
    decisions = [
        *change_decisions,
        *(read.decision for read in read_replies),
        *decisions,
        *(_withdrawal_decision(w) for w in withdrawals),
    ]
    deferred = {d.item_id for d in decisions if d.outcome is Outcome.DEFERRED}
    status = RunStatus.COMPLETED_WITH_DEFERRED if deferred else RunStatus.COMPLETED
    usage = meter.usage()
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_usage(run_id, usage)
        memory.add_facts_in_force(run_id, fact_sheet.facts)
        for read in read_replies:
            _remember_reply(memory, run_id, run_date, read)
        memory.mark_processed(
            run_date, ItemKind.REPLY, [read.reply.id for read in read_replies if not read.deferred]
        )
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
        for withdrawal in withdrawals:
            _add_withdrawal(memory, run_id, withdrawal)
        memory.mark_processed(
            run_date, ItemKind.PROSPECT, [p.id for p in prospects if p.id not in deferred]
        )
        for change in fact_changes:
            if change.id not in deferred:
                memory.mark_processed(change.dated, ItemKind.FACT_CHANGE, [change.id])
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
        usage=usage,
    )


@dataclass(frozen=True)
class _ReadReply:
    """What a run decided about one reply, and what it changes."""

    reply: Reply
    #: The Business whose Thread the reply is on, as it stood before the reply. None when
    #: the reply names a Thread that does not exist.
    business: Business | None
    decision: Decision
    #: What sends the reply to a person, and the one-line summary; None when nothing does.
    handoff: tuple[HandOffCause, str] | None = None

    @property
    def suppresses(self) -> Business | None:
        """The Business the reply Suppresses; None when it is not a Stop."""
        return self.business if self.decision.outcome is Outcome.STOP else None

    @property
    def deferred(self) -> bool:
        """A model gave no usable answer: the reply changes nothing and is not processed."""
        return self.decision.outcome is Outcome.DEFERRED


def _read_reply(
    model: Model,
    client: Client,
    reply: Reply,
    businesses: Mapping[str, Business],
) -> _ReadReply:
    """Match a reply to its Thread and decide whether it is a Stop: the keyword check in
    code first, then the Decider.

    A reply naming no Thread, or from a Business already Suppressed, goes to a person. A
    reply the Decider gives no usable answer about is deferred.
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
            handoff=(
                HandOffCause.UNKNOWN_THREAD,
                f"Reply on Thread {reply.thread}, which does not exist: "
                f'"{" ".join(reply.message.split())}"',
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
            handoff=(
                HandOffCause.SUPPRESSED_SENDER,
                "Reply from a Suppressed Business: it stays Suppressed and is never answered",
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
        try:
            decision = decide_reply(model, reply, business.name)
        except ModelError as error:
            decision = _deferred(ItemKind.REPLY, reply.id, business.name, error)
    if decision.outcome is Outcome.STOP:
        decision = replace(
            decision, reason=f"{decision.reason}; Business Suppressed for good, no Draft"
        )
    return _ReadReply(reply=reply, business=business, decision=decision)


def _remember_reply(memory: Memory, run_id: int, run_date: date, read: _ReadReply) -> None:
    """Append a reply to its Thread and make what it decided so: a Suppression for a Stop, a
    Hand-off for a reply that goes to a person. A deferred reply changes nothing, so the
    next run of its date reads it afresh. The run's last step withdraws any Draft waiting
    for a Business a Stop Suppressed."""
    if read.deferred:
        return
    if read.business is not None:
        memory.add_reply(read.business.domain, read.reply)
    if read.suppresses is not None:
        memory.suppress(read.suppresses.domain, run_date, read.reply.id, read.decision.rule)
    if read.handoff is not None:
        cause, summary = read.handoff
        memory.add_handoff(
            run_id,
            ItemKind.REPLY,
            read.reply.id,
            thread=read.reply.thread,
            business=read.decision.subject,
            cause=cause,
            summary=summary,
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


def _deferred(kind: ItemKind, item_id: str, subject: str, error: ModelError) -> Decision:
    """An item a model gave no usable answer about: nothing done, and the error as the reason."""
    return Decision(
        item_kind=kind,
        item_id=item_id,
        subject=subject,
        outcome=Outcome.DEFERRED,
        rule=SystemRule.MODEL_ERROR,
        reason=" ".join(str(error).split()),
    )


@dataclass(frozen=True)
class _Waiting:
    """A Draft queued before this run, written from the Facts in force then."""

    draft: Draft
    business: Business
    #: The changes this run applies to Facts it used. It is redrafted when there are any.
    changes_used: list[FactChange]
    #: The Prospect its first email was written to, to redraft it for, when it must be.
    prospect: Prospect | None


@dataclass(frozen=True)
class _Withdrawal:
    """A queued Draft that no longer holds, why, and the Draft written in its place, if any:
    queued when it passed its checks, failed (and handed to a person) when it did not."""

    draft: Draft
    business: Business
    reason: str
    #: The changes this run applies to Facts it used.
    changes_used: Sequence[FactChange] = ()
    redraft: _FirstEmail | None = None


def _waiting(
    memory: Memory, changed: Mapping[str, FactChange], businesses: Mapping[str, Business]
) -> list[_Waiting]:
    """Every queued Draft, oldest first, with the changes this run applies to Facts it used."""
    by_thread = {business.thread: business for business in businesses.values()}
    waiting = []
    for draft in memory.queue():
        business = by_thread[draft.thread]
        used = [changed[name] for name in draft.facts_used if name in changed]
        prospect = None
        if used:
            thread = memory.thread(business.thread)
            if thread is not None and any(
                message.kind is MessageKind.EMAIL for message in thread.messages
            ):
                # Only first emails are drafted so far: a Draft in a Thread that has an
                # approved email is a reply, which the reply Writer must redraft.
                raise NotImplementedError(f"redrafting the reply waiting in Thread {draft.thread}")
            prospect = memory.first_prospect(business)
        waiting.append(_Waiting(draft, business, used, prospect))
    return waiting


def _withdrawals(
    model: Model,
    client: Client,
    first_email_facts: Mapping[str, str],
    waiting: Sequence[_Waiting],
    prospects: Sequence[Prospect],
    run_date: date,
) -> tuple[list[_Withdrawal], dict[int, ModelError]]:
    """Every waiting Draft that no longer holds, in queue order, and the model error for each
    that used a changed Fact but could not be redrafted.

    One whose Business is on the do-not-contact list, or that a row of this run's list says
    no longer holds, is withdrawn. One that used a changed Fact is withdrawn and redrafted
    from the current Facts, through the same checks as any first email. When the model gives
    no usable answer for its redraft it is left queued for a later run of the date to
    redraft; approval refuses it meanwhile, since a Fact it used has changed.
    """
    withdrawals = []
    not_redrafted = {}
    for item in waiting:
        reason = contact_refusal(item.business, client.do_not_contact) or closure(
            item.business, prospects, client.rules.field_rules, run_date
        )
        if reason is not None:
            withdrawals.append(
                _Withdrawal(item.draft, item.business, reason, changes_used=item.changes_used)
            )
            continue
        if not item.changes_used:
            continue
        assert item.prospect is not None
        try:
            redraft = _first_email(model, client, first_email_facts, item.prospect)
        except ModelError as error:
            not_redrafted[item.draft.id] = error
            continue
        used = "; ".join(
            f"Used {change.fact}, which changed on {change.dated.isoformat()}"
            for change in item.changes_used
        )
        outcome = (
            f"the redraft failed its checks and went to a person: {_failed_draft(redraft).summary}"
            if redraft.failed
            else "redrafted from the current Facts"
        )
        withdrawals.append(
            _Withdrawal(
                item.draft,
                item.business,
                _replacement_reason(item.draft, f"{used}; {outcome}"),
                changes_used=item.changes_used,
                redraft=redraft,
            )
        )
    return withdrawals, not_redrafted


def _replacement_reason(draft: Draft, reason: str) -> str:
    """The reason a waiting Draft is withdrawn with when a new Draft replaces it.

    The new Draft is the Writer's own: a person's edits are never carried over to it, so the
    reason for a Draft a person edited says so. Every path that replaces a waiting Draft (a
    changed Fact, a new reply on its Thread, Guidance on its Thread's Hand-off) withdraws it
    with this reason."""
    if draft.edited_at is None:
        return reason
    return f"{reason}; the edits a person made to it were not carried over"


def _add_withdrawal(memory: Memory, run_id: int, withdrawal: _Withdrawal) -> None:
    """Withdraw the Draft, and add any redraft to its Thread: queued when it passed its checks,
    and otherwise failed, with a Hand-off carrying it."""
    memory.withdraw_draft(withdrawal.draft.id, withdrawal.reason)
    redraft = withdrawal.redraft
    if redraft is None:
        return
    draft_id = memory.add_draft(
        run_id,
        withdrawal.business.domain,
        withdrawal.draft.recipient,
        redraft.subject,
        redraft.text,
        redraft.facts_used,
        redraft.checks,
        DraftStatus.FAILED if redraft.failed else DraftStatus.QUEUED,
    )
    if redraft.failed:
        handoff = _failed_draft(redraft)
        memory.add_handoff(
            run_id,
            ItemKind.DRAFT,
            str(withdrawal.draft.id),
            thread=withdrawal.business.thread,
            business=withdrawal.business.name,
            cause=handoff.cause,
            summary=handoff.summary,
            draft_id=draft_id,
        )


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
    change: FactChange,
    withdrawn: Sequence[Draft],
    not_redrafted: Sequence[tuple[Draft, ModelError]],
    quoted: Sequence[OutboxEntry],
) -> Decision:
    """A Fact change's decision: its new detail, every queued Draft that used the old one
    (each withdrawn), and every approved email that quoted the old one, or that none did.
    A change to the detail already in force changes nothing, and says so.

    When a queued Draft that used it could not be redrafted, the change is deferred: it is
    not marked processed, so a later run of the date takes it up again."""
    if change.detail == change.was:
        reason = f'Unchanged: "{change.detail}" was already in force'
    else:
        drafts = ", ".join(f"Draft {draft.id} ({draft.thread})" for draft in withdrawn)
        held = ", ".join(
            f"Draft {draft.id} ({draft.thread}): {' '.join(str(error).split())}"
            for draft, error in not_redrafted
        )
        emails = ", ".join(
            f"Draft {entry.draft_id} to {entry.business} ({entry.thread}), approved "
            f"{entry.approved_at.isoformat()}"
            for entry in quoted
        )
        parts = [f'Now "{change.detail}"']
        if drafts or not held:
            parts.append(
                f"queued Drafts that used it, withdrawn: {drafts}"
                if drafts
                else "no queued Draft used it"
            )
        if held:
            parts.append(
                f"queued Drafts that used it, not yet redrafted, so not approvable: {held}"
            )
        parts.append(
            f"approved emails that quoted it: {emails}" if emails else "no approved email quoted it"
        )
        reason = "; ".join(parts)
    return Decision(
        item_kind=ItemKind.FACT_CHANGE,
        item_id=change.id,
        subject=change.fact,
        outcome=Outcome.DEFERRED if not_redrafted else Outcome.FACT_CHANGED,
        rule=SystemRule.MODEL_ERROR if not_redrafted else SystemRule.FACT_CHANGE,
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
    when the Draft is not queued, the Guarantees, checked again now, forbid contacting its
    Business, or a Fact it used has changed since it was written (a run withdraws and
    redrafts such a Draft; one still queued is waiting for its redraft).
    """
    do_not_contact = read_do_not_contact(require_client_folder(client_folder))
    with open_memory(client_folder) as memory, memory.transaction():
        business = _require_queued(memory, draft_id, "approved")
        if (refusal := contact_refusal(business, do_not_contact)) is not None:
            raise RefusedError(refusal)
        if changed := memory.facts_changed_since_written(draft_id):
            raise RefusedError(
                f"Draft {draft_id} used {', '.join(changed)}, which "
                f"{'has' if len(changed) == 1 else 'have'} changed since it was written; "
                "a run of the date of the change redrafts it"
            )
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


def edit_draft(client_folder: Path, draft_id: int, body: str, edited_at: datetime) -> Draft:
    """A person's edit of a queued Draft's body, saved if it passes every code check.

    ``edited_at`` is the real time the person saved it; the caller reads the clock. Code keeps
    the subject and appends the unsubscribe line to ``body``, so neither can be edited away.
    The Reviewer is not asked again: the Draft keeps its verdict on the Writer's text. The
    Writer's text is kept, and so are the Facts it used. Editing again replaces the edit.
    Returns the Draft as edited.

    Raises NotFoundError when there is no such Draft, and RefusedError, changing nothing, when
    the Draft is not queued, the Guarantees, checked again now, forbid contacting its Business,
    or the edit fails a code check (naming each check it failed and why).
    """
    client = load_client(client_folder)
    with open_memory(client_folder) as memory, memory.transaction():
        business = _require_queued(memory, draft_id, "edited")
        if (refusal := contact_refusal(business, client.do_not_contact)) is not None:
            raise RefusedError(refusal)
        unsubscribe_line = client.identity.unsubscribe_line
        # A body pasted whole from the Draft ends with the line code appends: it is kept once.
        body = body.rstrip().removesuffix(unsubscribe_line).rstrip()
        text = f"{body}\n\n{unsubscribe_line}"
        checks = check_draft(
            text,
            client_name=client.identity.name,
            unsubscribe_line=unsubscribe_line,
            promise_wording=client.rules.promise_wording,
        )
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


def list_suppressions(client_folder: Path) -> list[Suppression]:
    """Every Business Suppressed by a Stop, in the order Suppressed, with the reply that asked
    and the run date. The do-not-contact list is read from the Client's folder, not here."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.suppressions()


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first: its status, any alert, the Prospects and replies
    it read, its counts by outcome, and each role's calls, tokens and cost."""
    with open_memory(require_client_folder(client_folder)) as memory:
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
