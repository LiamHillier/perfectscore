"""A checked Draft entering its Thread, through the Thread-save module's own interface: the one way
a run and drafting from Guidance save a Draft. Memory is real, in a temporary folder; no model is
asked, since the emails come already checked."""

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    Business,
    BusinessState,
    CheckResult,
    Draft,
    DraftKind,
    DraftStatus,
    Fact,
    Guidance,
    HandOffCause,
    HandOffRequest,
    ItemKind,
    Prospect,
    Question,
    Reply,
    RoleUsage,
    RunStatus,
)
from outreach.drafting import FirstEmail, ReplyEmail
from outreach.memory import Memory, open_memory
from outreach.model import Role
from outreach.thread_save import (
    Change,
    OutsideRun,
    RunItem,
    ThreadChangedError,
    saving,
    snapshot,
)

RUN_DATE = date(2026, 3, 2)
AT = datetime(2026, 3, 2, 14, 0, tzinfo=timezone(timedelta(hours=10)))
DOMAIN = "acme.example"
PROSPECT = Prospect({"id": "P-1", "business": "Acme Lending", "email": "hello@acme.example"})
PASSED = (
    CheckResult("Client name", True, "Names the Client"),
    CheckResult("Reviewer", True, "Every claim is on the Fact sheet"),
)
PROMISE = 'Uses promise wording: "we guarantee"'
FAILED = (CheckResult("Promise wording", False, PROMISE),)
REVIEWER_FAILED = (
    CheckResult("Client name", True, "Names the Client"),
    CheckResult("Reviewer", False, "Neither supports the fee"),
)
IS_IT_FREE = Question(reply="P-1 2026-03-02T09:00+10:00", summary="Whether it is free", quote="?")
USAGE = (RoleUsage(Role.WRITER, "a-writer", 1, 100, 20, 0.25),)
FACTS = (Fact("Who we are", "Acme Lending, a lender."), Fact("Free review", "It is free."))


@pytest.fixture
def memory(tmp_path: Path) -> Iterator[Memory]:
    with open_memory(tmp_path) as opened:
        yield opened


@pytest.fixture
def run_id(memory: Memory) -> int:
    return memory.add_run(RUN_DATE, RunStatus.COMPLETED)


def first_email(
    checks: tuple[CheckResult, ...] = PASSED, guidance: tuple[Guidance, ...] = ()
) -> FirstEmail:
    return FirstEmail(PROSPECT, "Introducing us", "Hello.", ("Who we are",), checks, guidance)


def reply(
    business: Business,
    checks: tuple[CheckResult, ...] = PASSED,
    guidance: tuple[Guidance, ...] = (),
) -> ReplyEmail:
    return ReplyEmail(
        business=business,
        recipient=PROSPECT.email,
        subject="Re: Introducing us",
        text="Yes, it is free.",
        facts_used=("Free review",),
        checks=checks,
        answers=(IS_IT_FREE,),
        reply=IS_IT_FREE.reply,
        guidance=guidance,
    )


def waiting(memory: Memory, run_id: int, guidance: tuple[Guidance, ...] = ()) -> Draft:
    """A first email waiting on Acme Lending's Thread."""
    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(
            first_email(guidance=guidance), RunItem(run_id, ItemKind.PROSPECT, PROSPECT.id)
        )
    return entered.draft


def acme(memory: Memory) -> Business:
    return memory.businesses()[DOMAIN]


def handoff_on_acme(memory: Memory, run_id: int) -> int:
    """A Hand-off on Acme Lending's Thread, for a person to give Guidance on."""
    return memory.add_handoff(
        run_id,
        ItemKind.REPLY,
        IS_IT_FREE.reply,
        thread="P-1",
        business="Acme Lending",
        cause=HandOffCause.HANDOFF_TOPIC,
        summary="Asks about fees",
    )


# --- Queued or failed ---------------------------------------------------------------------------


def test_a_first_email_that_passed_is_queued_and_makes_its_business_claimed(
    memory: Memory, run_id: int
) -> None:
    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(first_email(), RunItem(run_id, ItemKind.PROSPECT, PROSPECT.id))

    draft = entered.draft
    assert (draft.status, draft.thread, draft.recipient, draft.subject) == (
        DraftStatus.QUEUED,
        "P-1",
        "hello@acme.example",
        "Introducing us",
    )
    assert (entered.replaced, entered.handoff) == (None, None)
    assert acme(memory) == Business(DOMAIN, "Acme Lending", "P-1", BusinessState.CLAIMED)
    assert memory.queue() == [draft]


def test_a_failed_draft_a_run_wrote_is_kept_and_opens_a_handoff_on_the_runs_item(
    memory: Memory, run_id: int
) -> None:
    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(first_email(FAILED), RunItem(run_id, ItemKind.PROSPECT, PROSPECT.id))

    assert entered.draft.status is DraftStatus.FAILED
    assert entered.handoff == HandOffRequest(
        thread="P-1",
        business="Acme Lending",
        cause=HandOffCause.DRAFT_CHECK,
        summary=PROMISE,
        run_id=run_id,
        item_kind=ItemKind.PROSPECT,
        item_id=PROSPECT.id,
        draft_id=entered.draft.id,
    )
    assert acme(memory).state is BusinessState.CLAIMED
    assert memory.queue() == []


def test_a_draft_written_outside_a_run_records_when_and_what_it_cost(
    memory: Memory, run_id: int
) -> None:
    handoff = handoff_on_acme(memory, run_id)
    approved(memory, waiting(memory, run_id))
    given = Guidance(handoff, "No fees.")

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(
            reply(acme(memory), guidance=(given,)), OutsideRun(handoff, AT, RUN_DATE, USAGE, FACTS)
        )

    assert (entered.draft.status, entered.draft.written_at, entered.draft.usage) == (
        DraftStatus.QUEUED,
        AT,
        USAGE,
    )
    assert entered.draft.guidance == (given,)
    assert entered.handoff is None
    assert memory.usage_outside_runs() == list(USAGE)


# --- What kind of Draft it is ------------------------------------------------------------------


def received(memory: Memory) -> None:
    """Acme Lending's reply asking whether it is free, appended to its Thread."""
    memory.add_reply(DOMAIN, Reply(IS_IT_FREE.reply, "P-1", AT, "Is it free?"))


def test_a_first_email_enters_as_a_first_email(memory: Memory, run_id: int) -> None:
    assert waiting(memory, run_id).kind is DraftKind.FIRST_EMAIL


def test_a_draft_answering_the_businesss_latest_reply_enters_as_a_reply(
    memory: Memory, run_id: int
) -> None:
    approved(memory, waiting(memory, run_id))
    received(memory)

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(reply(acme(memory)), RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply))

    assert entered.draft.kind is DraftKind.REPLY


def test_a_reply_written_from_guidance_alone_enters_as_a_reply(memory: Memory, run_id: int) -> None:
    # It answers nothing from the Fact sheet, and is still the answer to the Business's reply.
    handoff = handoff_on_acme(memory, run_id)
    approved(memory, waiting(memory, run_id))
    received(memory)
    alone = replace(reply(acme(memory), guidance=(Guidance(handoff, "No fees."),)), answers=())

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(alone, OutsideRun(handoff, AT, RUN_DATE, USAGE, FACTS))

    assert (entered.draft.answers, entered.draft.kind) == ((), DraftKind.REPLY)


def test_a_draft_after_the_clients_own_approved_email_enters_as_a_follow_up(
    memory: Memory, run_id: int
) -> None:
    # The reply was answered and the answer approved, so Guidance given since follows it up.
    handoff = handoff_on_acme(memory, run_id)
    approved(memory, waiting(memory, run_id))
    received(memory)
    with saving(memory, snapshot(memory)) as save:
        answered = save.enter(
            reply(acme(memory)), RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply)
        )
    approved(memory, answered.draft)
    alone = replace(reply(acme(memory), guidance=(Guidance(handoff, "No fees."),)), answers=())

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(alone, OutsideRun(handoff, AT, RUN_DATE, USAGE, FACTS))

    assert entered.draft.kind is DraftKind.FOLLOW_UP


# --- Taking the waiting Draft's place -----------------------------------------------------------


def test_a_draft_that_passed_takes_the_waiting_drafts_place_keeping_its_guidance(
    memory: Memory, run_id: int
) -> None:
    earlier = handoff_on_acme(memory, run_id)
    kept = Guidance(earlier, "Say it is free.")
    before = waiting(memory, run_id, guidance=(kept,))

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(
            reply(acme(memory), guidance=(kept,)),
            RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply),
            replacing="Answered in one new Draft",
        )

    assert entered.replaced is not None
    assert (entered.replaced.id, entered.replaced.status, entered.replaced.withdrawn_reason) == (
        before.id,
        DraftStatus.WITHDRAWN,
        "Answered in one new Draft",
    )
    assert memory.queue() == [entered.draft]
    assert entered.draft.guidance == (kept,)
    found = memory.handoff(earlier)
    assert found is not None
    assert found.guidance_draft == entered.draft


def test_a_draft_that_failed_replaces_nothing_and_takes_no_guidance_from_the_waiting_one(
    memory: Memory, run_id: int
) -> None:
    earlier = handoff_on_acme(memory, run_id)
    kept = Guidance(earlier, "Say it is free.")
    before = waiting(memory, run_id, guidance=(kept,))

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(
            reply(acme(memory), FAILED, guidance=(kept,)),
            RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply),
            replacing="Answered in one new Draft",
        )

    assert (entered.draft.status, entered.draft.guidance, entered.replaced) == (
        DraftStatus.FAILED,
        (),
        None,
    )
    assert entered.handoff is not None
    assert (entered.handoff.item_kind, entered.handoff.item_id) == (
        ItemKind.REPLY,
        IS_IT_FREE.reply,
    )
    assert memory.queue() == [before]
    found = memory.handoff(earlier)
    assert found is not None
    assert found.guidance_draft == before


def test_a_failed_draft_from_guidance_is_recorded_only_on_the_handoff_it_answers(
    memory: Memory, run_id: int
) -> None:
    earlier, answered = handoff_on_acme(memory, run_id), handoff_on_acme(memory, run_id)
    kept, given = Guidance(earlier, "Say it is free."), Guidance(answered, "Say we pay a fee.")
    before = waiting(memory, run_id, guidance=(kept,))

    with saving(memory, snapshot(memory)) as save:
        entered = save.enter(
            reply(acme(memory), REVIEWER_FAILED, guidance=(kept, given)),
            OutsideRun(answered, AT, RUN_DATE, USAGE, FACTS),
            replacing="Answered in one new Draft",
        )

    failed = entered.draft
    assert (failed.status, failed.guidance, entered.replaced, entered.handoff) == (
        DraftStatus.FAILED,
        (given,),
        None,
        None,
    )
    on_answered, on_earlier = memory.handoff(answered), memory.handoff(earlier)
    assert on_answered is not None
    assert on_earlier is not None
    assert (on_answered.guidance_draft, on_answered.guidance_failure) == (
        failed,
        "Neither supports the fee",
    )
    # The Hand-off whose Guidance the waiting Draft was written from is still answered by it.
    assert (on_earlier.guidance_draft, on_earlier.guidance_failure) == (before, None)
    assert memory.queue() == [before]


def test_a_thread_never_has_two_drafts_waiting(memory: Memory, run_id: int) -> None:
    before = waiting(memory, run_id)

    with (
        pytest.raises(ValueError, match=f"Thread P-1 has Draft {before.id} waiting already"),
        saving(memory, snapshot(memory)) as save,
    ):
        save.enter(reply(acme(memory)), RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply))

    assert memory.queue() == [before]
    # Memory refuses a second as well, whatever adds it.
    with pytest.raises(sqlite3.IntegrityError, match="at most one Draft waiting"):
        memory.add_draft(
            run_id=run_id,
            domain=DOMAIN,
            recipient=PROSPECT.email,
            subject="Re: Introducing us",
            text="Again.",
            facts_used=(),
            checks=PASSED,
            status=DraftStatus.QUEUED,
            kind=DraftKind.REPLY,
            answers=(),
            guidance=(),
        )


# --- What changed since the snapshot ------------------------------------------------------------


def approved(memory: Memory, draft: Draft) -> None:
    with memory.transaction():
        memory.approve(draft.id, AT)


def rejected(memory: Memory, draft: Draft) -> None:
    with memory.transaction():
        memory.reject(draft.id)


def withdrawn(memory: Memory, draft: Draft) -> None:
    with memory.transaction():
        memory.withdraw_draft(draft.id, "Suppressed")


def edited(memory: Memory, draft: Draft) -> None:
    with memory.transaction():
        memory.edit_draft(draft.id, "A person's own words.", PASSED, AT)


@pytest.mark.parametrize(
    ("acting", "what"),
    [
        (approved, "Draft {id} was approved"),
        (rejected, "Draft {id} was rejected"),
        (withdrawn, "Draft {id} was withdrawn"),
        (edited, "Draft {id} was edited"),
    ],
)
def test_a_waiting_draft_a_person_acted_on_since_the_snapshot_changes_its_thread(
    memory: Memory, run_id: int, acting: Callable[[Memory, Draft], None], what: str
) -> None:
    before = waiting(memory, run_id)
    planned = snapshot(memory)
    acting(memory, before)

    with pytest.raises(ThreadChangedError) as refused, saving(memory, planned) as save:
        assert save.change(DOMAIN) == Change("P-1", what.format(id=before.id))
        save.enter(
            reply(acme(memory)),
            RunItem(run_id, ItemKind.REPLY, IS_IT_FREE.reply),
            replacing="Answered in one new Draft",
        )

    assert refused.value.change == Change("P-1", what.format(id=before.id))
    assert [draft.id for draft in memory.queue()] == ([before.id] if acting is edited else [])


def test_a_draft_queued_since_the_snapshot_on_a_thread_with_none_changes_it(
    memory: Memory, run_id: int
) -> None:
    approved(memory, waiting(memory, run_id))
    planned = snapshot(memory)
    with saving(memory, snapshot(memory)) as save:
        meanwhile = save.enter(reply(acme(memory)), RunItem(run_id, ItemKind.REPLY, "P-1 a"))

    with pytest.raises(ThreadChangedError), saving(memory, planned) as save:
        assert save.change(DOMAIN) == Change("P-1", f"Draft {meanwhile.draft.id} was queued")
        save.enter(reply(acme(memory)), RunItem(run_id, ItemKind.REPLY, "P-1 b"))

    assert memory.queue() == [meanwhile.draft]


def test_a_business_contacted_since_the_snapshot_takes_no_first_email(
    memory: Memory, run_id: int
) -> None:
    planned = snapshot(memory)
    with memory.transaction():
        memory.add_contact(DOMAIN, "Acme Lending", "Phoned", AT)

    with pytest.raises(ThreadChangedError), saving(memory, planned) as save:
        assert save.change(DOMAIN) == Change(DOMAIN, "Acme Lending was drafted for or contacted")
        save.enter(first_email(), RunItem(run_id, ItemKind.PROSPECT, PROSPECT.id))

    assert memory.queue() == []


def test_a_thread_nothing_changed_on_has_no_change(memory: Memory, run_id: int) -> None:
    edited(memory, waiting(memory, run_id))
    planned = snapshot(memory)

    with saving(memory, planned) as save:
        assert save.change(DOMAIN) is None
        assert save.change("elsewhere.example") is None


# --- Withdrawing a Draft that no longer holds ---------------------------------------------------


def test_a_draft_that_no_longer_holds_is_withdrawn_only_while_it_waits(
    memory: Memory, run_id: int
) -> None:
    before = waiting(memory, run_id)
    planned = snapshot(memory)
    edited(memory, before)

    with saving(memory, planned) as save:
        assert save.withdraw(before, "Suppressed") is True
        assert save.withdraw(before, "Suppressed again") is False

    found = memory.draft(before.id)
    assert found is not None
    assert (found.status, found.withdrawn_reason) == (DraftStatus.WITHDRAWN, "Suppressed")
