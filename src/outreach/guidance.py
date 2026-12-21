"""Drafting from a Hand-off's Guidance: the Writer words a person's own answer, and the
Draft goes through the same checks as any other."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from outreach.client import Client, load_client, write_refusal_alert
from outreach.csv_files import read_fact_sheet_in_force
from outreach.domain import (
    Business,
    Draft,
    DraftKind,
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
    first_email,
    follow_up_questions,
    guidance_on,
    guidance_on_handoff,
    replacement_reason,
    reply_email,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model
from outreach.own_files import ClientFolderError, require_client_folder
from outreach.paths import shown_path
from outreach.roles import GuidanceOn
from outreach.rules import business_of, contact_refusal, on_do_not_contact
from outreach.thread_save import OutsideRun, Snapshot, ThreadChangedError, saving, snapshot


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
    fails is kept as failed: it opens no second Hand-off and replaces nothing, and it is linked
    to this Hand-off alone, which records why it failed, so the person can try again with
    different Guidance; the Draft waiting keeps its own Guidance. The calls, tokens and cost are
    recorded on the Draft, and so are the Facts in force it was written from, as a run's are, so
    approval and the next run can tell whether it still holds. The Draft enters its Thread as
    thread_save.py says, as a run's do.

    Raises RefusedError, changing nothing, for Guidance with nothing in it, a Hand-off that does
    not exist, is not open or already has a Draft from its Guidance waiting, whose Business the
    Guarantees forbid contacting, or whose Business was contacted outside the pipeline (a logged
    contact, with no email to draft in); the same once the Writer has drafted, inside the
    transaction that would save the Draft, and also when the Thread changed meanwhile (its
    waiting Draft approved, rejected, withdrawn or edited, a Draft queued on it, or its Business
    drafted for or contacted), so a person's action is never overwritten; RefusedWithAlertError,
    after writing an alert as a run would, when the Fact sheet or another Client file is missing
    or invalid; and ModelError, changing nothing, when a model gives no usable answer.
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
        planned = snapshot(memory)
        plan = _plan(memory, client, handoff, guidance, planned)
    meter = Meter(model)
    facts = fact_sheet.details()
    email: FirstEmail | ReplyEmail
    if plan.prospect is not None:
        email = first_email(meter, client, facts, plan.prospect, plan.guidance)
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
    replacing = None
    if plan.waiting is not None:
        replacing = replacement_reason(
            plan.waiting,
            f"Guidance on Hand-off {handoff.id} is answered in one new Draft, which answers "
            "everything this one did as well",
        )
    written = OutsideRun(handoff.id, drafted_at, as_at, meter.usage(), fact_sheet.facts)
    with open_memory(client_folder) as memory, saving(memory, planned) as save:
        _still_answerable(memory, client, handoff)
        try:
            entered = save.enter(email, written, replacing=replacing)
        except ThreadChangedError as changed:
            raise RefusedError(
                f"Thread {handoff.thread} changed while the Writer was drafting "
                f"({changed.change.what}); nothing was saved, so draft from Hand-off again"
            ) from None
    return GuidanceDraft(draft=entered.draft, replaced=entered.replaced)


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


def _plan(
    memory: Memory, client: Client, handoff: HandOff, guidance: str, planned: Snapshot
) -> _Plan:
    """What to draft for a Hand-off, refusing when the Guarantees forbid contacting its Business
    or there is nothing to draft in.

    Once an email has been approved in the Thread, whatever comes next is a reply. Before, a
    Hand-off carrying a failed Draft gets one of the same kind in its place, one on a reply gets
    a reply, and one on a Prospect (the Decider was unsure about it) gets a first email. The
    Draft waiting is the one in ``planned``, the Threads as read before any model is asked."""
    businesses = planned.businesses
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
    waiting = planned.waiting.get(business.thread)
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
        reply = handoff.draft.kind is not DraftKind.FIRST_EMAIL
    else:
        reply = handoff.item_kind is ItemKind.REPLY
    return _Plan(
        handoff=handoff,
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
    if (business := business_of(prospect.domain, businesses)) is not None:
        raise RefusedError(
            contact_refusal(business, client.do_not_contact)
            or f"{business.name} is already {business.state}, in Thread {business.thread}: a "
            "Business is never Claimed or Contacted twice"
        )
    if on_do_not_contact(prospect.domain, client.do_not_contact):
        raise RefusedError(f"{prospect.business_name} is on the do-not-contact list")
    return _Plan(
        handoff=handoff,
        thread=None,
        prospect=prospect,
        waiting=None,
        answers=(),
        follow_up=(),
        guidance=(GuidanceOn(handoff, guidance, prospect),),
    )


def _still_answerable(memory: Memory, client: Client, handoff: HandOff) -> None:
    """Refuse, inside the transaction that saves the new Draft, when the Hand-off can no longer
    be answered, or the Guarantees now forbid contacting its Business."""
    _answerable(memory, handoff.id)
    business = next((b for b in memory.businesses().values() if b.thread == handoff.thread), None)
    if business is not None and (refusal := contact_refusal(business, client.do_not_contact)):
        raise RefusedError(refusal)
