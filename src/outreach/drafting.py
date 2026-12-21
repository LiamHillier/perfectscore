"""What a run and drafting from Guidance share: writing a Draft, checking it, and what
waits on a Thread. Saving it into its Thread is thread_save.py's."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from outreach.client import Client
from outreach.domain import (
    Business,
    CheckResult,
    Decision,
    Draft,
    FactChange,
    FactsNoLongerInForce,
    Guidance,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    Message,
    Outcome,
    Prospect,
    Question,
    RoleUsage,
    Thread,
)
from outreach.memory import Memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest, Role, Usage
from outreach.roles import (
    GuidanceOn,
    review_draft,
    write_first_email,
    write_reply,
)
from outreach.rules import SystemRule


class Meter:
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
class FirstEmail:
    """A first email written to a Prospect, with every check's result."""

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

    @property
    def domain(self) -> str:
        """The Prospect's email domain: its Business. A Prospect without one is never drafted
        for."""
        assert self.prospect.domain is not None
        return self.prospect.domain

    @property
    def recipient(self) -> str:
        return self.prospect.email

    @property
    def answers(self) -> tuple[Question, ...]:
        """A first email answers no question."""
        return ()


@dataclass(frozen=True)
class ReplyEmail:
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

    @property
    def domain(self) -> str:
        return self.business.domain


def reply_email(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    thread: Thread,
    so_far: Sequence[Message],
    answer: Sequence[Question],
    follow_up: Sequence[Question],
    reply: str,
    guidance: Sequence[GuidanceOn] = (),
) -> ReplyEmail:
    """The Writer writes the reply with the whole Thread so far as context, and any Guidance in
    a block of its own; code sets the subject ("Re: " and the Thread's subject), appends the
    unsubscribe line and runs the code checks; the Reviewer then checks it against the Facts
    and the Guidance. It goes to whoever the Thread's first email went to."""
    first = thread.drafts[0].draft
    written = write_reply(
        model, client.skill.body, client.identity, facts, so_far, answer, follow_up, guidance
    )
    text, checks = _checked(model, client, facts, written.body, guidance, follow_up=follow_up)
    return ReplyEmail(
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


def first_email(
    model: Model,
    client: Client,
    facts: Mapping[str, str],
    prospect: Prospect,
    guidance: Sequence[GuidanceOn] = (),
) -> FirstEmail:
    """The Writer writes the email from the Facts in force but those the Client's rules leave out
    of a first email, and from any Guidance as well; code sets the subject, appends the
    unsubscribe line and runs the code checks; the Reviewer then checks it against the same Facts
    and the Guidance it was written from. The Reviewer is not asked about an email a code check
    failed."""
    leaves_out = client.rules.first_email_leaves_out
    facts = {name: detail for name, detail in facts.items() if name not in leaves_out}
    written = write_first_email(
        model, client.skill.body, client.identity, facts, prospect, guidance
    )
    text, checks = _checked(model, client, facts, written.body, guidance, prospect.fields_shown)
    return FirstEmail(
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
    business: Mapping[str, str] | None = None,
    follow_up: Sequence[Question] = (),
) -> tuple[str, tuple[CheckResult, ...]]:
    """A Draft's full text, the Writer's body with the unsubscribe line appended by code, and
    every check's result: the code checks, which Guidance cannot switch off, then the
    Reviewer's verdict against the Facts, any Guidance it was written from, the questions a
    reply says a member of the team will follow up on and, for a first email, the business it
    is written to as the Writer saw it. The Reviewer is not asked about a Draft a code check
    failed."""
    text, checks = client.draft_standard.finish(body)
    if all(check.passed for check in checks):
        review = review_draft(
            model, client.identity, facts, text, guidance, business, follow_up=follow_up
        )
        checks = (*checks, review)
    return text, checks


def check_failure(checks: Sequence[CheckResult]) -> tuple[HandOffCause, str]:
    """What sends a Draft that failed its checks to a person, and the one-line reason.

    The Reviewer is asked only once every code check has passed, so a failed Reviewer is the
    one failure there is."""
    failed = [check for check in checks if not check.passed]
    reviewer_failed = failed[0].name == SystemRule.REVIEWER
    return (
        HandOffCause.REVIEWER if reviewer_failed else HandOffCause.DRAFT_CHECK,
        "; ".join(check.reason for check in failed),
    )


#: The rule a decision names when an item's Draft failed, for each cause.
FAILED_DRAFT_RULE = {
    HandOffCause.DRAFT_CHECK: SystemRule.DRAFT_CHECK,
    HandOffCause.REVIEWER: SystemRule.REVIEWER,
}


def deferred_decision(kind: ItemKind, item_id: str, subject: str, error: ModelError) -> Decision:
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
class Waiting:
    """A Draft queued before this run, written from the Facts in force then."""

    draft: Draft
    business: Business
    #: The changes this run applies to Facts it used that are no longer in force with the detail
    #: it was written from.
    changes_used: list[FactChange]
    #: The Prospect its first email was written to, to redraft it for, when it must be.
    prospect: Prospect | None
    #: For a reply, its Thread, to redraft it in, when it must be.
    thread: Thread | None = None
    #: For a reply, the questions from the replies it answers that are still with a person.
    follow_up: tuple[Question, ...] = ()
    #: Every Guidance it was written from, with its Hand-off: a Draft that replaces it keeps it.
    guidance: tuple[GuidanceOn, ...] = ()
    #: The Facts it used that are no longer in force with the detail it was written from, by a
    #: change this run applies or otherwise (the Fact sheet edited, say). It is redrafted when
    #: there are any.
    no_longer_in_force: FactsNoLongerInForce = field(default_factory=FactsNoLongerInForce)


@dataclass(frozen=True)
class Withdrawal:
    """A queued Draft that no longer holds, why, and the Draft written in its place, if any:
    queued when it passed its checks, failed (and handed to a person) when it did not."""

    draft: Draft
    business: Business
    reason: str
    #: The changes this run applies to Facts it used.
    changes_used: Sequence[FactChange] = ()
    redraft: FirstEmail | ReplyEmail | None = None


#: What code puts before a Thread's subject for a reply or a Follow-up in it.
_REPLY_SUBJECT = "Re: "


def guidance_on(memory: Memory, guidance: Sequence[Guidance]) -> tuple[GuidanceOn, ...]:
    """Each Guidance a Draft was written from, with the Hand-off it was given on."""
    return tuple(
        guidance_on_handoff(memory, handoff, given.text)
        for given in guidance
        if (handoff := memory.handoff(given.handoff_id)) is not None
    )


def guidance_on_handoff(memory: Memory, handoff: HandOff, guidance: str) -> GuidanceOn:
    """Guidance on a Hand-off as the Writer and the Reviewer are shown it: for a Hand-off on a
    Prospect, with the Prospect it is about."""
    prospect = None
    if handoff.item_kind is ItemKind.PROSPECT:
        prospect = memory.prospect(handoff.item_id, handoff.run_id)
    return GuidanceOn(handoff, guidance, prospect)


def follow_up_questions(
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


def replacement_reason(draft: Draft, reason: str) -> str:
    """The reason a waiting Draft is withdrawn with when a new Draft replaces it.

    The new Draft is the Writer's own: a person's edits are never carried over to it, so the
    reason for a Draft a person edited says so. Every path that replaces a waiting Draft (a Fact
    it used no longer in force with the detail it was written from, a new reply on its Thread,
    Guidance on its Thread's Hand-off) withdraws it with this reason."""
    if draft.edited_at is None:
        return reason
    return f"{reason}; the edits a person made to it were not carried over"
