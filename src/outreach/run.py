"""The run: ``run_day`` reads one Client's inbox for one run date, decides each item, drafts
what it may, and remembers it all, in one transaction at its end; only a Stop is saved sooner, as
soon as the run knows it.

Nothing here reads the clock: the run date is passed in, and so is the model.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from outreach.client import Client, load_client, read_inbox, write_alert
from outreach.csv_files import read_fact_sheet_in_force
from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    Decision,
    Draft,
    DraftKind,
    FactChange,
    FactSheet,
    HandOffCause,
    HandOffRequest,
    HandOffStatus,
    ItemKind,
    OutboxEntry,
    Outcome,
    Prospect,
    RoleUsage,
    RunStatus,
)
from outreach.drafting import (
    FAILED_DRAFT_RULE,
    FirstEmail,
    Meter,
    ReplyEmail,
    Waiting,
    Withdrawal,
    check_failure,
    deferred_decision,
    first_email,
    follow_up_questions,
    guidance_on,
    replacement_reason,
    reply_email,
)
from outreach.handoffs import HandOffOpener, completed, open_in_memory, open_through
from outreach.memory import Memory, open_memory
from outreach.model import Model, ModelError
from outreach.own_files import ClientFolderError, require_client_folder
from outreach.replies import (
    ReadReply,
    answer_replies,
    known_stops,
    messages_so_far,
    read_reply,
    remember_reply,
    reply_threads,
    save_stops,
)
from outreach.roles import decide_prospect
from outreach.rules import (
    SystemRule,
    check_prospects,
    closure,
    contact_refusal,
)
from outreach.thread_save import (
    Change,
    RunItem,
    Snapshot,
    ThreadSave,
    saving,
    snapshot,
)


@dataclass(frozen=True)
class RunResult:
    """What one run of a day decided."""

    #: None when a run of the date had completed before, the date had nothing new since and no
    #: queued Draft needed redrafting, so nothing was run or logged.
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
        """A run of the date had completed, every item for the date was already processed and
        every queued Draft still held, so nothing changed or was logged."""
        return self.run_id is None


@dataclass(frozen=True)
class _NewHandOff:
    """A Hand-off a run opens for a Prospect, with the failed first email it carries, if any."""

    prospect: Prospect
    cause: HandOffCause
    summary: str
    email: FirstEmail | None = None


def run_day(
    client_folder: Path,
    run_date: date,
    model: Model,
    handoff_opener: HandOffOpener | None = None,
) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else but the Client's latest run date,
    which says which Fact changes are in force. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.

    Every Prospect is processed once per run date, every Fact change once, and every reply
    once, whichever date's file gives it: a reply a later file repeats (the same Thread and time
    received) is not read, appended or answered again. A date with nothing to decide (no file,
    or a business list holding only its header) is logged as a completed run with no decisions
    until a run of it has completed, so it counts as run and the walk-through moves past it.
    Once one has, a run finding every item for the date already processed, and every queued
    Draft still holding, reports nothing new: nothing is decided, changed or logged.

    The run works from the Facts in force: the Fact sheet file with every Fact change dated on
    or before the run date applied, or on or before the Client's latest run date when that is
    later. So a missed earlier date run after a later one writes from the newest Facts already
    in force, never from a detail a Fact change has replaced. Each Fact change not yet recorded
    is recorded as a decision, naming the queued Drafts and the approved emails that used the
    old detail. The Facts in force are kept with the run, as what every Draft it writes was
    written from.

    Replies come next, before any Prospect. Each is appended to its Thread and checked for a
    Stop: the Client's Stop keywords in code, in the sender's own words, then the Decider. A Stop
    Suppresses the Business for good; nothing is drafted in answer. Each Stop is saved as soon
    as the run knows it, in a short write of its own, so that approval refuses the Business's
    waiting Draft while the models are asked: those the Stop keywords catch before any model is
    asked, and one the Decider finds as soon as it says so. The run's save at its end takes them
    as its own: none is saved twice, none counts as a person changing its Thread meanwhile, and
    each is decided, and its Business's waiting Draft withdrawn, as any Stop is. When a run does
    not finish, the Stops it saved stay in force, and the next run of the date reads each such
    reply as the Stop already saved, asking no model. A reply naming no Thread, from a
    Suppressed Business, that the Decider is unsure about, or that asks nothing, is passed to a
    person.
    Otherwise the Decider reads it against its Thread: each question the Fact sheet covers is
    answered in a reply Draft, written with the whole Thread as context and put through the
    same checks as any Draft; each it does not, and each on a Hand-off topic, goes to a person
    as a Hand-off of its own. A Thread never has two Drafts waiting: a reply on a Thread with a
    Draft waiting gets one new Draft answering both, which replaces the waiting one.

    Then each new Prospect is checked in code: its id (blank, repeated in the list, or naming
    another Business's Thread), the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    A first email that passes the code checks and the Reviewer is queued; one that fails
    either, and a Prospect the Decider is unsure about, goes to a person as a Hand-off.

    A reply or Prospect a model gives no usable answer about is deferred: it changes nothing
    and is not marked processed, the rest of the run carries on, and the run completes with
    deferred items. A later run of the same date takes up only the deferred ones.

    Last, every Draft queued before the run that no longer holds is withdrawn with a reason:
    its Business is Suppressed by a Stop (this run's or an earlier one) or on the
    do-not-contact list, or a row of this run's list says it no
    longer holds (by a Field rule marked as withdrawing a queued Draft), or a Fact it used is
    no longer in force with the detail it was written from: a Fact change this run applies
    changed it, its detail on the Fact sheet changed otherwise (the file edited on Setup, say),
    or it is no longer on the Fact sheet. Every run checks every queued Draft for this, whatever
    its date brings. The last is redrafted from the Facts in force, through the same checks as
    any Draft: a first email to the same Prospect, a reply answering the same questions; a Fact
    no longer on the Fact sheet is not there for it. When the model gives no usable answer for
    a redraft, its Draft stays queued, unapprovable, and is deferred for the next run: the Fact
    change it used is, or, when it used none this run applies, a decision of its own on the
    Draft says so.

    Without ``handoff_opener``, the run opens its Hand-offs itself, in the same transaction as
    everything else it saves. With one, such as the MCP server's, it hands them to it once the
    rest is saved, and the opener opens them; any it cannot open, the run opens directly.
    """
    require_client_folder(client_folder)
    with open_memory(client_folder) as memory:
        latest = memory.latest_run_date()
    try:
        fact_sheet = read_fact_sheet_in_force(client_folder, max(run_date, latest or run_date))
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    facts = fact_sheet.details()
    with open_memory(client_folder) as memory:
        # What the run plans against: every Thread as it read it, before any model is asked.
        planned = snapshot(memory)
        # A reply is read once, whichever date's file gives it: an export that overlaps the
        # one before repeats replies already read.
        processed_replies = memory.processed(None, ItemKind.REPLY)
        processed = memory.processed(run_date, ItemKind.PROSPECT)
        businesses = dict(planned.businesses)
        named_threads = memory.named_threads()
        fact_changes = [
            change
            for change in fact_sheet.changes
            if change.id not in memory.processed(change.dated, ItemKind.FACT_CHANGE)
        ]
        quoted = {change.fact: memory.outbox(using_fact=change.fact) for change in fact_changes}
        # Fact name -> the change this run applies to it, when the detail really changed.
        changed = {change.fact: change for change in fact_changes if change.detail != change.was}
        waiting = _waiting(memory, planned, facts, changed, businesses)
        replies = [reply for reply in inbox.replies if reply.id not in processed_replies]
        reply_ids = {reply.id for reply in replies}
        # The Stops a run that read these replies saved before it failed to finish, by reply.
        saved = {stop.reply: stop for stop in memory.suppressions() if stop.reply in reply_ids}
        threads = reply_threads(memory, businesses, {reply.thread for reply in replies})
        open_questions = tuple(
            handoff for handoff in memory.handoffs(HandOffStatus.OPEN) if handoff.question
        )
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    no_longer_hold = any(item.no_longer_in_force for item in waiting)
    if not replies and not prospects and not fact_changes and not no_longer_hold:
        return _nothing_to_decide(client_folder, client.identity.name, run_date, fact_sheet)
    # A Stop is saved as soon as it is known, so that no Draft to a Business that asked to stop
    # can be approved while the models are asked. Those code catches are saved first, before any
    # model is asked.
    known = known_stops(client, replies, businesses, saved)
    save_stops(
        client_folder, run_date, [read for read in known.values() if read.reply.id not in saved]
    )
    # The domain of each Business whose Stop is saved: none is saved twice.
    stopped = {read.suppresses.domain for read in known.values() if read.suppresses is not None}
    meter = Meter(model)
    # Replies come first, so that a Stop received overnight is in force before anything
    # is drafted.
    read_replies: list[ReadReply] = []
    for reply in replies:
        so_far = messages_so_far(threads, read_replies, reply.thread)
        read = known.get(reply.id) or read_reply(meter, client, facts, reply, businesses, so_far)
        read_replies.append(read)
        if (stopping := read.suppresses) is not None:
            if stopping.domain not in stopped:
                # A Stop the Decider found is saved as soon as it says so.
                save_stops(client_folder, run_date, [read])
                stopped.add(stopping.domain)
            businesses[stopping.domain] = replace(stopping, state=BusinessState.SUPPRESSED)
    # As the Businesses stand now, so that the last step withdraws every Draft waiting for a
    # Business a Stop above Suppressed.
    waiting = [replace(item, business=businesses[item.business.domain]) for item in waiting]
    answered = answer_replies(
        meter, client, facts, read_replies, businesses, threads, waiting, open_questions
    )
    read_replies = answered.reads
    replaced = {withdrawal.draft.id for withdrawal in answered.withdrawals}
    waiting = [item for item in waiting if item.draft.id not in replaced]
    decisions = check_prospects(
        prospects, client.rules.field_rules, client.do_not_contact, businesses, named_threads
    )
    queued: list[FirstEmail] = []
    handoffs: list[_NewHandOff] = []
    for index, prospect in enumerate(prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        try:
            decision = decide_prospect(meter, prospect, client.rules.judgement_rules)
            email = None
            if decision.outcome is Outcome.DRAFT:
                email = first_email(meter, client, facts, prospect)
        except ModelError as error:
            decisions[index] = deferred_decision(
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
    withdrawals, not_redrafted = _withdrawals(meter, client, facts, waiting, prospects, run_date)
    withdrawals = [*answered.withdrawals, *withdrawals]
    reply_drafts = answered.drafts
    usage = meter.usage()
    # Every Hand-off the run opens, in the order it opens them.
    requests: list[HandOffRequest] = []
    with open_memory(client_folder) as memory, saving(memory, planned) as save:
        # A person may have approved, edited or rejected a Draft, or drafted from Guidance, while
        # the models were asked. What the run planned against a Thread that changed meanwhile is
        # deferred, so the next run of the date takes it up afresh; nothing they did is undone.
        held = _Held.of(save, run_date, read_replies, reply_drafts, withdrawals, memory)
        read_replies, reply_drafts, withdrawals = held.reads, held.drafts, held.withdrawals
        for index, prospect in enumerate(prospects):
            if prospect.domain is None or (moved := save.change(prospect.domain)) is None:
                continue
            if any(email.prospect is prospect for email in queued) or any(
                handoff.prospect is prospect and handoff.email is not None for handoff in handoffs
            ):
                decisions[index] = _drafted_for_meanwhile(prospect, moved, run_date)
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
            *_left_queued(waiting, not_redrafted, held.changed),
        ]
        deferred = {(d.item_kind, d.item_id) for d in decisions if d.outcome is Outcome.DEFERRED}
        status = RunStatus.COMPLETED_WITH_DEFERRED if deferred else RunStatus.COMPLETED
        run_id = memory.add_run(run_date, status)
        memory.add_usage(run_id, usage)
        memory.add_facts_in_force(run_id, fact_sheet.facts)
        for read in read_replies:
            requests += remember_reply(memory, run_id, read)
        memory.mark_processed(
            run_date, ItemKind.REPLY, [read.reply.id for read in read_replies if not read.deferred]
        )
        for answer in reply_drafts:
            requests += _enter(save, answer, RunItem(run_id, ItemKind.REPLY, answer.reply))
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        for email in queued:
            _enter(save, email, RunItem(run_id, ItemKind.PROSPECT, email.prospect.id))
        for handoff in handoffs:
            if handoff.email is not None:
                item = RunItem(run_id, ItemKind.PROSPECT, handoff.prospect.id)
                requests += _enter(save, handoff.email, item)
                continue
            requests.append(
                HandOffRequest(
                    thread=handoff.prospect.id,
                    business=handoff.prospect.business_name,
                    cause=handoff.cause,
                    summary=handoff.summary,
                    run_id=run_id,
                    item_kind=ItemKind.PROSPECT,
                    item_id=handoff.prospect.id,
                )
            )
        for withdrawal in withdrawals:
            # Withdrawn first: a Draft written in its place enters a Thread with none waiting.
            save.withdraw(withdrawal.draft, withdrawal.reason)
            if withdrawal.redraft is not None:
                item = RunItem(run_id, ItemKind.DRAFT, str(withdrawal.draft.id))
                requests += _enter(save, withdrawal.redraft, item)
        memory.mark_processed(
            run_date,
            ItemKind.PROSPECT,
            [p.id for p in prospects if (ItemKind.PROSPECT, p.id) not in deferred],
        )
        for change in fact_changes:
            if (ItemKind.FACT_CHANGE, change.id) not in deferred:
                memory.mark_processed(change.dated, ItemKind.FACT_CHANGE, [change.id])
        requests = [completed(request) for request in requests]
        if handoff_opener is None:
            for request in requests:
                open_in_memory(memory, request)
    if handoff_opener is not None and requests:
        open_through(handoff_opener, client_folder, requests)
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
        usage=usage,
    )


def _enter(save: ThreadSave, email: FirstEmail | ReplyEmail, item: RunItem) -> list[HandOffRequest]:
    """Add a Draft the run wrote for an item to its Thread. Returns the Hand-off to open for it
    when it failed its checks."""
    entered = save.enter(email, item)
    return [] if entered.handoff is None else [entered.handoff]


def _thread_changed(change: Change, run_date: date) -> str:
    """Why an item is deferred when its Thread changed while the models were asked."""
    return (
        f"Thread {change.thread} changed during the run ({change.what}), so nothing was saved for "
        f"it; the next run of {run_date.isoformat()} takes it up"
    )


def _drafted_for_meanwhile(prospect: Prospect, change: Change, run_date: date) -> Decision:
    """A Prospect whose Business was drafted for or contacted while the run drafted for it."""
    return Decision(
        item_kind=ItemKind.PROSPECT,
        item_id=prospect.id,
        subject=prospect.business_name,
        outcome=Outcome.DEFERRED,
        rule=SystemRule.THREAD_CHANGED,
        reason=f"{change.what} during the run (Thread {change.thread}), so nothing was saved for "
        f"it; the next run of {run_date.isoformat()} takes it up",
    )


@dataclass(frozen=True)
class _Held:
    """What a run keeps of its plan once it sets aside what it planned against a Thread that
    changed while the models were asked."""

    reads: list[ReadReply]
    drafts: list[ReplyEmail]
    withdrawals: list[Withdrawal]
    #: Withdrawals left out, each of which would have put a new Draft in its Draft's place: the
    #: Fact changes they used are deferred with them.
    dropped: list[Withdrawal]
    #: Draft id -> what changed on its Thread, for each dropped withdrawal.
    changed: dict[int, str]

    @classmethod
    def of(
        cls,
        save: ThreadSave,
        run_date: date,
        reads: Sequence[ReadReply],
        drafts: Sequence[ReplyEmail],
        withdrawals: Sequence[Withdrawal],
        memory: Memory,
    ) -> _Held:
        """Set aside each reply Draft and each replacement on a Thread that changed since the
        run read it, deferring the replies it answers. A withdrawal that replaces nothing (its
        Business is Suppressed, say) still withdraws its Draft if that is still queued."""
        reads = list(reads)

        def defer(email: FirstEmail | ReplyEmail, change: Change) -> None:
            reason = _thread_changed(change, run_date)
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
            if (change := save.change(email.domain)) is not None:
                defer(email, change)
            else:
                kept_drafts.append(email)
        still_queued = {draft.id for draft in memory.queue()}
        kept: list[Withdrawal] = []
        dropped: list[Withdrawal] = []
        changed: dict[int, str] = {}
        for withdrawal in withdrawals:
            change = save.change(withdrawal.business.domain)
            if change is None:
                kept.append(withdrawal)
            elif withdrawal.redraft is None:
                if withdrawal.draft.id in still_queued:
                    kept.append(withdrawal)
            else:
                defer(withdrawal.redraft, change)
                dropped.append(withdrawal)
                changed[withdrawal.draft.id] = change.what
        return cls(reads, kept_drafts, kept, dropped, changed)


def _failed_draft(email: FirstEmail) -> _NewHandOff:
    """The Hand-off for a first email that failed its checks, with the one-line reason."""
    cause, summary = check_failure(email.checks)
    return _NewHandOff(prospect=email.prospect, cause=cause, summary=summary, email=email)


def _handed_off(decision: Decision, handoff: _NewHandOff) -> Decision:
    """The decision on an item whose Draft failed, so went to a person instead of the queue."""
    return replace(
        decision,
        outcome=Outcome.HAND_OFF,
        rule=str(FAILED_DRAFT_RULE[handoff.cause]),
        reason=handoff.summary,
    )


def _waiting(
    memory: Memory,
    planned: Snapshot,
    facts: Mapping[str, str],
    changed: Mapping[str, FactChange],
    businesses: Mapping[str, Business],
) -> list[Waiting]:
    """Every queued Draft, oldest first, with any Guidance it was written from, the Facts it
    used that are no longer in force with the detail it was written from (``facts`` are the
    Facts in force), the changes this run applies to them, and what redrafting it takes when
    there are any: for a first email, its Prospect; for a reply or a Follow-up, its Thread and
    the questions still with a person from the replies it answers."""
    by_thread = {business.thread: business for business in businesses.values()}
    waiting = []
    for draft in planned.waiting.values():
        business = by_thread[draft.thread]
        no_longer = memory.facts_no_longer_in_force(draft.id, facts)
        used = [changed[name] for name in no_longer.changed if name in changed]
        guidance = guidance_on(memory, draft.guidance)
        if not no_longer:
            waiting.append(Waiting(draft, business, used, None, guidance=guidance))
        elif draft.kind is not DraftKind.FIRST_EMAIL:
            thread = memory.thread(business.thread)
            follow_up = follow_up_questions(memory, draft.answers, guidance)
            waiting.append(
                Waiting(draft, business, used, None, thread, follow_up, guidance, no_longer)
            )
        else:
            prospect = memory.first_prospect(business)
            waiting.append(Waiting(draft, business, used, prospect, None, (), guidance, no_longer))
    return waiting


def _withdrawals(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    waiting: Sequence[Waiting],
    prospects: Sequence[Prospect],
    run_date: date,
) -> tuple[list[Withdrawal], dict[int, ModelError]]:
    """Every waiting Draft that no longer holds, in queue order, and the model error for each
    that used a Fact no longer in force but could not be redrafted.

    One whose Business is on the do-not-contact list, or that a row of this run's list says
    no longer holds, is withdrawn. One that used a Fact no longer in force with the detail it
    was written from is withdrawn and redrafted from the Facts in force (a reply by the reply
    Writer, answering the same questions), through the same checks as any Draft; a Fact no
    longer on the Fact sheet is not there for the redraft. When the model gives no usable answer
    for its redraft it is left queued for a later run to redraft; approval refuses it
    meanwhile, since a Fact it used no longer holds.
    """
    withdrawals = []
    not_redrafted = {}
    for item in waiting:
        reason = contact_refusal(item.business, client.do_not_contact) or closure(
            item.business, prospects, client.rules.field_rules, run_date
        )
        if reason is not None:
            withdrawals.append(
                Withdrawal(item.draft, item.business, reason, changes_used=item.changes_used)
            )
            continue
        if not item.no_longer_in_force:
            continue
        try:
            redraft = _redraft(model, client, facts, item)
        except ModelError as error:
            not_redrafted[item.draft.id] = error
            continue
        used = _no_longer_held(item)
        outcome = (
            "the redraft failed its checks and went to a person: "
            f"{check_failure(redraft.checks)[1]}"
            if redraft.failed
            else "redrafted from the current Facts"
        )
        withdrawals.append(
            Withdrawal(
                item.draft,
                item.business,
                replacement_reason(item.draft, f"{used}; {outcome}"),
                changes_used=item.changes_used,
                redraft=redraft,
            )
        )
    return withdrawals, not_redrafted


def _no_longer_held(item: Waiting) -> str:
    """Why a waiting Draft no longer holds, Fact by Fact: one a Fact change of this run changed,
    with the change's date; one whose detail has changed since otherwise, such as by an edit of
    the Fact sheet; and one no longer on the Fact sheet."""
    on = {change.fact: change.dated for change in item.changes_used}
    no_longer = item.no_longer_in_force
    return "; ".join(
        [
            *(
                f"Used {name}, which changed on {on[name].isoformat()}"
                if name in on
                else f"Used {name}, which has changed since it was written"
                for name in no_longer.changed
            ),
            *(f"Used {name}, which is no longer on the Fact sheet" for name in no_longer.removed),
        ]
    )


def _left_queued(
    waiting: Sequence[Waiting], not_redrafted: Mapping[int, ModelError], moved: Mapping[int, str]
) -> list[Decision]:
    """The decision on each waiting Draft that no longer holds and is left queued, unapprovable,
    for the next run to redraft, in queue order: its model error (``not_redrafted``), or what
    changed on its Thread during the run (``moved``), by Draft id. A Draft that used a Fact a
    change of this run changed has none: the change's decision names it, and is deferred."""
    decisions = []
    for item in waiting:
        if not item.no_longer_in_force or item.changes_used:
            continue
        if (error := not_redrafted.get(item.draft.id)) is not None:
            rule = SystemRule.MODEL_ERROR
            why = f"not yet redrafted, so not approvable: {' '.join(str(error).split())}"
        elif (what := moved.get(item.draft.id)) is not None:
            rule = SystemRule.THREAD_CHANGED
            why = f"its Thread changed during the run ({what}), so it is left for the next run"
        else:
            continue
        decisions.append(
            Decision(
                item_kind=ItemKind.DRAFT,
                item_id=str(item.draft.id),
                subject=item.draft.business,
                outcome=Outcome.DEFERRED,
                rule=rule,
                reason=f"{_no_longer_held(item)}; {why}",
                role=None if error is None else error.role,
            )
        )
    return decisions


def _redraft(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    item: Waiting,
) -> FirstEmail | ReplyEmail:
    """A waiting Draft written again from the current Facts: a first email to the same
    Prospect, or a reply answering the same questions in the same Thread, from the same
    Guidance, if any."""
    if item.thread is None:
        assert item.prospect is not None
        return first_email(model, client, facts, item.prospect, item.guidance)
    answers = item.draft.answers
    return reply_email(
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


def _withdrawal_decision(withdrawal: Withdrawal) -> Decision:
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


def _nothing_to_decide(
    client_folder: Path, client_name: str, run_date: date, fact_sheet: FactSheet
) -> RunResult:
    """A run of a date with nothing to decide. Until a run of the date has completed, it is
    logged as a completed run with no decisions, keeping the Facts in force, so the date counts
    as run; once one has, nothing is logged and the run reports nothing new."""
    with open_memory(client_folder) as memory, memory.transaction():
        if any(
            run.run_date == run_date and run.status is RunStatus.COMPLETED for run in memory.runs()
        ):
            run_id = None
        else:
            run_id = memory.add_run(run_date, RunStatus.COMPLETED)
            memory.add_facts_in_force(run_id, fact_sheet.facts)
    return RunResult(
        run_id=run_id,
        client_name=client_name,
        run_date=run_date,
        status=RunStatus.COMPLETED,
        decisions=(),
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
