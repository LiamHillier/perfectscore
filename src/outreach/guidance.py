"""Drafting from a Hand-off's Guidance: the Writer words a person's own answer, and the
Draft goes through the same checks as any other."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from outreach.client import (
    Client,
    ClientFolderError,
    load_client,
    read_fact_sheet_in_force,
    require_client_folder,
    write_refusal_alert,
)
from outreach.domain import (
    Business,
    Draft,
    DraftStatus,
    HandOff,
    HandOffStatus,
    ItemKind,
    MessageKind,
    Prospect,
    Question,
    RefusedError,
    RefusedWithAlertError,
    Thread,
)
from outreach.drafting import (
    FirstEmail,
    Meter,
    ReplyEmail,
    add_first_email,
    check_failure,
    first_email,
    follow_up_questions,
    guidance_on,
    guidance_on_handoff,
    is_reply,
    replacement_reason,
    reply_email,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model
from outreach.paths import shown_path
from outreach.roles import GuidanceOn
from outreach.rules import contact_refusal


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
    meter = Meter(model)
    facts = fact_sheet.details()
    email: FirstEmail | ReplyEmail
    if plan.prospect is not None:
        first_email_facts = {
            name: detail
            for name, detail in facts.items()
            if name not in client.rules.first_email_leaves_out
        }
        email = first_email(meter, client, first_email_facts, plan.prospect, plan.guidance)
    else:
        assert plan.thread is not None
        email = reply_email(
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
            assert isinstance(email, FirstEmail)
            draft_id = add_first_email(memory, None, email, status)
        else:
            draft_id = memory.add_draft(
                None,
                plan.business.domain,
                email.prospect.email if isinstance(email, FirstEmail) else email.recipient,
                email.subject,
                email.text,
                email.facts_used,
                email.checks,
                status,
                email.answers if isinstance(email, ReplyEmail) else (),
                email.guidance,
            )
        memory.written_outside_run(draft_id, drafted_at, as_at, meter.usage())
        if email.failed:
            memory.guidance_failed(draft_id, handoff.id, check_failure(email.checks)[1])
        elif plan.waiting is not None:
            reason = (
                f"Guidance on Hand-off {handoff.id} is answered in one new Draft, which answers "
                "everything this one did as well"
            )
            memory.withdraw_draft(plan.waiting.id, replacement_reason(plan.waiting, reason))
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
        *guidance_on(memory, [given for given in kept if given.handoff_id != handoff.id]),
        guidance_on_handoff(memory, handoff, guidance),
    )
    if any(message.kind is MessageKind.EMAIL for message in thread.messages):
        reply = True
    elif handoff.draft is not None:
        reply = is_reply(handoff.draft)
    else:
        reply = handoff.item_kind is ItemKind.REPLY
    return _Plan(
        handoff=handoff,
        business=business,
        thread=thread,
        prospect=None if reply else memory.first_prospect(business),
        waiting=waiting,
        answers=answers,
        follow_up=follow_up_questions(memory, answers, on),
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
