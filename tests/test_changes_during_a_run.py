"""A person acts while a run is asking the models: the run never overwrites what they did.

Inside the transaction that saves the run, it checks again what it planned against. An item whose
Thread changed meanwhile (its waiting Draft approved, rejected, edited or withdrawn, or a new Draft
queued on it) is deferred with the reason, so the next run of the date takes it up afresh.
"""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    DraftStatus,
    ItemKind,
    Outcome,
    RunStatus,
    approve,
    draft_from_handoff,
    edit_draft,
    list_outbox,
    list_queue,
    log_contact,
    read_draft,
    run_day,
)
from outreach.model import Role
from tests.answer_key import asked, question
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.threads import (
    DAY_1,
    NO_REFERRAL_FEES,
    add_reply,
    day_2_answered,
    queued,
    referral_fees,
)

DAY_3 = date(2026, 12, 23)
BRISBANE = timezone(timedelta(hours=10))
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
APPROVED_LATER = datetime(2026, 12, 22, 15, 0, tzinfo=BRISBANE)
EDITED_AT = datetime(2026, 12, 23, 9, 30, tzinfo=BRISBANE)
IS_IT_FREE = question("Whether the review is free", "is the review free?", ("Free review",))
B01_AGAIN = "And is the review free?"
B01_AGAIN_ID = "B-01 2026-12-23T09:00+10:00"
YES_FREE: dict[str, object] = {
    "body": "Hello,\n\nYes, the review is free.\n\nThe Perfect Score team",
    "facts_used": ["Free review"],
}
FEES_FOLLOW_UP: dict[str, object] = {
    "body": "Hello again,\n\nWe don't pay referral fees.\n\nThe Perfect Score team",
    "facts_used": [],
}


def a_later_reply_on_b01(client_folder: Path, model: FakeModel) -> None:
    """Day 3 brings another reply on B-01, asking a question the Fact sheet answers."""
    add_reply(client_folder, DAY_3, "B-01", "2026-12-23T09:00+10:00", B01_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B01_AGAIN)


def b01_reply_decision(client_folder: Path, day: date, model: FakeModel) -> tuple[RunStatus, str]:
    """Run the day, and return its status and the outcome of B-01's reply with its reason."""
    result = run_day(client_folder, day, model)
    [decision] = [
        d for d in result.decisions if (d.item_kind, d.item_id) == (ItemKind.REPLY, B01_AGAIN_ID)
    ]
    return result.status, f"{decision.outcome}: {decision.reason}"


def test_a_draft_approved_while_the_run_drafts_its_replacement_is_left_approved(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    a_later_reply_on_b01(perfect_score, model)
    model.script(
        Role.WRITER,
        YES_FREE,
        matching=B01_AGAIN,
        doing=lambda: approve(perfect_score, waiting.id, APPROVED_LATER),
    )

    status, b01 = b01_reply_decision(perfect_score, DAY_3, model)

    assert status is RunStatus.COMPLETED_WITH_DEFERRED
    assert b01 == (
        f"{Outcome.DEFERRED}: Thread B-01 changed during the run (Draft {waiting.id} was "
        "approved), so nothing was saved for it; the next run of 2026-12-23 takes it up"
    )
    assert read_draft(perfect_score, waiting.id).status is DraftStatus.APPROVED
    assert [entry.draft_id for entry in list_outbox(perfect_score)][-1] == waiting.id
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]

    # The next run of the date reads the reply afresh: a follow-up to the approved email.
    model.script(Role.WRITER, YES_FREE, matching=B01_AGAIN)
    status, b01 = b01_reply_decision(perfect_score, DAY_3, model)

    assert status is RunStatus.COMPLETED
    follow_up = queued(perfect_score, "B-01")
    assert [answer.summary for answer in follow_up.answers] == ["Whether the review is free"]


def test_a_draft_queued_from_guidance_while_the_run_drafts_leaves_one_draft_waiting(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    approve(perfect_score, queued(perfect_score, "B-01").id, APPROVED_LATER)
    fees = referral_fees(perfect_score)
    a_later_reply_on_b01(perfect_score, model)
    model.script(Role.WRITER, FEES_FOLLOW_UP, matching=NO_REFERRAL_FEES)
    guided: list[int] = []
    model.script(
        Role.WRITER,
        YES_FREE,
        matching=B01_AGAIN,
        doing=lambda: guided.append(
            draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft.id
        ),
    )

    status, b01 = b01_reply_decision(perfect_score, DAY_3, model)

    assert status is RunStatus.COMPLETED_WITH_DEFERRED
    assert b01 == (
        f"{Outcome.DEFERRED}: Thread B-01 changed during the run (Draft {guided[0]} was "
        "queued), so nothing was saved for it; the next run of 2026-12-23 takes it up"
    )
    assert [draft.id for draft in list_queue(perfect_score) if draft.thread == "B-01"] == guided

    # The next run of the date answers the reply in one Draft, keeping the Guidance.
    model.script(Role.WRITER, YES_FREE, matching=B01_AGAIN)
    status, b01 = b01_reply_decision(perfect_score, DAY_3, model)

    assert status is RunStatus.COMPLETED
    [new] = [draft for draft in list_queue(perfect_score) if draft.thread == "B-01"]
    assert new.id != guided[0]
    assert new.guidance == read_draft(perfect_score, guided[0]).guidance
    assert read_draft(perfect_score, guided[0]).status is DraftStatus.WITHDRAWN


def test_a_draft_edited_while_the_run_drafts_its_replacement_keeps_the_edit(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    edited = "Hello,\n\nA person's own words for Perfect Score.\n\nThe Perfect Score team"
    a_later_reply_on_b01(perfect_score, model)
    model.script(
        Role.WRITER,
        YES_FREE,
        matching=B01_AGAIN,
        doing=lambda: edit_draft(perfect_score, waiting.id, edited, EDITED_AT),
    )

    status, b01 = b01_reply_decision(perfect_score, DAY_3, model)

    assert status is RunStatus.COMPLETED_WITH_DEFERRED
    assert f"(Draft {waiting.id} was edited)" in b01
    still = read_draft(perfect_score, waiting.id)
    assert (still.status, still.text.startswith(edited)) == (DraftStatus.QUEUED, True)


def test_a_business_contacted_while_the_run_drafts_its_first_email_is_deferred(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.WRITER,
        FIRST_EMAIL,
        matching="sales@gcprestige.example",
        doing=lambda: log_contact(
            perfect_score, "gcprestige.example", "Gold Coast Prestige Cars", "Phoned", EDITED_AT
        ),
    )

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.COMPLETED_WITH_DEFERRED
    [b01] = [d for d in result.decisions if d.item_id == "B-01"]
    assert (b01.outcome, b01.reason) == (
        Outcome.DEFERRED,
        "Gold Coast Prestige Cars was drafted for or contacted during the run (Thread "
        "gcprestige.example), so nothing was saved for it; the next run of 2026-12-21 takes it up",
    )
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]
    assert len(list_queue(perfect_score)) == 5

    again = run_day(perfect_score, DAY_1, model)

    [b01] = again.decisions
    assert (b01.outcome, b01.rule) == (Outcome.SKIP, "One contact per Business")
