"""Replies, as a run reads them: each is matched to its Thread, checked for a Stop, read by the
Decider, and answered from the Fact sheet or passed to a person. A Stop is saved on its own, as
soon as the run knows it (:func:`known_stops`, then :func:`save_stops`); the rest is remembered
with the run.

A reply names its Thread by the Thread's id, which is matched trimmed and ignoring case
(``thread_key``): ``x-1`` is Thread ``X-1``. A reply naming no Thread matches none. Once matched,
everything a reply opens is on its Thread as the Thread names itself."""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from outreach.client import Client
from outreach.domain import (
    Business,
    BusinessState,
    Decision,
    HandOff,
    HandOffCause,
    HandOffRequest,
    ItemKind,
    Message,
    MessageKind,
    Outcome,
    Question,
    Reply,
    Suppression,
    Thread,
    thread_key,
)
from outreach.drafting import (
    FAILED_DRAFT_RULE,
    ReplyEmail,
    Waiting,
    Withdrawal,
    check_failure,
    deferred_decision,
    replacement_reason,
    reply_email,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model, ModelError
from outreach.roles import decide_reply
from outreach.rules import (
    SystemRule,
    contact_refusal,
    stop_keyword,
)


@dataclass(frozen=True)
class _ReplyHandOff:
    """A Hand-off a reply opens: what caused it, its one-line summary, and the question it
    carries, for a question the Fact sheet does not cover."""

    cause: HandOffCause
    summary: str
    question: Question | None = None


@dataclass(frozen=True)
class ReadReply:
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


def read_reply(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    reply: Reply,
    businesses: Mapping[str, Business],
    so_far: Sequence[Message],
) -> ReadReply:
    """Match a reply to its Thread and read it: the Stop keyword check in code first, then the
    Decider, against ``so_far`` (the Thread's messages before it) and the Fact sheet in force.

    The Thread is the one whose id the reply names, trimmed and ignoring case; a reply naming no
    Thread, or one that does not exist, matches none. Such a reply, one from a Suppressed
    Business, one the Decider is unsure about, and one that asks nothing go to a person.
    Otherwise each question it asks is answered from the Fact sheet, when the Fact sheet covers
    it, or goes to a person as a Hand-off of its own. A reply the Decider gives no usable answer
    about is deferred.

    Reading a Stop saves nothing: the run saves it with :func:`save_stops` as soon as it knows it.
    """
    business = _business_on(businesses, reply.thread)
    if business is None:
        # With no Thread there is no Business to answer or to Suppress.
        return ReadReply(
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
        return ReadReply(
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
    if (stop := _keyword_stop(reply, business, client.rules.stop_keywords)) is not None:
        return stop
    try:
        reading = decide_reply(
            model, client.identity, reply, so_far, facts, client.rules.handoff_topics
        )
    except ModelError as error:
        return ReadReply(
            reply, business, deferred_decision(ItemKind.REPLY, reply.id, business.name, error)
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
        return ReadReply(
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
        return ReadReply(
            reply=reply,
            business=business,
            decision=decided(
                outcome=Outcome.HAND_OFF, rule=SystemRule.DECIDER_UNSURE, reason=reading.reason
            ),
            handoffs=(_ReplyHandOff(HandOffCause.DECIDER_UNSURE, reading.reason),),
        )
    if not reading.questions:
        # Every reply that is not a Stop and is not answered reaches a person.
        return ReadReply(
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
    return ReadReply(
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


def _keyword_stop(reply: Reply, business: Business, keywords: Sequence[str]) -> ReadReply | None:
    """A reply the Client's Stop keywords catch, read as the Stop it is; None when none does."""
    keyword = stop_keyword(reply.message, keywords)
    if keyword is None:
        return None
    reason = f'Matched the Stop keyword "{keyword}"'
    return _stopped(
        reply,
        business,
        Decision(
            ItemKind.REPLY, reply.id, business.name, Outcome.STOP, SystemRule.STOP_KEYWORD, reason
        ),
    )


def _stopped(reply: Reply, business: Business, stop: Decision) -> ReadReply:
    """A reply that is a Stop: its Business is Suppressed for good, and nothing answers it."""
    return ReadReply(
        reply=reply,
        business=business,
        decision=replace(stop, reason=f"{stop.reason}; Business Suppressed for good, no Draft"),
    )


def known_stops(
    client: Client,
    replies: Sequence[Reply],
    businesses: Mapping[str, Business],
    saved: Mapping[str, Suppression],
) -> dict[str, ReadReply]:
    """The Stops among a run's replies that code knows before any model is asked, by reply id,
    each read as :func:`read_reply` reads a Stop, so that the run can save them first and take
    these readings as its own.

    They are each reply the Client's Stop keywords catch, in order, on a Business that neither
    stood Suppressed before the run nor was stopped by a keyword in a reply before it (a Stop the
    Decider then finds in an earlier reply on it is a Stop too, but the one saved is this); and
    each reply whose Stop is saved already, when a run of its date saved it and then did not
    finish (``saved``, the Suppressions naming the run's replies, by reply id). That one is read
    as the same Stop again, without a model: by the keyword, if one still catches it, and
    otherwise by the rule it was saved with.
    """
    known: dict[str, ReadReply] = {}
    stopped = {d for d, b in businesses.items() if b.state is BusinessState.SUPPRESSED}
    for reply in replies:
        if (business := _business_on(businesses, reply.thread)) is None:
            continue
        if (suppression := saved.get(reply.id)) is not None:
            known[reply.id] = _saved_stop(reply, business, suppression, client.rules.stop_keywords)
        elif business.domain not in stopped and (
            stop := _keyword_stop(reply, business, client.rules.stop_keywords)
        ):
            known[reply.id] = stop
            stopped.add(business.domain)
    return known


def _saved_stop(
    reply: Reply, business: Business, suppression: Suppression, keywords: Sequence[str]
) -> ReadReply:
    """A reply whose Stop a run that did not finish saved, read as that Stop again."""
    if suppression.rule == SystemRule.STOP_KEYWORD and (
        stop := _keyword_stop(reply, business, keywords)
    ):
        return stop
    reason = (
        f"{suppression.rule}, saved by a run of {suppression.suppressed_on.isoformat()} that did "
        "not finish"
    )
    return _stopped(
        reply,
        business,
        Decision(ItemKind.REPLY, reply.id, business.name, Outcome.STOP, suppression.rule, reason),
    )


def save_stops(client_folder: Path, run_date: date, reads: Sequence[ReadReply]) -> None:
    """Save these Stops in one short write of their own: each Business is Suppressed for good,
    recording the reply that asked and how it was caught. A run saves each Stop as soon as it
    knows it, so that a person cannot approve a Draft to the Business while the models are asked
    (approval refuses a Suppressed Business), and saves none twice. With no Stops, nothing is
    written."""
    if not reads:
        return
    with open_memory(client_folder) as memory, memory.transaction():
        for read in reads:
            if (business := read.suppresses) is not None:
                memory.suppress(business.domain, run_date, read.reply.id, read.decision.rule)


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


def _business_on(businesses: Mapping[str, Business], name: str) -> Business | None:
    """The Business whose Thread a reply names, trimmed and ignoring case. None for a blank
    name, or one no Business's Thread has."""
    key = thread_key(name)
    return next((b for b in businesses.values() if key and thread_key(b.thread) == key), None)


def reply_threads(
    memory: Memory, businesses: Mapping[str, Business], names: Set[str]
) -> dict[str, Thread]:
    """The Threads these names name that exist, trimmed and ignoring case, each by the id it
    names itself by."""
    keys = {thread_key(name) for name in names} - {""}
    found = {}
    for business in businesses.values():
        if (
            thread_key(business.thread) in keys
            and (thread := memory.thread(business.thread)) is not None
        ):
            found[business.thread] = thread
    return found


def messages_so_far(
    threads: Mapping[str, Thread], reads: Sequence[ReadReply], name: str
) -> tuple[Message, ...]:
    """A Thread's messages so far: those in memory, then the replies this run has read on it.
    ``name`` is matched trimmed and ignoring case; a name no Thread in ``threads`` has gives
    none."""
    key = thread_key(name)
    thread = next((found for own, found in threads.items() if key and thread_key(own) == key), None)
    if thread is None:
        return ()
    own = thread.business.thread
    return (
        *thread.messages,
        *(
            _as_message(read.reply)
            for read in reads
            if read.business is not None and read.business.thread == own and not read.deferred
        ),
    )


def _as_message(reply: Reply) -> Message:
    return Message(
        kind=MessageKind.REPLY,
        at=reply.received_at,
        subject=None,
        text=reply.message,
        reply_id=reply.id,
    )


@dataclass(frozen=True)
class _Answers:
    """What answering a run's replies did."""

    #: Every reply read, in order, each decision as it stands after its Draft was written.
    reads: list[ReadReply]
    #: Reply Drafts written where no Draft was waiting, queued, or failed and with a person.
    drafts: list[ReplyEmail]
    #: Drafts waiting before the run, each replaced by a reply Draft that answers it as well.
    withdrawals: list[Withdrawal]


def answer_replies(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    reads: Sequence[ReadReply],
    businesses: Mapping[str, Business],
    threads: Mapping[str, Thread],
    waiting: Sequence[Waiting],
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
    drafts: list[ReplyEmail] = []
    withdrawals: list[Withdrawal] = []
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
            email = reply_email(
                model,
                client,
                facts,
                threads[business.thread],
                messages_so_far(threads, reads, business.thread),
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
                Withdrawal(
                    item.draft,
                    item.business,
                    replacement_reason(item.draft, reason),
                    changes_used=item.changes_used,
                    redraft=email,
                )
            )
        else:
            drafts.append(email)
    return _Answers(reads=reads, drafts=drafts, withdrawals=withdrawals)


def _unanswered(read: ReadReply, business: Business) -> ReadReply:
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


def _not_emailed(read: ReadReply) -> ReadReply:
    """A reply on the Thread of a Business whose contact was logged from outside the pipeline:
    the pipeline never emailed it, so there is no email to answer in, and a person reads the
    reply whole."""
    assert read.business is not None
    thread, message = read.business.thread, " ".join(read.reply.message.split())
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


def _deferred_read(read: ReadReply, error: ModelError) -> ReadReply:
    """A reply whose Draft a model gave no usable answer for: it changes nothing."""
    decision = deferred_decision(ItemKind.REPLY, read.reply.id, read.decision.subject, error)
    return replace(read, decision=decision, handoffs=(), questions=())


def _failed_reply(read: ReadReply, email: ReplyEmail) -> ReadReply:
    """A reply whose Draft failed its checks, so went to a person instead of the queue."""
    cause, summary = check_failure(email.checks)
    uncovered = [question for question in read.questions if not question.covered]
    reason = "; ".join(filter(None, [summary, _reply_reason((), uncovered)]))
    decision = replace(
        read.decision,
        outcome=Outcome.HAND_OFF,
        rule=str(FAILED_DRAFT_RULE[cause]),
        reason=reason,
    )
    return replace(read, decision=decision)


def remember_reply(memory: Memory, run_id: int, read: ReadReply) -> list[HandOffRequest]:
    """Append a reply to its Thread. Returns each Hand-off it opens, on its Thread as the Thread
    names itself (as the reply names it, when it names no Thread that exists). A deferred reply
    changes nothing, so the next run of its date reads it afresh. A Stop is saved already, by
    :func:`save_stops` as soon as the run knew it, so nothing here saves it again; the run's last
    step withdraws any Draft waiting for a Business a Stop Suppressed."""
    if read.deferred:
        return []
    if read.business is not None:
        memory.add_reply(read.business.domain, read.reply)
    return [
        HandOffRequest(
            thread=read.reply.thread if read.business is None else read.business.thread,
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
