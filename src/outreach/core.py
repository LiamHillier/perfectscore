"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and the time of
an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

import logging
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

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
    write_refusal_alert,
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
    Guidance,
    HandOff,
    HandOffCause,
    HandOffRequest,
    HandOffStatus,
    ItemKind,
    LoggedContact,
    Message,
    MessageKind,
    NotFoundError,
    OutboxEntry,
    Outcome,
    Prospect,
    Question,
    RefusedError,
    RefusedWithAlertError,
    Reply,
    RoleUsage,
    Run,
    RunDecision,
    RunStatus,
    Suppression,
    Thread,
    ThreadSummary,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest, Role, Usage
from outreach.paths import shown_path
from outreach.roles import (
    GuidanceOn,
    decide_prospect,
    decide_reply,
    review_draft,
    write_first_email,
    write_reply,
)
from outreach.rules import (
    SystemRule,
    check_prospects,
    closure,
    contact_refusal,
    logged_contact_refusal,
    stop_keyword,
)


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
            if error.role is None:
                error.role = request.role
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
    #: Every Guidance it was written from, in order.
    guidance: tuple[Guidance, ...] = ()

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


_log = logging.getLogger(__name__)


class HandOffOpener(Protocol):
    """Opens the Hand-offs a run asks for, in order, once the run's other changes are saved, such
    as through the MCP server. Each it opens is as the core's ``open_handoff`` opens it.

    One that cannot open them all raises HandOffsNotOpenedError saying how many it did open; the
    run then opens the rest directly and logs a warning saying why, so none is lost."""

    def open(self, client_folder: Path, requests: Sequence[HandOffRequest]) -> None: ...


class HandOffsNotOpenedError(Exception):
    """A Hand-off opener opened only the first ``opened`` of the Hand-offs it was given, through
    ``through`` (such as "the MCP server"); ``cause`` says why, in one line."""

    def __init__(self, opened: int, through: str, cause: str) -> None:
        super().__init__(f"opened {opened} through {through}: {cause}")
        self.opened = opened
        self.through = through
        self.cause = cause


def run_day(
    client_folder: Path,
    run_date: date,
    model: Model,
    handoff_opener: HandOffOpener | None = None,
) -> RunResult:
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
    Business for good; nothing is drafted in answer. A reply naming no Thread, from a
    Suppressed Business, that the Decider is unsure about, or that asks nothing, is passed to a
    person.
    Otherwise the Decider reads it against its Thread: each question the Fact sheet covers is
    answered in a reply Draft, written with the whole Thread as context and put through the
    same checks as any Draft; each it does not, and each on a Hand-off topic, goes to a person
    as a Hand-off of its own. A Thread never has two Drafts waiting: a reply on a Thread with a
    Draft waiting gets one new Draft answering both, which replaces the waiting one.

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
    as any Draft: a first email to the same Prospect, a reply answering the same questions.
    When the model gives no usable answer for a redraft, the Fact change is deferred and its
    Draft stays queued, unapprovable, for a later run of the date.

    Without ``handoff_opener``, the run opens its Hand-offs itself, in the same transaction as
    everything else it saves. With one, such as the MCP server's, it hands them to it once the
    rest is saved, and the opener opens them; any it cannot open, the run opens directly.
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
        # What the run plans against: the Draft waiting on each Thread as it read it.
        planned = {item.business.thread: item.draft for item in waiting}
        replies = [reply for reply in inbox.replies if reply.id not in processed_replies]
        threads = _threads(memory, businesses, {reply.thread for reply in replies})
        open_questions = tuple(
            handoff for handoff in memory.handoffs(HandOffStatus.OPEN) if handoff.question
        )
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
    facts = fact_sheet.details()
    # Replies come first, so that a Stop received overnight is in force before anything
    # is drafted.
    read_replies: list[_ReadReply] = []
    for reply in replies:
        so_far = _so_far(threads, read_replies, reply.thread)
        read = _read_reply(meter, client, facts, reply, businesses, so_far)
        read_replies.append(read)
        if read.suppresses is not None:
            businesses[read.suppresses.domain] = replace(
                read.suppresses, state=BusinessState.SUPPRESSED
            )
    # As the Businesses stand now, so that the last step withdraws every Draft waiting for a
    # Business a Stop above Suppressed.
    waiting = [replace(item, business=businesses[item.business.domain]) for item in waiting]
    answered = _answer_replies(
        meter, client, facts, read_replies, businesses, threads, waiting, open_questions
    )
    read_replies = answered.reads
    replaced = {withdrawal.draft.id for withdrawal in answered.withdrawals}
    waiting = [item for item in waiting if item.draft.id not in replaced]
    first_email_facts = {
        name: detail
        for name, detail in facts.items()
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
        meter, client, facts, first_email_facts, waiting, prospects, run_date
    )
    withdrawals = [*answered.withdrawals, *withdrawals]
    reply_drafts = answered.drafts
    usage = meter.usage()
    # Every Hand-off the run opens, in the order it opens them.
    requests: list[HandOffRequest] = []
    with open_memory(client_folder) as memory, memory.transaction():
        # A person may have approved, edited or rejected a Draft, or drafted from Guidance, while
        # the models were asked. What the run planned against a Thread that changed meanwhile is
        # deferred, so the next run of the date takes it up afresh; nothing they did is undone.
        moved = _changed_threads(memory, planned)
        held = _Held.of(moved, run_date, read_replies, reply_drafts, withdrawals, memory)
        read_replies, reply_drafts, withdrawals = held.reads, held.drafts, held.withdrawals
        claimed = memory.businesses()
        for index, prospect in enumerate(prospects):
            domain = prospect.domain
            if domain is None or domain in businesses or domain not in claimed:
                continue
            if any(email.prospect is prospect for email in queued) or any(
                handoff.prospect is prospect and handoff.email is not None for handoff in handoffs
            ):
                decisions[index] = _drafted_for_meanwhile(prospect, claimed[domain], run_date)
        kept = {d.item_id for d in decisions if d.outcome is not Outcome.DEFERRED}
        queued = [email for email in queued if email.prospect.id in kept]
        handoffs = [handoff for handoff in handoffs if handoff.prospect.id in kept]
        change_decisions = [
            _fact_change_decision(
                change,
                [w.draft for w in withdrawals if change in w.changes_used],
                [
                    (item.draft, not_redrafted[item.draft.id])
                    for item in waiting
                    if item.draft.id in not_redrafted and change in item.changes_used
                ],
                [
                    (w.draft, held.changed[w.draft.id])
                    for w in held.dropped
                    if change in w.changes_used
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
        run_id = memory.add_run(run_date, status)
        memory.add_usage(run_id, usage)
        memory.add_facts_in_force(run_id, fact_sheet.facts)
        for read in read_replies:
            requests += _remember_reply(memory, run_id, run_date, read)
        memory.mark_processed(
            run_date, ItemKind.REPLY, [read.reply.id for read in read_replies if not read.deferred]
        )
        for written in reply_drafts:
            requests += _add_reply_email(memory, run_id, written)
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        for email in queued:
            _add_first_email(memory, run_id, email, DraftStatus.QUEUED)
        for handoff in handoffs:
            draft_id = None
            if handoff.email is not None:
                draft_id = _add_first_email(memory, run_id, handoff.email, DraftStatus.FAILED)
            requests.append(
                HandOffRequest(
                    thread=handoff.prospect.id,
                    business=handoff.prospect.business_name,
                    cause=handoff.cause,
                    summary=handoff.summary,
                    run_id=run_id,
                    item_kind=ItemKind.PROSPECT,
                    item_id=handoff.prospect.id,
                    draft_id=draft_id,
                )
            )
        for withdrawal in withdrawals:
            requests += _add_withdrawal(memory, run_id, withdrawal)
        memory.mark_processed(
            run_date, ItemKind.PROSPECT, [p.id for p in prospects if p.id not in deferred]
        )
        for change in fact_changes:
            if change.id not in deferred:
                memory.mark_processed(change.dated, ItemKind.FACT_CHANGE, [change.id])
        requests = [_complete(request) for request in requests]
        if handoff_opener is None:
            for request in requests:
                _open(memory, request)
    if handoff_opener is not None and requests:
        _open_through(handoff_opener, client_folder, requests)
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
        usage=usage,
    )


def _changed_threads(memory: Memory, planned: Mapping[str, Draft]) -> dict[str, str]:
    """Each Thread whose waiting Draft changed since the run read it, with what changed: the Draft
    the run planned against was approved, rejected, withdrawn or edited, or a Draft was queued on
    a Thread that had none."""
    now = {draft.thread: draft for draft in memory.queue()}
    moved = {}
    for thread in planned.keys() | now.keys():
        before, after = planned.get(thread), now.get(thread)
        if before is None:
            assert after is not None
            moved[thread] = f"Draft {after.id} was queued"
        elif after is None or after.id != before.id:
            found = memory.draft(before.id)
            moved[thread] = f"Draft {before.id} was {found.status if found else 'removed'}"
        elif after.edited_at != before.edited_at:
            moved[thread] = f"Draft {before.id} was edited"
    return moved


def _thread_changed(thread: str, what: str, run_date: date) -> str:
    """Why an item is deferred when its Thread changed while the models were asked."""
    return (
        f"Thread {thread} changed during the run ({what}), so nothing was saved for it; the next "
        f"run of {run_date.isoformat()} takes it up"
    )


def _drafted_for_meanwhile(prospect: Prospect, business: Business, run_date: date) -> Decision:
    """A Prospect whose Business was drafted for or contacted while the run drafted for it."""
    return Decision(
        item_kind=ItemKind.PROSPECT,
        item_id=prospect.id,
        subject=prospect.business_name,
        outcome=Outcome.DEFERRED,
        rule=SystemRule.THREAD_CHANGED,
        reason=f"{business.name} was drafted for or contacted during the run (Thread "
        f"{business.thread}), so nothing was saved for it; the next run of "
        f"{run_date.isoformat()} takes it up",
    )


@dataclass(frozen=True)
class _Held:
    """What a run keeps of its plan once it sets aside what it planned against a Thread that
    changed while the models were asked."""

    reads: list[_ReadReply]
    drafts: list[_ReplyEmail]
    withdrawals: list[_Withdrawal]
    #: Withdrawals left out, each of which would have put a new Draft in its Draft's place: the
    #: Fact changes they used are deferred with them.
    dropped: list[_Withdrawal]
    #: Draft id -> what changed on its Thread, for each dropped withdrawal.
    changed: dict[int, str]

    @classmethod
    def of(
        cls,
        moved: Mapping[str, str],
        run_date: date,
        reads: Sequence[_ReadReply],
        drafts: Sequence[_ReplyEmail],
        withdrawals: Sequence[_Withdrawal],
        memory: Memory,
    ) -> _Held:
        """Set aside each reply Draft and each replacement on a Thread in ``moved``, deferring
        the replies it answers. A withdrawal that replaces nothing (its Business is Suppressed,
        say) still withdraws its Draft if that is still queued."""
        reads = list(reads)

        def defer(email: _ReplyEmail, thread: str) -> None:
            reason = _thread_changed(thread, moved[thread], run_date)
            answered = {question.reply for question in email.answers}
            for index, read in enumerate(reads):
                if read.reply.id in answered and not read.deferred:
                    decision = replace(
                        read.decision,
                        outcome=Outcome.DEFERRED,
                        rule=SystemRule.THREAD_CHANGED,
                        reason=reason,
                        role=None,
                    )
                    reads[index] = replace(read, decision=decision, handoffs=(), questions=())

        kept_drafts = []
        for email in drafts:
            if email.business.thread in moved:
                defer(email, email.business.thread)
            else:
                kept_drafts.append(email)
        still_queued = {draft.id for draft in memory.queue()}
        kept: list[_Withdrawal] = []
        dropped: list[_Withdrawal] = []
        for withdrawal in withdrawals:
            thread = withdrawal.draft.thread
            if thread not in moved:
                kept.append(withdrawal)
            elif withdrawal.redraft is None:
                if withdrawal.draft.id in still_queued:
                    kept.append(withdrawal)
            else:
                if isinstance(withdrawal.redraft, _ReplyEmail):
                    defer(withdrawal.redraft, thread)
                dropped.append(withdrawal)
        changed = {w.draft.id: moved[w.draft.thread] for w in dropped}
        return cls(reads, kept_drafts, kept, dropped, changed)


@dataclass(frozen=True)
class _ReplyHandOff:
    """A Hand-off a reply opens: what caused it, its one-line summary, and the question it
    carries, for a question the Fact sheet does not cover."""

    cause: HandOffCause
    summary: str
    question: Question | None = None


@dataclass(frozen=True)
class _ReadReply:
    """What a run decided about one reply, and what it changes."""

    reply: Reply
    #: The Business whose Thread the reply is on, as it stood before the reply. None when
    #: the reply names a Thread that does not exist.
    business: Business | None
    decision: Decision
    #: The Hand-offs it opens, in order: one for each question the Fact sheet does not cover,
    #: or one for the whole reply when a person must read it.
    handoffs: tuple[_ReplyHandOff, ...] = ()
    #: Every question it asks, in order, when it is answered from its Thread: those the Fact
    #: sheet covers are answered in a Draft, the others are its Hand-offs.
    questions: tuple[Question, ...] = ()

    @property
    def covered(self) -> tuple[Question, ...]:
        """The questions a Draft answers from the Fact sheet."""
        return tuple(question for question in self.questions if question.covered)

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
    facts: Mapping[str, str],
    reply: Reply,
    businesses: Mapping[str, Business],
    so_far: Sequence[Message],
) -> _ReadReply:
    """Match a reply to its Thread and read it: the Stop keyword check in code first, then the
    Decider, against ``so_far`` (the Thread's messages before it) and the Fact sheet in force.

    A reply naming no Thread, from a Suppressed Business, that the Decider is unsure about, or
    that asks nothing, goes to a person. Otherwise each question it asks is answered from the Fact
    sheet, when the Fact sheet covers it, or goes to a person as a Hand-off of its own. A reply
    the Decider gives no usable answer about is deferred.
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
            handoffs=(
                _ReplyHandOff(
                    HandOffCause.UNKNOWN_THREAD,
                    f"Reply on Thread {reply.thread}, which does not exist: "
                    f'"{" ".join(reply.message.split())}"',
                ),
            ),
        )

    def decided(outcome: Outcome, rule: str, reason: str) -> Decision:
        return Decision(ItemKind.REPLY, reply.id, business.name, outcome, rule, reason)

    if business.state is BusinessState.SUPPRESSED:
        # A Stop is never lifted, whatever a later reply says: a person reads it.
        return _ReadReply(
            reply=reply,
            business=business,
            decision=decided(
                outcome=Outcome.HAND_OFF,
                rule=SystemRule.SUPPRESSED,
                reason="From a Suppressed Business, so passed to a person; it stays Suppressed",
            ),
            handoffs=(
                _ReplyHandOff(
                    HandOffCause.SUPPRESSED_SENDER,
                    "Reply from a Suppressed Business: it stays Suppressed and is never answered",
                ),
            ),
        )
    keyword = stop_keyword(reply.message, client.rules.stop_keywords)
    if keyword is not None:
        return _stopped(
            reply,
            business,
            decided(Outcome.STOP, SystemRule.STOP_KEYWORD, f'Matched the Stop keyword "{keyword}"'),
        )
    try:
        reading = decide_reply(
            model, client.identity, reply, so_far, facts, client.rules.handoff_topics
        )
    except ModelError as error:
        return _ReadReply(
            reply, business, _deferred(ItemKind.REPLY, reply.id, business.name, error)
        )
    if reading.outcome == "stop":
        return _stopped(
            reply,
            business,
            decided(
                Outcome.STOP, SystemRule.STOP_DECIDER, f"Caught by the Decider: {reading.reason}"
            ),
        )
    if (refusal := contact_refusal(business, client.do_not_contact)) is not None:
        return _ReadReply(
            reply=reply,
            business=business,
            decision=decided(
                outcome=Outcome.HAND_OFF,
                rule=SystemRule.SUPPRESSED,
                reason=f"{refusal}, so passed to a person and never answered",
            ),
            handoffs=(
                _ReplyHandOff(
                    HandOffCause.SUPPRESSED_SENDER,
                    f"Reply from a Suppressed Business ({refusal}): it is never answered",
                ),
            ),
        )
    if reading.outcome == "unsure":
        return _ReadReply(
            reply=reply,
            business=business,
            decision=decided(
                outcome=Outcome.HAND_OFF, rule=SystemRule.DECIDER_UNSURE, reason=reading.reason
            ),
            handoffs=(_ReplyHandOff(HandOffCause.DECIDER_UNSURE, reading.reason),),
        )
    if not reading.questions:
        # Every reply that is not a Stop and is not answered reaches a person.
        return _ReadReply(
            reply=reply,
            business=business,
            decision=decided(
                outcome=Outcome.HAND_OFF,
                rule=SystemRule.NOTHING_ASKED,
                reason=f"{reading.reason}, so passed to a person",
            ),
            handoffs=(
                _ReplyHandOff(
                    HandOffCause.NOTHING_ASKED, f"Asks nothing to answer: {reading.reason}"
                ),
            ),
        )
    covered = [question for question in reading.questions if question.covered]
    uncovered = [question for question in reading.questions if not question.covered]
    if not uncovered:
        outcome, rule = Outcome.DRAFT, SystemRule.FACT_SHEET
    else:
        outcome = Outcome.DRAFT_AND_HAND_OFF if covered else Outcome.HAND_OFF
        on_topic = any(question.topic is not None for question in uncovered)
        rule = SystemRule.HANDOFF_TOPIC if on_topic else SystemRule.NOT_ON_FACT_SHEET
    return _ReadReply(
        reply=reply,
        business=business,
        decision=decided(outcome=outcome, rule=rule, reason=_reply_reason(covered, uncovered)),
        handoffs=tuple(
            _ReplyHandOff(
                HandOffCause.HANDOFF_TOPIC
                if question.topic is not None
                else HandOffCause.UNCOVERED_QUESTION,
                question.summary,
                question,
            )
            for question in uncovered
        ),
        questions=reading.questions,
    )


def _stopped(reply: Reply, business: Business, stop: Decision) -> _ReadReply:
    """A reply that is a Stop: its Business is Suppressed for good, and nothing answers it."""
    return _ReadReply(
        reply=reply,
        business=business,
        decision=replace(stop, reason=f"{stop.reason}; Business Suppressed for good, no Draft"),
    )


def _reply_reason(covered: Sequence[Question], uncovered: Sequence[Question]) -> str:
    """One line: what a Draft answers from the Fact sheet, and what goes to a person."""
    parts = []
    if covered:
        parts.append(f"Draft answers: {' | '.join(question.summary for question in covered)}")
    parts += [
        f"Hand-off ({question.topic or 'not on the Fact sheet'}): {question.summary}"
        for question in uncovered
    ]
    return "; ".join(parts)


def _threads(
    memory: Memory, businesses: Mapping[str, Business], names: Set[str]
) -> dict[str, Thread]:
    """The Threads of these names that exist, by name."""
    found = {}
    for business in businesses.values():
        if business.thread in names and (thread := memory.thread(business.thread)) is not None:
            found[business.thread] = thread
    return found


def _so_far(
    threads: Mapping[str, Thread], reads: Sequence[_ReadReply], name: str
) -> tuple[Message, ...]:
    """A Thread's messages so far: those in memory, then the replies this run has read on it."""
    if name not in threads:
        return ()
    return (
        *threads[name].messages,
        *(
            _as_message(read.reply)
            for read in reads
            if read.business is not None and read.business.thread == name and not read.deferred
        ),
    )


def _as_message(reply: Reply) -> Message:
    return Message(kind=MessageKind.REPLY, at=reply.received_at, subject=None, text=reply.message)


@dataclass(frozen=True)
class _ReplyEmail:
    """A reply Draft a run wrote, with every check's result."""

    business: Business
    recipient: str
    subject: str
    text: str
    facts_used: tuple[str, ...]
    checks: tuple[CheckResult, ...]
    #: Every question it answers from the Fact sheet, in the order asked.
    answers: tuple[Question, ...]
    #: The identifier of the latest reply it answers: the item a Hand-off for it names.
    reply: str
    #: Every Guidance it was written from, in order.
    guidance: tuple[Guidance, ...] = ()

    @property
    def failed(self) -> tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if not check.passed)


@dataclass(frozen=True)
class _Answers:
    """What answering a run's replies did."""

    #: Every reply read, in order, each decision as it stands after its Draft was written.
    reads: list[_ReadReply]
    #: Reply Drafts written where no Draft was waiting, queued, or failed and with a person.
    drafts: list[_ReplyEmail]
    #: Drafts waiting before the run, each replaced by a reply Draft that answers it as well.
    withdrawals: list[_Withdrawal]


def _answer_replies(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    reads: Sequence[_ReadReply],
    businesses: Mapping[str, Business],
    threads: Mapping[str, Thread],
    waiting: Sequence[_Waiting],
    open_questions: Sequence[HandOff],
) -> _Answers:
    """Answer, in one Draft for each Thread, every question the run's replies asked that the
    Fact sheet covers.

    A Thread never has two Drafts waiting. When one is waiting already, the new Draft answers
    everything it answered as well, keeps any Guidance it was written from, and replaces it once
    it has passed its checks. The Draft says a member of the team will follow up on what went to
    a person from the replies it answers, but for what that Guidance answers. A reply on a Thread
    whose Business a later reply in the run Suppressed is not answered at all. When a model gives
    no usable answer, the replies the Draft was to answer are deferred. ``open_questions`` holds
    the open Hand-offs that carry a question.
    """
    reads = list(reads)
    drafts: list[_ReplyEmail] = []
    withdrawals: list[_Withdrawal] = []
    waiting_on = {item.business.thread: item for item in waiting}
    for business in businesses.values():
        on_thread = [
            index
            for index, read in enumerate(reads)
            if read.business is not None
            and read.business.thread == business.thread
            and read.questions
        ]
        if business.state is BusinessState.SUPPRESSED:
            for index in on_thread:
                reads[index] = _unanswered(reads[index], business)
            continue
        if on_thread and not threads[business.thread].drafts:
            for index in on_thread:
                reads[index] = _not_emailed(reads[index])
            continue
        answering = [index for index in on_thread if reads[index].covered]
        if not answering:
            continue
        item = waiting_on.get(business.thread)
        kept = item.guidance if item is not None else ()
        answer = (
            *(item.draft.answers if item is not None else ()),
            *(question for index in answering for question in reads[index].covered),
        )
        responded = (
            {question.reply for question in answer}
            | {reads[index].reply.id for index in on_thread}
            | {on.handoff.question.reply for on in kept if on.handoff.question is not None}
        )
        answered = {on.handoff.id for on in kept}
        follow_up = (
            *(
                handoff.question
                for handoff in open_questions
                if handoff.question is not None
                and handoff.id not in answered
                and handoff.question.reply in responded
            ),
            *(
                handoff.question
                for index in on_thread
                for handoff in reads[index].handoffs
                if handoff.question is not None
            ),
        )
        try:
            email = _reply_email(
                model,
                client,
                facts,
                threads[business.thread],
                _so_far(threads, reads, business.thread),
                answer,
                follow_up,
                reads[answering[-1]].reply.id,
                kept,
            )
        except ModelError as error:
            for index in answering:
                reads[index] = _deferred_read(reads[index], error)
            continue
        if email.failed:
            for index in answering:
                reads[index] = _failed_reply(reads[index], email)
            drafts.append(email)
        elif item is not None:
            later = ", ".join(reads[index].reply.id for index in answering)
            reason = (
                f"A later reply on its Thread ({later}) is answered in one new Draft, which "
                "answers everything this one did as well"
            )
            withdrawals.append(
                _Withdrawal(
                    item.draft,
                    item.business,
                    _replacement_reason(item.draft, reason),
                    changes_used=item.changes_used,
                    redraft=email,
                )
            )
        else:
            drafts.append(email)
    return _Answers(reads=reads, drafts=drafts, withdrawals=withdrawals)


def _unanswered(read: _ReadReply, business: Business) -> _ReadReply:
    """A reply on a Thread whose Business a later reply in the same run Suppressed: a Stop is
    never answered, so neither is it, and nothing goes to a person."""
    return replace(
        read,
        decision=replace(
            read.decision,
            outcome=Outcome.SKIP,
            rule=SystemRule.SUPPRESSED,
            reason=f"Not answered: {business.name} asked to stop in a later reply",
        ),
        handoffs=(),
        questions=(),
    )


def _not_emailed(read: _ReadReply) -> _ReadReply:
    """A reply on the Thread of a Business whose contact was logged from outside the pipeline:
    the pipeline never emailed it, so there is no email to answer in, and a person reads the
    reply whole."""
    thread, message = read.reply.thread, " ".join(read.reply.message.split())
    return replace(
        read,
        decision=replace(
            read.decision,
            outcome=Outcome.HAND_OFF,
            rule=SystemRule.UNKNOWN_THREAD,
            reason=f"No email from the pipeline in Thread {thread} to answer in, so passed to a "
            "person",
        ),
        handoffs=(
            _ReplyHandOff(
                HandOffCause.UNKNOWN_THREAD,
                f"Reply on Thread {thread}, a contact logged from outside the pipeline with no "
                f'email to answer in: "{message}"',
            ),
        ),
        questions=(),
    )


def _deferred_read(read: _ReadReply, error: ModelError) -> _ReadReply:
    """A reply whose Draft a model gave no usable answer for: it changes nothing."""
    decision = _deferred(ItemKind.REPLY, read.reply.id, read.decision.subject, error)
    return replace(read, decision=decision, handoffs=(), questions=())


def _failed_reply(read: _ReadReply, email: _ReplyEmail) -> _ReadReply:
    """A reply whose Draft failed its checks, so went to a person instead of the queue."""
    cause, summary = _failure(email.checks)
    uncovered = [question for question in read.questions if not question.covered]
    reason = "; ".join(filter(None, [summary, _reply_reason((), uncovered)]))
    decision = replace(
        read.decision,
        outcome=Outcome.HAND_OFF,
        rule=str(_FAILED_DRAFT_RULE[cause]),
        reason=reason,
    )
    return replace(read, decision=decision)


def _reply_email(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    thread: Thread,
    so_far: Sequence[Message],
    answer: Sequence[Question],
    follow_up: Sequence[Question],
    reply: str,
    guidance: Sequence[GuidanceOn] = (),
) -> _ReplyEmail:
    """The Writer writes the reply with the whole Thread so far as context, and any Guidance in
    a block of its own; code sets the subject ("Re: " and the Thread's subject), appends the
    unsubscribe line and runs the code checks; the Reviewer then checks it against the Facts
    and the Guidance. It goes to whoever the Thread's first email went to."""
    first = thread.drafts[0].draft
    written = write_reply(
        model, client.skill.body, client.identity, facts, so_far, answer, follow_up, guidance
    )
    text, checks = _checked(model, client, facts, written.body, guidance)
    return _ReplyEmail(
        business=thread.business,
        recipient=first.recipient,
        subject=f"{_REPLY_SUBJECT}{first.subject}",
        text=text,
        facts_used=tuple(written.facts_used),
        checks=checks,
        answers=tuple(answer),
        reply=reply,
        guidance=_given(guidance),
    )


def _add_reply_email(memory: Memory, run_id: int, email: _ReplyEmail) -> list[HandOffRequest]:
    """Add a reply Draft to its Thread: queued when it passed its checks, and otherwise failed.
    Returns the Hand-off to open for a failed one, carrying it, for the reply it answers."""
    draft_id = memory.add_draft(
        run_id,
        email.business.domain,
        email.recipient,
        email.subject,
        email.text,
        email.facts_used,
        email.checks,
        DraftStatus.FAILED if email.failed else DraftStatus.QUEUED,
        email.answers,
        # A failed one replaces nothing: the Draft waiting keeps the Guidance it was written from.
        () if email.failed else email.guidance,
    )
    if not email.failed:
        return []
    cause, summary = _failure(email.checks)
    return [
        HandOffRequest(
            thread=email.business.thread,
            business=email.business.name,
            cause=cause,
            summary=summary,
            run_id=run_id,
            item_kind=ItemKind.REPLY,
            item_id=email.reply,
            draft_id=draft_id,
        )
    ]


def _remember_reply(
    memory: Memory, run_id: int, run_date: date, read: _ReadReply
) -> list[HandOffRequest]:
    """Append a reply to its Thread and make what it decided so: a Suppression for a Stop.
    Returns each Hand-off it opens. A deferred reply changes nothing, so the next run of its
    date reads it afresh. The run's last step withdraws any Draft waiting for a Business a Stop
    Suppressed."""
    if read.deferred:
        return []
    if read.business is not None:
        memory.add_reply(read.business.domain, read.reply)
    if read.suppresses is not None:
        memory.suppress(read.suppresses.domain, run_date, read.reply.id, read.decision.rule)
    return [
        HandOffRequest(
            thread=read.reply.thread,
            business=read.decision.subject,
            cause=handoff.cause,
            summary=handoff.summary,
            run_id=run_id,
            item_kind=ItemKind.REPLY,
            item_id=read.reply.id,
            question=handoff.question,
        )
        for handoff in read.handoffs
    ]


def _first_email(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    prospect: Prospect,
    guidance: Sequence[GuidanceOn] = (),
) -> _FirstEmail:
    """The Writer writes the email, from any Guidance as well; code sets the subject, appends
    the unsubscribe line and runs the code checks; the Reviewer then checks it against the Facts
    and the Guidance it was written from. The Reviewer is not asked about an email a code check
    failed."""
    written = write_first_email(
        model, client.skill.body, client.identity, facts, prospect, guidance
    )
    text, checks = _checked(model, client, facts, written.body, guidance)
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=text,
        facts_used=tuple(written.facts_used),
        checks=checks,
        guidance=_given(guidance),
    )


def _given(guidance: Sequence[GuidanceOn]) -> tuple[Guidance, ...]:
    """The Guidance a Draft is written from, as it records it: each by its Hand-off."""
    return tuple(Guidance(handoff_id=on.handoff.id, text=on.guidance) for on in guidance)


def _checked(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    body: str,
    guidance: Sequence[GuidanceOn] = (),
) -> tuple[str, tuple[CheckResult, ...]]:
    """A Draft's full text, the Writer's body with the unsubscribe line appended by code, and
    every check's result: the code checks, which Guidance cannot switch off, then the
    Reviewer's verdict against the Facts and any Guidance it was written from. The Reviewer is
    not asked about a Draft a code check failed."""
    text = f"{body.rstrip()}\n\n{client.identity.unsubscribe_line}"
    checks = check_draft(
        text,
        client_name=client.identity.name,
        unsubscribe_line=client.identity.unsubscribe_line,
        promise_wording=client.rules.promise_wording,
    )
    if all(check.passed for check in checks):
        checks = (*checks, review_draft(model, client.identity, facts, text, guidance))
    return text, checks


def _failure(checks: Sequence[CheckResult]) -> tuple[HandOffCause, str]:
    """What sends a Draft that failed its checks to a person, and the one-line reason.

    The Reviewer is asked only once every code check has passed, so a failed Reviewer is the
    one failure there is."""
    failed = [check for check in checks if not check.passed]
    reviewer_failed = failed[0].name == SystemRule.REVIEWER
    return (
        HandOffCause.REVIEWER if reviewer_failed else HandOffCause.DRAFT_CHECK,
        "; ".join(check.reason for check in failed),
    )


def _failed_draft(email: _FirstEmail) -> _NewHandOff:
    """The Hand-off for a first email that failed its checks, with the one-line reason."""
    cause, summary = _failure(email.checks)
    return _NewHandOff(prospect=email.prospect, cause=cause, summary=summary, email=email)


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


def _add_first_email(
    memory: Memory, run_id: int | None, email: _FirstEmail, status: DraftStatus
) -> int:
    return memory.add_first_email(
        run_id,
        email.prospect,
        email.subject,
        email.text,
        email.facts_used,
        email.checks,
        status,
        email.guidance,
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
        role=error.role,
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
    #: For a reply, its Thread, to redraft it in, when it must be.
    thread: Thread | None = None
    #: For a reply, the questions from the replies it answers that are still with a person.
    follow_up: tuple[Question, ...] = ()
    #: Every Guidance it was written from, with its Hand-off: a Draft that replaces it keeps it.
    guidance: tuple[GuidanceOn, ...] = ()


@dataclass(frozen=True)
class _Withdrawal:
    """A queued Draft that no longer holds, why, and the Draft written in its place, if any:
    queued when it passed its checks, failed (and handed to a person) when it did not."""

    draft: Draft
    business: Business
    reason: str
    #: The changes this run applies to Facts it used.
    changes_used: Sequence[FactChange] = ()
    redraft: _FirstEmail | _ReplyEmail | None = None


def _waiting(
    memory: Memory, changed: Mapping[str, FactChange], businesses: Mapping[str, Business]
) -> list[_Waiting]:
    """Every queued Draft, oldest first, with any Guidance it was written from, the changes this
    run applies to Facts it used, and what redrafting it takes when there are any: for a first
    email, its Prospect; for a reply, its Thread and the questions still with a person from the
    replies it answers."""
    by_thread = {business.thread: business for business in businesses.values()}
    waiting = []
    for draft in memory.queue():
        business = by_thread[draft.thread]
        used = [changed[name] for name in draft.facts_used if name in changed]
        guidance = _guidance_on(memory, draft.guidance)
        if not used:
            waiting.append(_Waiting(draft, business, used, None, guidance=guidance))
        elif _is_reply(draft):
            thread = memory.thread(business.thread)
            follow_up = _follow_up(memory, draft.answers, guidance)
            waiting.append(_Waiting(draft, business, used, None, thread, follow_up, guidance))
        else:
            prospect = memory.first_prospect(business)
            waiting.append(_Waiting(draft, business, used, prospect, guidance=guidance))
    return waiting


#: What code puts before a Thread's subject for a reply in it.
_REPLY_SUBJECT = "Re: "


def _is_reply(draft: Draft) -> bool:
    """Whether a Draft is a reply in its Thread, not a first email: code sets the subject of
    every reply, and only of a reply, as the first email's after "Re: "."""
    return draft.subject.startswith(_REPLY_SUBJECT)


def _guidance_on(memory: Memory, guidance: Sequence[Guidance]) -> tuple[GuidanceOn, ...]:
    """Each Guidance a Draft was written from, with the Hand-off it was given on."""
    return tuple(
        _on(memory, handoff, given.text)
        for given in guidance
        if (handoff := memory.handoff(given.handoff_id)) is not None
    )


def _on(memory: Memory, handoff: HandOff, guidance: str) -> GuidanceOn:
    """Guidance on a Hand-off as the Writer and the Reviewer are shown it: for a Hand-off on a
    Prospect, with the Prospect it is about."""
    prospect = None
    if handoff.item_kind is ItemKind.PROSPECT:
        prospect = memory.prospect(handoff.item_id, handoff.run_id)
    return GuidanceOn(handoff, guidance, prospect)


def _follow_up(
    memory: Memory, answers: Sequence[Question], guidance: Sequence[GuidanceOn]
) -> tuple[Question, ...]:
    """The questions still with a person from the replies a reply answers: those of the open
    Hand-offs on them, but for those answered by the Guidance it is written from."""
    answered = {on.handoff.id for on in guidance}
    responded = {question.reply for question in answers} | {
        on.handoff.question.reply for on in guidance if on.handoff.question is not None
    }
    return tuple(
        handoff.question
        for handoff in memory.handoffs(HandOffStatus.OPEN)
        if handoff.question is not None
        and handoff.id not in answered
        and handoff.question.reply in responded
    )


def _withdrawals(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    first_email_facts: Mapping[str, str],
    waiting: Sequence[_Waiting],
    prospects: Sequence[Prospect],
    run_date: date,
) -> tuple[list[_Withdrawal], dict[int, ModelError]]:
    """Every waiting Draft that no longer holds, in queue order, and the model error for each
    that used a changed Fact but could not be redrafted.

    One whose Business is on the do-not-contact list, or that a row of this run's list says
    no longer holds, is withdrawn. One that used a changed Fact is withdrawn and redrafted
    from the current Facts (a reply by the reply Writer, answering the same questions), through
    the same checks as any Draft. When the model gives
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
        try:
            redraft = _redraft(model, client, facts, first_email_facts, item)
        except ModelError as error:
            not_redrafted[item.draft.id] = error
            continue
        used = "; ".join(
            f"Used {change.fact}, which changed on {change.dated.isoformat()}"
            for change in item.changes_used
        )
        outcome = (
            f"the redraft failed its checks and went to a person: {_failure(redraft.checks)[1]}"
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


def _redraft(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    first_email_facts: Mapping[str, str],
    item: _Waiting,
) -> _FirstEmail | _ReplyEmail:
    """A waiting Draft written again from the current Facts: a first email to the same
    Prospect, or a reply answering the same questions in the same Thread, from the same
    Guidance, if any."""
    if item.thread is None:
        assert item.prospect is not None
        return _first_email(model, client, first_email_facts, item.prospect, item.guidance)
    answers = item.draft.answers
    return _reply_email(
        model,
        client,
        facts,
        item.thread,
        item.thread.messages,
        answers,
        item.follow_up,
        answers[-1].reply if answers else str(item.draft.id),
        item.guidance,
    )


def _replacement_reason(draft: Draft, reason: str) -> str:
    """The reason a waiting Draft is withdrawn with when a new Draft replaces it.

    The new Draft is the Writer's own: a person's edits are never carried over to it, so the
    reason for a Draft a person edited says so. Every path that replaces a waiting Draft (a
    changed Fact, a new reply on its Thread, Guidance on its Thread's Hand-off) withdraws it
    with this reason."""
    if draft.edited_at is None:
        return reason
    return f"{reason}; the edits a person made to it were not carried over"


def _add_withdrawal(memory: Memory, run_id: int, withdrawal: _Withdrawal) -> list[HandOffRequest]:
    """Withdraw the Draft, and add any redraft to its Thread: queued when it passed its checks,
    and otherwise failed. Returns the Hand-off to open for a failed one, carrying it."""
    memory.withdraw_draft(withdrawal.draft.id, withdrawal.reason)
    redraft = withdrawal.redraft
    if redraft is None:
        return []
    draft_id = memory.add_draft(
        run_id,
        withdrawal.business.domain,
        withdrawal.draft.recipient,
        redraft.subject,
        redraft.text,
        redraft.facts_used,
        redraft.checks,
        DraftStatus.FAILED if redraft.failed else DraftStatus.QUEUED,
        redraft.answers if isinstance(redraft, _ReplyEmail) else (),
        # A failed redraft goes to a person as a Hand-off of its own; the Hand-offs whose
        # Guidance it kept are left to be answered again.
        () if redraft.failed else redraft.guidance,
    )
    if not redraft.failed:
        return []
    cause, summary = _failure(redraft.checks)
    return [
        HandOffRequest(
            thread=withdrawal.business.thread,
            business=withdrawal.business.name,
            cause=cause,
            summary=summary,
            run_id=run_id,
            item_kind=ItemKind.DRAFT,
            item_id=str(withdrawal.draft.id),
            draft_id=draft_id,
        )
    ]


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
    changed_during_run: Sequence[tuple[Draft, str]],
    quoted: Sequence[OutboxEntry],
) -> Decision:
    """A Fact change's decision: its new detail, every queued Draft that used the old one
    (each withdrawn), and every approved email that quoted the old one, or that none did.
    A change to the detail already in force changes nothing, and says so.

    When a queued Draft that used it could not be redrafted, or its Thread changed while the run
    redrafted it, the change is deferred: it is not marked processed, so a later run of the date
    takes it up again."""
    if change.detail == change.was:
        reason = f'Unchanged: "{change.detail}" was already in force'
    else:
        drafts = ", ".join(f"Draft {draft.id} ({draft.thread})" for draft in withdrawn)
        held = ", ".join(
            f"Draft {draft.id} ({draft.thread}): {' '.join(str(error).split())}"
            for draft, error in not_redrafted
        )
        moved = ", ".join(
            f"Draft {draft.id} ({draft.thread}): {what}" for draft, what in changed_during_run
        )
        emails = ", ".join(
            f"Draft {entry.draft_id} to {entry.business} ({entry.thread}), approved "
            f"{entry.approved_at.isoformat()}"
            for entry in quoted
        )
        parts = [f'Now "{change.detail}"']
        if drafts or not (held or moved):
            parts.append(
                f"queued Drafts that used it, withdrawn: {drafts}"
                if drafts
                else "no queued Draft used it"
            )
        if held:
            parts.append(
                f"queued Drafts that used it, not yet redrafted, so not approvable: {held}"
            )
        if moved:
            parts.append(
                "queued Drafts that used it whose Thread changed during the run, left for the "
                f"next run of the date: {moved}"
            )
        parts.append(
            f"approved emails that quoted it: {emails}" if emails else "no approved email quoted it"
        )
        reason = "; ".join(parts)
    if not_redrafted:
        outcome, rule = Outcome.DEFERRED, SystemRule.MODEL_ERROR
    elif changed_during_run:
        outcome, rule = Outcome.DEFERRED, SystemRule.THREAD_CHANGED
    else:
        outcome, rule = Outcome.FACT_CHANGED, SystemRule.FACT_CHANGE
    return Decision(
        item_kind=ItemKind.FACT_CHANGE,
        item_id=change.id,
        subject=change.fact,
        outcome=outcome,
        rule=rule,
        reason=reason,
        role=next((error.role for _, error in not_redrafted), None),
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
    its Business marked Contacted, its Outbox entry recorded, and each open Hand-off whose
    Guidance it was written from resolved, with that Guidance as the note; the entry is then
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


def log_contact(
    client_folder: Path, email: str, business: str, summary: str, contacted_at: datetime
) -> LoggedContact:
    """Record a contact with a Business made outside the pipeline, such as by another agent, so
    that the pipeline never contacts that Business again. Nothing is drafted, approved or
    written to the Outbox.

    ``email`` is the address contacted, or just its domain: the domain, lower-cased, identifies
    the Business. ``business`` is its name and ``summary`` one line saying what the contact was.
    ``contacted_at`` is when it happened; the caller reads the clock. The Business becomes
    Contacted, with its Thread named by its domain.

    Raises RefusedError, changing nothing, when the Guarantees, checked against memory and the
    do-not-contact list read fresh, forbid it: the Business is Suppressed or on the
    do-not-contact list, or already Claimed or Contacted. So does a contact with no domain,
    name or summary.
    """
    domain = email.strip().rpartition("@")[2].strip().lower()
    name, summary = business.strip(), summary.strip()
    if not domain:
        raise RefusedError("A logged contact needs an email address or domain")
    if len(domain.split()) > 1:
        raise RefusedError(f'No email domain in "{email.strip()}"')
    if not name:
        raise RefusedError("A logged contact needs the Business's name")
    if not summary:
        raise RefusedError("A logged contact needs a summary")
    do_not_contact = read_do_not_contact(require_client_folder(client_folder))
    with open_memory(client_folder) as memory, memory.transaction():
        known = memory.businesses().get(domain)
        if (refusal := logged_contact_refusal(name, domain, known, do_not_contact)) is not None:
            raise RefusedError(refusal)
        logged = memory.add_contact(domain, name, summary, contacted_at)
    return LoggedContact(business=logged, summary=summary, contacted_at=contacted_at)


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
    """The open Hand-offs, oldest first, each with any failed Draft it carries, and any Guidance
    given on it with the latest Draft written from it."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.handoffs(HandOffStatus.OPEN)


def read_handoff(client_folder: Path, handoff_id: int) -> HandOff:
    """A Hand-off, open or resolved: a resolved one with its note.

    Raises NotFoundError when there is no such Hand-off.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.handoff(handoff_id)
    if found is None:
        raise NotFoundError(f"there is no Hand-off {handoff_id}")
    return found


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


def open_handoff(client_folder: Path, request: HandOffRequest) -> HandOff:
    """Open a Hand-off: pass something to a person with a one-line summary. It contacts no one
    and changes nothing else: no Business, no Draft, and nothing reaches the Outbox.

    The Hand-off belongs to the Business that has ``request.thread``, and takes its name; on a
    Thread no Business has yet, such as a Prospect's not yet drafted for, it takes
    ``request.business``. Returns the Hand-off as opened.

    Raises RefusedError, opening nothing, for a Hand-off with no summary, or on a Thread no
    Business has with no name for it; NotFoundError for a run or Draft memory does not hold.
    """
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        opened = memory.handoff(_open(memory, request))
    assert opened is not None
    return opened


def _open(memory: Memory, request: HandOffRequest) -> int:
    """Open a Hand-off in memory, as :func:`open_handoff` describes, and return its number. A run
    that opens its own Hand-offs opens them here, so they are opened as the server opens them."""
    if not request.summary.strip():
        raise RefusedError("A Hand-off needs a summary")
    known = next((b for b in memory.businesses().values() if b.thread == request.thread), None)
    name = (request.business or "").strip() if known is None else known.name
    if not name:
        raise RefusedError(
            f"No Business has Thread {request.thread} yet, so a Hand-off on it needs the "
            "Business's name"
        )
    if request.run_id is not None and not memory.has_run(request.run_id):
        raise NotFoundError(f"there is no run {request.run_id}")
    if request.draft_id is not None and memory.draft(request.draft_id) is None:
        raise NotFoundError(f"there is no Draft {request.draft_id}")
    return memory.add_handoff(
        request.run_id,
        request.item_kind,
        request.item_id,
        thread=request.thread,
        business=name,
        cause=request.cause,
        summary=request.summary,
        draft_id=request.draft_id,
        question=request.question,
    )


def _complete(request: HandOffRequest) -> HandOffRequest:
    """A Hand-off a run asks for, with nothing left blank that :func:`open_handoff` needs, so the
    server never refuses one: a blank reason, from a model, and a blank name, from a list or a
    reply naming no Thread, say so."""
    name = (request.business or "").strip() or request.thread.strip() or "Unknown"
    if request.summary.strip():
        return replace(request, business=name)
    return replace(request, business=name, summary=f"No reason given ({request.cause})")


@dataclass(frozen=True)
class GuidanceDraft:
    """What drafting from a Hand-off's Guidance did."""

    #: The Draft the Writer wrote: queued when it passed its checks, failed when it did not.
    draft: Draft
    #: The Draft that was waiting on the Thread, withdrawn now because the new one answers
    #: everything it did as well. None when none was waiting, or the new Draft failed.
    replaced: Draft | None = None


def draft_from_handoff(
    client_folder: Path, handoff_id: int, guidance: str, drafted_at: datetime, model: Model
) -> GuidanceDraft:
    """Answer an open Hand-off with a person's Guidance: the Writer drafts an email from the
    Fact sheet, the Thread and the Guidance, and it goes through the same checks as any Draft.

    ``drafted_at`` is the real time the person asked; the caller reads the clock. Before any
    model call the Guarantees are checked again and the Fact sheet is read fresh, as in force at
    the Client's latest run date. What is drafted depends on what the Hand-off carries: a reply
    for a question the Fact sheet does not cover, or for a reply the Decider was unsure about; a
    new Draft in place of a failed one; a first email for a Prospect the Decider was unsure
    about, which makes its Business Claimed.

    A Thread never has two Drafts waiting. When one is waiting, the new Draft answers everything
    it did as well, keeping any Guidance it was written from, and replaces it once it has passed
    its checks. When the Thread's last Draft was approved, the new one follows it up and does not
    repeat it. The Writer is given the Guidance in a block of its own and never a Prospect's
    notes; the Reviewer passes a claim only if the Fact sheet or the Guidance supports it. The
    Guidance is used for this Draft only: it never becomes a Fact.

    A Draft that passes is queued, linked to every Hand-off whose Guidance it used; they stay
    open until it is approved, which resolves each with its Guidance as the note. A Draft that
    fails is kept as failed: it opens no second Hand-off and replaces nothing, and why it failed
    is recorded on this Hand-off, so the person can try again with different Guidance. The
    calls, tokens and cost are recorded on the Draft.

    Raises RefusedError, changing nothing, for Guidance with nothing in it, a Hand-off that does
    not exist, is not open or already has a Draft from its Guidance waiting, whose Business the
    Guarantees forbid contacting, or whose Business was contacted outside the pipeline (a logged
    contact, with no email to draft in); RefusedWithAlertError, after writing an alert as a run
    would, when the Fact sheet or another Client file is missing or invalid; and ModelError,
    changing nothing, when a model gives no usable answer.
    """
    guidance = guidance.strip()
    if not guidance:
        raise RefusedError(f"Hand-off {handoff_id} needs Guidance to draft from")
    with open_memory(require_client_folder(client_folder)) as memory:
        handoff = _answerable(memory, handoff_id)
        as_at = memory.latest_run_date() or drafted_at.date()
    try:
        fact_sheet = read_fact_sheet_in_force(client_folder, as_at)
        client = load_client(client_folder)
    except ClientFolderError as error:
        alert = write_refusal_alert(client_folder, f"hand-off-{handoff_id}", as_at, error)
        raise RefusedWithAlertError(
            f"Nothing was drafted from Hand-off {handoff_id}: {shown_path(error.path)}: "
            f"{error.cause}; alert written to {shown_path(alert.file)}",
            alert,
        ) from None
    with open_memory(client_folder) as memory:
        plan = _plan(memory, client, handoff, guidance)
    meter = _Meter(model)
    facts = fact_sheet.details()
    email: _FirstEmail | _ReplyEmail
    if plan.prospect is not None:
        first_email_facts = {
            name: detail
            for name, detail in facts.items()
            if name not in client.rules.first_email_leaves_out
        }
        email = _first_email(meter, client, first_email_facts, plan.prospect, plan.guidance)
    else:
        assert plan.thread is not None
        email = _reply_email(
            meter,
            client,
            facts,
            plan.thread,
            plan.thread.messages,
            plan.answers,
            plan.follow_up,
            handoff.item_id,
            plan.guidance,
        )
    with open_memory(client_folder) as memory, memory.transaction():
        _still_planned(memory, client, plan)
        status = DraftStatus.FAILED if email.failed else DraftStatus.QUEUED
        if plan.business is None:
            assert isinstance(email, _FirstEmail)
            draft_id = _add_first_email(memory, None, email, status)
        else:
            draft_id = memory.add_draft(
                None,
                plan.business.domain,
                email.prospect.email if isinstance(email, _FirstEmail) else email.recipient,
                email.subject,
                email.text,
                email.facts_used,
                email.checks,
                status,
                email.answers if isinstance(email, _ReplyEmail) else (),
                email.guidance,
            )
        memory.written_outside_run(draft_id, drafted_at, as_at, meter.usage())
        if email.failed:
            memory.guidance_failed(draft_id, handoff.id, _failure(email.checks)[1])
        elif plan.waiting is not None:
            reason = (
                f"Guidance on Hand-off {handoff.id} is answered in one new Draft, which answers "
                "everything this one did as well"
            )
            memory.withdraw_draft(plan.waiting.id, _replacement_reason(plan.waiting, reason))
        drafted = memory.draft(draft_id)
        replaced = None if email.failed or plan.waiting is None else memory.draft(plan.waiting.id)
    assert drafted is not None
    return GuidanceDraft(draft=drafted, replaced=replaced)


def _answerable(memory: Memory, handoff_id: int) -> HandOff:
    """An open Hand-off with no Draft from its Guidance waiting. Refuses any other."""
    handoff = memory.handoff(handoff_id)
    if handoff is None:
        raise RefusedError(f"There is no Hand-off {handoff_id}")
    if handoff.status is not HandOffStatus.OPEN:
        raise RefusedError(f"Hand-off {handoff_id} is already {handoff.status}")
    waiting = handoff.guidance_draft
    if waiting is not None and waiting.status is DraftStatus.QUEUED:
        raise RefusedError(
            f"Hand-off {handoff_id} is answered already: Draft {waiting.id}, written from its "
            "Guidance, waits in the Approval queue; approve, edit or reject it first"
        )
    return handoff


@dataclass(frozen=True)
class _Plan:
    """What drafting from a Hand-off's Guidance writes, worked out before any model is asked."""

    handoff: HandOff
    #: The Business, when it has been drafted for. None for a Prospect never drafted for, whose
    #: first email makes its Business Claimed.
    business: Business | None
    #: Its Thread, when the Business has one.
    thread: Thread | None
    #: For a first email, the Prospect it is written to; None for a reply.
    prospect: Prospect | None
    #: The Draft waiting on the Thread, which the new one replaces once it passes its checks.
    waiting: Draft | None
    #: For a reply, every question to answer from the Fact sheet: those the waiting Draft
    #: answered, and those a failed Draft the Hand-off carries was to answer.
    answers: tuple[Question, ...]
    #: For a reply, the questions still with a person from the replies it answers.
    follow_up: tuple[Question, ...]
    #: Every Guidance to write from: the waiting Draft's, then the new one.
    guidance: tuple[GuidanceOn, ...]


def _plan(memory: Memory, client: Client, handoff: HandOff, guidance: str) -> _Plan:
    """What to draft for a Hand-off, refusing when the Guarantees forbid contacting its Business
    or there is nothing to draft in.

    Once an email has been approved in the Thread, whatever comes next is a reply. Before, a
    Hand-off carrying a failed Draft gets one of the same kind in its place, one on a reply gets
    a reply, and one on a Prospect (the Decider was unsure about it) gets a first email."""
    businesses = memory.businesses()
    business = next((b for b in businesses.values() if b.thread == handoff.thread), None)
    if business is None:
        return _plan_first_contact(memory, client, handoff, guidance, businesses)
    if (refusal := contact_refusal(business, client.do_not_contact)) is not None:
        raise RefusedError(refusal)
    thread = memory.thread(business.thread)
    assert thread is not None
    if not thread.drafts:
        raise RefusedError(
            f"{business.name} was contacted outside the pipeline, so Thread {business.thread} "
            f"has no email to draft in; resolve Hand-off {handoff.id} with a note instead"
        )
    waiting = next(
        (written.draft for written in thread.drafts if written.draft.status is DraftStatus.QUEUED),
        None,
    )
    kept = () if waiting is None else waiting.guidance
    answers = tuple(
        dict.fromkeys(
            (
                *(waiting.answers if waiting is not None else ()),
                *(handoff.draft.answers if handoff.draft is not None else ()),
            )
        )
    )
    on = (
        *_guidance_on(memory, [given for given in kept if given.handoff_id != handoff.id]),
        _on(memory, handoff, guidance),
    )
    if any(message.kind is MessageKind.EMAIL for message in thread.messages):
        reply = True
    elif handoff.draft is not None:
        reply = _is_reply(handoff.draft)
    else:
        reply = handoff.item_kind is ItemKind.REPLY
    return _Plan(
        handoff=handoff,
        business=business,
        thread=thread,
        prospect=None if reply else memory.first_prospect(business),
        waiting=waiting,
        answers=answers,
        follow_up=_follow_up(memory, answers, on),
        guidance=on,
    )


def _plan_first_contact(
    memory: Memory,
    client: Client,
    handoff: HandOff,
    guidance: str,
    businesses: Mapping[str, Business],
) -> _Plan:
    """A first email to the Prospect of a Hand-off whose Business has never been drafted for.
    Refused when the Business has since been drafted for under another Prospect, or is on the
    do-not-contact list: a Business is never Claimed or Contacted twice."""
    prospect = None
    if handoff.item_kind is ItemKind.PROSPECT:
        prospect = memory.prospect(handoff.item_id, handoff.run_id)
    if prospect is None:
        raise RefusedError(f"Hand-off {handoff.id} has no Thread {handoff.thread} to draft in")
    if prospect.domain is None:
        raise RefusedError(f"{prospect.business_name} has no email address to draft to")
    if (business := businesses.get(prospect.domain)) is not None:
        raise RefusedError(
            contact_refusal(business, client.do_not_contact)
            or f"{business.name} is already {business.state}, in Thread {business.thread}: a "
            "Business is never Claimed or Contacted twice"
        )
    if prospect.domain in client.do_not_contact:
        raise RefusedError(f"{prospect.business_name} is on the do-not-contact list")
    return _Plan(
        handoff=handoff,
        business=None,
        thread=None,
        prospect=prospect,
        waiting=None,
        answers=(),
        follow_up=(),
        guidance=(GuidanceOn(handoff, guidance, prospect),),
    )


def _still_planned(memory: Memory, client: Client, plan: _Plan) -> None:
    """Refuse, inside the transaction that saves the new Draft, when what it was planned against
    changed while the Writer was drafting: the Hand-off, the Draft waiting, or the Business."""
    handoff = _answerable(memory, plan.handoff.id)
    businesses = memory.businesses()
    business = next((b for b in businesses.values() if b.thread == handoff.thread), None)
    waiting = None
    if business is not None:
        waiting = next((d.id for d in memory.queue() if d.thread == business.thread), None)
        if (refusal := contact_refusal(business, client.do_not_contact)) is not None:
            raise RefusedError(refusal)
    elif plan.prospect is not None and plan.prospect.domain in businesses:
        business = businesses[plan.prospect.domain]
    planned = None if plan.waiting is None else plan.waiting.id
    if (business is None) != (plan.business is None) or waiting != planned:
        raise RefusedError(
            f"Thread {handoff.thread} changed while the Writer was drafting; nothing was saved, "
            "so draft from Hand-off again"
        )


def _open_through(
    opener: HandOffOpener, client_folder: Path, requests: Sequence[HandOffRequest]
) -> None:
    """Open a run's Hand-offs through the opener. Those it cannot open are opened directly, with
    a warning saying why, so none the run asks for is lost."""
    try:
        opener.open(client_folder, requests)
    except HandOffsNotOpenedError as error:
        rest = requests[error.opened :]
        for request in rest:
            open_handoff(client_folder, request)
        count = f"{len(rest)} Hand-off{'' if len(rest) == 1 else 's'}"
        _log.warning(
            "Could not open %s through %s, so opened them directly: %s",
            count,
            error.through,
            error.cause,
        )


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_run_decisions(client_folder: Path, run_id: int) -> list[RunDecision]:
    """One run's decisions, in the order they were made, each with the Thread its item's Business
    has now (where a person reads it), the Prospect it was about, and when a reply was received.

    Raises NotFoundError when there is no such run.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.run_decisions(run_id)
    if found is None:
        raise NotFoundError(f"there is no run {run_id}")
    return found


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


def usage_outside_runs(client_folder: Path) -> tuple[RoleUsage, ...]:
    """The calls, tokens and cost of every Draft written outside a run (from Guidance), totalled
    for each role and the model that answered, in role order. A model error saves no Draft, so
    what its calls cost is not counted."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return tuple(memory.usage_outside_runs())


def list_facts_in_force(client_folder: Path, run_id: int) -> list[Fact]:
    """The Facts a run worked from, in Fact sheet order, each changed one with the date of
    its change and its detail before. A stopped run has none."""
    with open_memory(client_folder) as memory:
        return memory.facts_in_force(run_id)


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
