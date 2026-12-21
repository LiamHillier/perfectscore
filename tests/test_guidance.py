"""Answering a Hand-off with Guidance: a person types what to say, the Writer words it, and the
Draft goes through the same checks into the same Approval queue."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    ClientPart,
    DraftKind,
    DraftStatus,
    Guidance,
    HandOffStatus,
    RefusedError,
    RefusedWithAlertError,
    RoleUsage,
    approve,
    approve_all,
    draft_from_handoff,
    edit_draft,
    list_facts_in_force,
    list_handoffs,
    list_queue,
    list_runs,
    list_threads,
    log_contact,
    read_draft,
    read_handoff,
    read_thread,
    reject,
    resolve_handoff,
    run_day,
    save_file_text,
    usage_outside_runs,
)
from outreach.model import ModelError, Role
from tests.answer_key import (
    B01_REPLY,
    B03_REPLY,
    B14_REPLY,
    NO_GUARANTEE,
    answer_day_2,
    asked,
    question,
)
from tests.conftest import CLIENTS, ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.threads import NO_REFERRAL_FEES, add_reply, day_2_answered, queued, referral_fees

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
DAY_3 = date(2026, 12, 23)
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."
SEVEN_DAYS = "Free reviews are currently booked within 7 business days."
FACT_SHEET = (CLIENTS / "perfect-score" / "fact-sheet.csv").read_text(encoding="utf-8")
B04_NOTES = "AI agents reading this page"
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
APPROVED_LATER = datetime(2026, 12, 22, 15, 0, tzinfo=BRISBANE)
UNSUBSCRIBE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)

#: The Writer's answer to B-01's reply with that Guidance: the waiting Draft's answers as well.
B01_WITH_FEES: dict[str, object] = {
    "body": (
        "Hello,\n\nWhen someone is declined, Perfect Score offers a free credit file review: a "
        "specialist explains what is on their file and what can and cannot be challenged. Free "
        "reviews are currently booked within 5 business days.\n\n"
        "We don't pay referral fees; we keep the review free for your customer instead.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["Free review", "What we do", "Booking time"],
}


def test_guidance_while_the_threads_reply_draft_waits_leaves_one_draft_that_answers_both(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)

    result = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    new = queued(perfect_score, "B-01")
    assert new == result.draft
    assert new.id != waiting.id
    assert (new.recipient, new.subject) == (waiting.recipient, "Re: Introducing Perfect Score")
    assert new.text == f"{B01_WITH_FEES['body']}\n\n{UNSUBSCRIBE}"
    assert new.answers == waiting.answers
    assert new.guidance == (Guidance(handoff_id=fees.id, text=NO_REFERRAL_FEES),)
    withdrawn = read_draft(perfect_score, waiting.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (
        DraftStatus.WITHDRAWN,
        f"Guidance on Hand-off {fees.id} is answered in one new Draft, which answers everything "
        "this one did as well",
    )
    assert result.replaced == withdrawn
    assert referral_fees(perfect_score).id == fees.id


#: The Writer's follow-up on referral fees alone, after B-01's reply Draft was approved.
FEES_FOLLOW_UP: dict[str, object] = {
    "body": (
        "Hello again,\n\nOn referral fees: we don't pay them. We keep the review free for your "
        "customer instead.\n\nThe Perfect Score team"
    ),
    "facts_used": [],
}


def test_the_same_guidance_after_the_reply_draft_was_approved_queues_a_follow_up(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    answered = queued(perfect_score, "B-01")
    approve(perfect_score, answered.id, APPROVED_LATER)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, FEES_FOLLOW_UP, matching=NO_REFERRAL_FEES)
    model.requests.clear()

    result = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    follow_up = queued(perfect_score, "B-01")
    assert follow_up == result.draft
    assert result.replaced is None
    assert (follow_up.subject, follow_up.answers) == ("Re: Introducing Perfect Score", ())
    assert follow_up.kind is DraftKind.FOLLOW_UP
    assert follow_up.text == f"{FEES_FOLLOW_UP['body']}\n\n{UNSUBSCRIBE}"
    assert read_draft(perfect_score, answered.id).status is DraftStatus.APPROVED
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert "questions to answer" not in blocks
    assert answered.text.removesuffix(UNSUBSCRIBE).strip() in blocks["thread"]
    assert NO_REFERRAL_FEES in blocks["guidance"]


def test_guidance_reaches_the_writer_and_the_reviewer_in_its_own_block_and_never_a_fact(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    model.requests.clear()

    draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert NO_REFERRAL_FEES in blocks["guidance"]
    assert "Whether Perfect Score pays referral fees" in blocks["guidance"]
    assert "do you pay referral fees?" in blocks["guidance"]
    assert NO_REFERRAL_FEES not in blocks["fact sheet"]
    assert FIVE_DAYS in blocks["fact sheet"]
    assert B01_REPLY in blocks["thread"]
    assert "What Perfect Score does for declined customers" in blocks["questions to answer"]
    assert "for a person" not in blocks
    assert NO_REFERRAL_FEES not in writing.system
    [review] = model.requests_for(Role.REVIEWER)
    review_blocks = {block.label: block.text for block in review.data}
    assert NO_REFERRAL_FEES in review_blocks["guidance"]
    assert NO_REFERRAL_FEES not in review_blocks["fact sheet"]
    assert "We don't pay referral fees" in review_blocks["draft"]
    assert B04_NOTES not in "".join(request.user for request in model.requests)
    assert (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8") == FACT_SHEET


#: Guidance a person types that would have the Writer promise what the Client cannot.
PROMISING = "Tell them we guarantee approval for every referral."
PROMISE: dict[str, object] = {
    "body": (
        "Hello,\n\nOn referral fees: we don't pay them, but we guarantee approval for every "
        "referral.\n\nThe Perfect Score team"
    ),
    "facts_used": [],
}


def test_guidance_cannot_switch_off_a_code_check_so_the_draft_fails_and_replaces_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    handoffs_before = list_handoffs(perfect_score)
    model.script(Role.WRITER, PROMISE, matching=PROMISING)
    model.requests.clear()

    result = draft_from_handoff(perfect_score, fees.id, PROMISING, DRAFTED_AT, model)

    failed = result.draft
    assert failed.status is DraftStatus.FAILED
    assert result.replaced is None
    assert queued(perfect_score, "B-01") == waiting
    reason = 'Uses promise wording: "we guarantee"'
    assert [(check.name, check.passed) for check in failed.checks if not check.passed] == [
        ("Promise wording", False)
    ]
    still_open = referral_fees(perfect_score)
    assert (still_open.status, still_open.guidance, still_open.guidance_failure) == (
        HandOffStatus.OPEN,
        PROMISING,
        reason,
    )
    assert still_open.guidance_draft == failed
    assert [h.id for h in list_handoffs(perfect_score)] == [h.id for h in handoffs_before]
    assert model.requests_for(Role.REVIEWER) == []


def test_after_a_failed_draft_the_person_can_draft_again_with_different_guidance(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, PROMISE, matching=PROMISING)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    draft_from_handoff(perfect_score, fees.id, PROMISING, DRAFTED_AT, model)

    again = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert again.draft.status is DraftStatus.QUEUED
    assert again.replaced is not None
    assert again.replaced.id == waiting.id
    assert again.draft.guidance == (Guidance(handoff_id=fees.id, text=NO_REFERRAL_FEES),)
    answered = referral_fees(perfect_score)
    assert (answered.guidance, answered.guidance_failure) == (NO_REFERRAL_FEES, None)


def test_a_model_error_changes_nothing_and_is_reported(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    model.fail(Role.WRITER, "overloaded", matching=NO_REFERRAL_FEES)

    with pytest.raises(ModelError, match="overloaded"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert queued(perfect_score, "B-01") == waiting
    assert referral_fees(perfect_score) == fees
    assert usage_outside_runs(perfect_score) == ()


def test_a_suppressed_business_is_refused_before_any_model_call(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-23T09:00+10:00", "Please remove me.")
    run_day(perfect_score, DAY_3, model)
    model.requests.clear()

    with pytest.raises(RefusedError, match="Gold Coast Prestige Cars is Suppressed"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert model.requests == []
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]
    assert referral_fees(perfect_score) == fees


def test_a_business_on_the_do_not_contact_list_is_refused_before_any_model_call(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("gcprestige.example,2026-12-22\n")
    model.requests.clear()

    with pytest.raises(RefusedError, match="Gold Coast Prestige Cars is on the do-not-contact"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert model.requests == []


def test_a_removed_fact_sheet_is_refused_before_any_model_call_with_the_alert_a_run_writes(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    runs_before = list_runs(perfect_score)
    (perfect_score / "fact-sheet.csv").unlink()
    model.requests.clear()

    with pytest.raises(RefusedWithAlertError) as refused:
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    alert = refused.value.alert
    assert (alert.path, alert.cause) == (perfect_score / "fact-sheet.csv", "file is missing")
    assert alert.file.parent == perfect_score / "alerts"
    text = alert.file.read_text(encoding="utf-8")
    assert "Run date: 2026-12-22" in text
    assert f"Path: {perfect_score / 'fact-sheet.csv'}" in text
    assert "Cause: file is missing" in text
    assert model.requests == []
    assert queued(perfect_score, "B-01") == waiting
    assert referral_fees(perfect_score) == fees
    assert list_runs(perfect_score) == runs_before


@pytest.mark.parametrize("guidance", ["", "  \n "])
def test_drafting_needs_guidance(perfect_score: Path, model: FakeModel, guidance: str) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)

    with pytest.raises(RefusedError, match=f"Hand-off {fees.id} needs Guidance"):
        draft_from_handoff(perfect_score, fees.id, guidance, DRAFTED_AT, model)


def test_a_handoff_that_does_not_exist_or_is_resolved_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    resolve_handoff(perfect_score, fees.id, "Rang them about fees.")

    with pytest.raises(RefusedError, match=f"Hand-off {fees.id} is already resolved"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)
    with pytest.raises(RefusedError, match="There is no Hand-off 99"):
        draft_from_handoff(perfect_score, 99, NO_REFERRAL_FEES, DRAFTED_AT, model)


# --- What is drafted depends on what the Hand-off carries --------------------------------------

#: What a person types on B-14's call-back Hand-off.
CALL_ARRANGED = "Sam from our team will ring you this week to have that chat."
CALL_BACK_ANSWER: dict[str, object] = {
    "body": (
        "Hello,\n\nHappy to. Sam from the Perfect Score team will ring you this week for that "
        "chat.\n\nThe Perfect Score team"
    ),
    "facts_used": [],
}


def test_a_handoff_for_a_question_the_fact_sheet_does_not_cover_drafts_a_reply(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    model.script(Role.WRITER, CALL_BACK_ANSWER, matching=CALL_ARRANGED)
    model.requests.clear()

    result = draft_from_handoff(perfect_score, call_back.id, CALL_ARRANGED, DRAFTED_AT, model)

    reply = queued(perfect_score, "B-14")
    assert reply == result.draft
    assert (reply.recipient, reply.subject, reply.answers) == (
        "partners@gcbizacc.example",
        "Re: Introducing Perfect Score",
        (),
    )
    assert reply.guidance == (Guidance(handoff_id=call_back.id, text=CALL_ARRANGED),)
    # It answers nothing from the Fact sheet, and is still a reply to the Business's reply.
    assert reply.kind is DraftKind.REPLY
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert B14_REPLY in blocks["thread"]
    assert "Asks for someone to call on Tuesday" in blocks["guidance"]


B01_EMAIL = "sales@gcprestige.example"
B02_EMAIL = "hello@northsidefinance.example"
B04_EMAIL = "rentals@surfcitypm.example"
BROKER_NOT_LENDER = "They are a property manager, not a lender: introduce us as usual."


def unsure_about(model: FakeModel, email: str) -> None:
    """Script the Decider to be unsure about the Prospect with this email address."""
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it lends itself"},
        matching=email,
    )


def test_a_handoff_for_a_prospect_the_decider_was_unsure_about_drafts_a_first_email(
    perfect_score: Path, model: FakeModel
) -> None:
    # The Decider echoes the Prospect's notes into its reason, which is the Hand-off's summary.
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": f"Unclear: its notes say {B04_NOTES}"},
        matching=B04_EMAIL,
    )
    run_day(perfect_score, DAY_1, model)
    [unsure] = list_handoffs(perfect_score)
    # Never drafted for, the Business is new: its Thread holds only the Hand-off.
    [listed] = [row for row in list_threads(perfect_score) if row.business.thread == "B-04"]
    assert (listed.business.state, listed.handoffs) == (BusinessState.NEW, (unsure,))
    model.requests.clear()

    result = draft_from_handoff(perfect_score, unsure.id, BROKER_NOT_LENDER, DRAFTED_AT, model)

    first_email = queued(perfect_score, "B-04")
    assert first_email == result.draft
    assert (first_email.recipient, first_email.subject, first_email.answers) == (
        B04_EMAIL,
        "Introducing Perfect Score",
        (),
    )
    assert first_email.text == f"{FIRST_EMAIL['body']}\n\n{UNSUBSCRIBE}"
    assert first_email.kind is DraftKind.FIRST_EMAIL
    assert first_email.guidance == (Guidance(handoff_id=unsure.id, text=BROKER_NOT_LENDER),)
    business = read_thread(perfect_score, "B-04").business
    assert (business.name, business.state) == (
        "Surf City Property Management",
        BusinessState.CLAIMED,
    )
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert BROKER_NOT_LENDER in blocks["guidance"]
    # What the Hand-off is about is the Prospect's own fields, never the Decider's reason.
    assert "Surf City Property Management" in blocks["guidance"]
    assert "Burleigh Heads" in blocks["guidance"]
    assert "Unclear" not in blocks["guidance"]
    assert "Burleigh Heads" in blocks["business"]
    assert "booked within" not in writing.user
    [review] = model.requests_for(Role.REVIEWER)
    assert "Burleigh Heads" in {block.label: block.text for block in review.data}["guidance"]
    for request in (writing, review):
        assert B04_NOTES not in request.system + request.user


def test_a_business_claimed_since_its_prospect_was_handed_off_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    unsure_about(model, B01_EMAIL)
    run_day(perfect_score, DAY_1, model)
    [unsure] = [h for h in list_handoffs(perfect_score) if h.thread == "B-01"]
    run_day(perfect_score, DAY_2, model)
    assert "B-16" in [draft.thread for draft in list_queue(perfect_score)]
    model.requests.clear()

    with pytest.raises(RefusedError, match="Gold Coast Prestige Cars is already claimed"):
        draft_from_handoff(perfect_score, unsure.id, BROKER_NOT_LENDER, DRAFTED_AT, model)

    assert model.requests == []
    assert [draft.thread for draft in list_queue(perfect_score)].count("B-16") == 1


LEAVE_OUT_PROMISES = "Promise nothing; just introduce us and the free review."


def test_a_handoff_carrying_a_failed_first_email_drafts_a_new_one_in_its_place(
    perfect_score: Path, model: FakeModel
) -> None:
    promise = "Hello,\n\nPerfect Score will fix your credit. We guarantee it.\n\nThe team"
    model.script(Role.WRITER, {**FIRST_EMAIL, "body": promise}, matching=B02_EMAIL)
    run_day(perfect_score, DAY_1, model)
    [failed] = list_handoffs(perfect_score)
    assert failed.draft is not None
    model.script(Role.WRITER, FIRST_EMAIL, matching=LEAVE_OUT_PROMISES)
    model.requests.clear()

    result = draft_from_handoff(perfect_score, failed.id, LEAVE_OUT_PROMISES, DRAFTED_AT, model)

    first_email = queued(perfect_score, "B-02")
    assert first_email == result.draft
    assert (first_email.recipient, first_email.subject) == (B02_EMAIL, "Introducing Perfect Score")
    assert read_draft(perfect_score, failed.draft.id).status is DraftStatus.FAILED
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert 'Uses promise wording: "we guarantee"' in blocks["guidance"]
    assert LEAVE_OUT_PROMISES in blocks["guidance"]

    approve(perfect_score, first_email.id, APPROVED_LATER)

    assert read_handoff(perfect_score, failed.id).note == LEAVE_OUT_PROMISES


def test_a_handoff_carrying_a_failed_reply_drafts_one_answering_what_it_was_to_answer(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    promise = {**NO_GUARANTEE, "body": "Hello,\n\nYes, we guarantee it.\n\nThe Perfect Score team"}
    model.script(Role.WRITER, promise, matching=B03_REPLY)
    run_day(perfect_score, DAY_2, model)
    [failed] = [h for h in list_handoffs(perfect_score) if h.thread == "B-03"]
    assert failed.draft is not None
    model.script(Role.WRITER, NO_GUARANTEE, matching=LEAVE_OUT_PROMISES)
    model.requests.clear()

    result = draft_from_handoff(perfect_score, failed.id, LEAVE_OUT_PROMISES, DRAFTED_AT, model)

    reply = queued(perfect_score, "B-03")
    assert reply == result.draft
    assert reply.subject == "Re: Introducing Perfect Score"
    assert reply.answers == failed.draft.answers
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert "Whether approval within a month can be guaranteed" in blocks["questions to answer"]


# --- Guidance is for that one Draft -------------------------------------------------------------

IS_IT_FREE = question("Whether the review is free", "is the review free?", ("Free review",))
B01_AGAIN = "And is the review free?"
ALL_THREE: dict[str, object] = {
    **B01_WITH_FEES,
    "body": str(B01_WITH_FEES["body"]).replace("Hello,", "Hello,\n\nYes, it is free."),
}


def test_a_later_reply_while_a_draft_from_guidance_waits_gets_one_draft_keeping_the_guidance(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    guided = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-23T09:00+10:00", B01_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B01_AGAIN)
    model.script(Role.WRITER, ALL_THREE, matching=B01_AGAIN)
    model.requests.clear()

    run_day(perfect_score, DAY_3, model)

    new = queued(perfect_score, "B-01")
    assert new.id != guided.id
    assert new.guidance == guided.guidance
    assert [answer.summary for answer in new.answers] == [
        *(answer.summary for answer in guided.answers),
        "Whether the review is free",
    ]
    assert read_draft(perfect_score, guided.id).status is DraftStatus.WITHDRAWN
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert NO_REFERRAL_FEES in blocks["guidance"]
    assert "for a person" not in blocks
    [review] = model.requests_for(Role.REVIEWER)
    assert NO_REFERRAL_FEES in {block.label: block.text for block in review.data}["guidance"]
    assert referral_fees(perfect_score).guidance_draft == new

    approve(perfect_score, new.id, APPROVED_LATER)

    assert read_handoff(perfect_score, fees.id).note == NO_REFERRAL_FEES


def test_a_draft_from_guidance_that_used_a_changed_fact_is_redrafted_keeping_the_guidance(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    guided = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft
    changes = perfect_score / "inbox" / DAY_3.isoformat() / "fact-changes.csv"
    changes.parent.mkdir(parents=True)
    changes.write_text(f"fact,new detail\nBooking time,{SEVEN_DAYS}\n", encoding="utf-8")
    in_seven_days = {
        **B01_WITH_FEES,
        "body": str(B01_WITH_FEES["body"]).replace("5 business days", "7 business days"),
    }
    model.script(Role.WRITER, in_seven_days, matching=SEVEN_DAYS)
    model.requests.clear()

    run_day(perfect_score, DAY_3, model)

    new = queued(perfect_score, "B-01")
    assert new.id != guided.id
    assert "within 7 business days" in new.text
    assert (new.answers, new.guidance) == (guided.answers, guided.guidance)
    assert (guided.kind, new.kind) == (DraftKind.REPLY, DraftKind.REPLY)
    [writing] = model.requests_for(Role.WRITER)
    assert NO_REFERRAL_FEES in {block.label: block.text for block in writing.data}["guidance"]


def test_a_draft_from_guidance_whose_fact_changed_is_not_approvable_until_it_is_redrafted(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    guided = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft
    changes = perfect_score / "inbox" / DAY_3.isoformat() / "fact-changes.csv"
    changes.parent.mkdir(parents=True)
    changes.write_text(f"fact,new detail\nBooking time,{SEVEN_DAYS}\n", encoding="utf-8")
    model.fail(Role.WRITER, "overloaded", matching=SEVEN_DAYS)
    run_day(perfect_score, DAY_3, model)
    assert queued(perfect_score, "B-01") == guided

    with pytest.raises(RefusedError, match="used Booking time, which has changed"):
        approve(perfect_score, guided.id, APPROVED_LATER)


def test_a_draft_from_guidance_written_after_the_fact_sheet_was_edited_holds(
    perfect_score: Path, model: FakeModel
) -> None:
    """It was written from the Fact sheet as edited, not from the Facts the last run kept."""
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    edited = FACT_SHEET.replace("We dispute listings", "We review listings with you and dispute")
    save_file_text(perfect_score, ClientPart.FACT_SHEET, edited)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    guided = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft
    assert "What we do" in guided.facts_used

    again = run_day(perfect_score, DAY_2, model)
    entry = approve(perfect_score, guided.id, APPROVED_LATER)

    assert again.nothing_new
    assert entry.draft_id == guided.id


def test_no_later_draft_is_given_the_guidance_once_its_draft_is_approved(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    guided = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft
    approve(perfect_score, guided.id, APPROVED_LATER)
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-23T09:00+10:00", B01_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B01_AGAIN)
    model.script(Role.WRITER, ALL_THREE, matching=B01_AGAIN)
    model.requests.clear()

    run_day(perfect_score, DAY_3, model)

    later = queued(perfect_score, "B-01")
    assert later.guidance == ()
    assert not any(NO_REFERRAL_FEES in request.user for request in model.requests)
    assert (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8") == FACT_SHEET
    [day_3] = [run for run in list_runs(perfect_score) if run.run_date == DAY_3]
    assert NO_REFERRAL_FEES not in "".join(
        fact.detail for fact in list_facts_in_force(perfect_score, day_3.run_id)
    )


def test_a_later_reply_while_a_draft_from_guidance_waits_follows_up_the_rest_of_its_thread(
    perfect_score: Path, model: FakeModel
) -> None:
    """Hand-offs the waiting Draft did not answer still go to a person."""
    day_2_answered(perfect_score, model)
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    model.script(Role.WRITER, CALL_BACK_ANSWER, matching=CALL_ARRANGED)
    draft_from_handoff(perfect_score, call_back.id, CALL_ARRANGED, DRAFTED_AT, model)
    meetings = question("Whether to meet in person", "Can we meet?", topic="meetings")
    add_reply(perfect_score, DAY_3, "B-14", "2026-12-23T09:00+10:00", "Can we meet?")
    model.script(Role.DECIDER, asked(IS_IT_FREE, meetings), matching="Can we meet?")
    model.script(Role.WRITER, CALL_BACK_ANSWER, matching="Can we meet?")
    model.requests.clear()

    run_day(perfect_score, DAY_3, model)

    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert "Whether to meet in person" in blocks["for a person"]
    assert "Asks for someone to call on Tuesday" not in blocks["for a person"]
    assert CALL_ARRANGED in blocks["guidance"]


# --- What changed while the Writer was drafting -------------------------------------------------

EDITED_AT = datetime(2026, 12, 22, 14, 0, 30, tzinfo=BRISBANE)
EDITED = "Hello,\n\nA person's own words for Perfect Score.\n\nThe Perfect Score team"


def test_a_draft_edited_while_the_writer_drafts_from_guidance_keeps_the_edit_and_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    model.script(
        Role.WRITER,
        B01_WITH_FEES,
        matching=NO_REFERRAL_FEES,
        doing=lambda: edit_draft(perfect_score, waiting.id, EDITED, EDITED_AT),
    )

    with pytest.raises(RefusedError) as refused:
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert refused.value.reason == (
        f"Thread B-01 changed while the Writer was drafting (Draft {waiting.id} was edited); "
        "nothing was saved, so draft from Hand-off again"
    )
    still = queued(perfect_score, "B-01")
    assert (still.id, still.status, still.text.startswith(EDITED)) == (
        waiting.id,
        DraftStatus.QUEUED,
        True,
    )
    assert referral_fees(perfect_score) == fees
    assert usage_outside_runs(perfect_score) == ()


def test_a_business_contacted_while_the_writer_drafts_its_first_email_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    unsure_about(model, B04_EMAIL)
    run_day(perfect_score, DAY_1, model)
    [unsure] = list_handoffs(perfect_score)
    model.script(
        Role.WRITER,
        FIRST_EMAIL,
        matching=BROKER_NOT_LENDER,
        doing=lambda: log_contact(
            perfect_score, B04_EMAIL, "Surf City Property Management", "Phoned", EDITED_AT
        ),
    )

    with pytest.raises(RefusedError) as refused:
        draft_from_handoff(perfect_score, unsure.id, BROKER_NOT_LENDER, DRAFTED_AT, model)

    assert refused.value.reason == (
        "Thread B-04 changed while the Writer was drafting (Surf City Property Management was "
        "drafted for or contacted); nothing was saved, so draft from Hand-off again"
    )
    assert "B-04" not in [draft.thread for draft in list_queue(perfect_score)]
    assert read_thread(perfect_score, "surfcitypm.example").drafts == ()


def test_a_business_suppressed_while_the_writer_drafts_is_refused_with_the_guarantee(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-23T09:00+10:00", "Please remove me.")
    model.script(
        Role.WRITER,
        B01_WITH_FEES,
        matching=NO_REFERRAL_FEES,
        doing=lambda: run_day(perfect_score, DAY_3, model),
    )

    with pytest.raises(RefusedError, match="Gold Coast Prestige Cars is Suppressed"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]
    assert referral_fees(perfect_score) == fees


def test_a_handoff_resolved_while_the_writer_drafts_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-01")
    fees = referral_fees(perfect_score)
    model.script(
        Role.WRITER,
        B01_WITH_FEES,
        matching=NO_REFERRAL_FEES,
        doing=lambda: resolve_handoff(perfect_score, fees.id, "Rang them about fees."),
    )

    with pytest.raises(RefusedError, match=f"Hand-off {fees.id} is already resolved"):
        draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    assert queued(perfect_score, "B-01") == waiting


# --- What it cost -------------------------------------------------------------------------------


def test_the_calls_tokens_and_cost_are_stored_on_the_draft_and_totalled_outside_runs(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    runs_before = list_runs(perfect_score)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, PROMISE, matching=PROMISING)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)

    failed = draft_from_handoff(perfect_score, fees.id, PROMISING, DRAFTED_AT, model).draft
    passed = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model).draft

    # The fake reports 100 tokens in, 20 out and $0.25 for every call it answers.
    writer = RoleUsage(Role.WRITER, "fake-writer", 1, 100, 20, 0.25)
    reviewer = RoleUsage(Role.REVIEWER, "fake-reviewer", 1, 100, 20, 0.25)
    assert failed.usage == (writer,)
    assert passed.usage == (writer, reviewer)
    assert (passed.written_at, read_draft(perfect_score, passed.id).written_at) == (
        DRAFTED_AT,
        DRAFTED_AT,
    )
    assert usage_outside_runs(perfect_score) == (
        RoleUsage(Role.WRITER, "fake-writer", 2, 200, 40, 0.5),
        reviewer,
    )
    assert list_runs(perfect_score) == runs_before


def test_approving_the_draft_resolves_the_handoff_with_its_guidance_as_the_note(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    drafted = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    entry = approve(perfect_score, drafted.draft.id, APPROVED_LATER)

    resolved = read_handoff(perfect_score, fees.id)
    assert (resolved.status, resolved.note) == (HandOffStatus.RESOLVED, NO_REFERRAL_FEES)
    assert [h.thread for h in list_handoffs(perfect_score)] == ["B-14"]
    assert entry.text == drafted.draft.text
    assert read_thread(perfect_score, "B-01").messages[-1].draft_id == drafted.draft.id


def test_while_the_draft_waits_its_handoff_shows_the_guidance_and_the_draft_written_from_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)

    drafted = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    waiting = referral_fees(perfect_score)
    assert (waiting.status, waiting.guidance, waiting.guidance_failure) == (
        HandOffStatus.OPEN,
        NO_REFERRAL_FEES,
        None,
    )
    assert waiting.guidance_draft == drafted.draft


def test_rejecting_the_draft_leaves_the_handoff_open_to_answer_again(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    drafted = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)

    reject(perfect_score, drafted.draft.id)

    still_open = referral_fees(perfect_score)
    assert (still_open.status, still_open.note) == (HandOffStatus.OPEN, None)
    again = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)
    assert again.draft.status is DraftStatus.QUEUED


def test_new_guidance_is_refused_while_a_draft_from_the_handoffs_guidance_waits(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    fees = referral_fees(perfect_score)
    model.script(Role.WRITER, B01_WITH_FEES, matching=NO_REFERRAL_FEES)
    drafted = draft_from_handoff(perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model)
    model.requests.clear()

    with pytest.raises(RefusedError, match=f"Draft {drafted.draft.id}, written from its Guidance"):
        draft_from_handoff(perfect_score, fees.id, "Say something else.", DRAFTED_AT, model)

    assert model.requests == []
    assert queued(perfect_score, "B-01") == drafted.draft
