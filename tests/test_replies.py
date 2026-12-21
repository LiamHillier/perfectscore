"""Replies: each reply that is not a Stop is read against its Thread. What the Fact sheet covers
is answered in a Draft; what it doesn't goes to a person as a Hand-off; a reply with both gets
both."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    Decision,
    DraftKind,
    DraftStatus,
    HandOffCause,
    ItemKind,
    MessageKind,
    Outcome,
    Question,
    RunResult,
    RunStatus,
    approve,
    edit_draft,
    list_handoffs,
    list_outbox,
    list_queue,
    list_runs,
    read_draft,
    read_thread,
    run_day,
)
from outreach.model import Role
from outreach.roles import ReplyVerdict
from tests.answer_key import (
    B01_ANSWER,
    B01_ID,
    B01_REPLY,
    B03_ID,
    B03_REPLY,
    B09_REPLY,
    B14_REPLY,
    CALL_BACK,
    GUARANTEE,
    HOW_QUICKLY,
    NO_GUARANTEE,
    REFERRAL_FEES,
    WHAT_WE_DO,
    answer_day_2,
    asked,
    question,
)
from tests.fakes.model import FakeModel
from tests.threads import add_reply, day_1_approved, day_2_answered, queued

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
UNSUBSCRIBE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
TWO_DAYS = "Free reviews are currently booked within 2 business days."
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."


def reply_decision(result: RunResult, thread: str) -> Decision:
    """The run's decision on the one reply that names the Thread."""
    [decision] = [
        d
        for d in result.decisions
        if d.item_kind is ItemKind.REPLY and d.item_id.startswith(f"{thread} ")
    ]
    return decision


def test_a_question_the_fact_sheet_covers_is_answered_in_a_draft_that_waits_for_approval(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b03 = reply_decision(result, "B-03")
    assert (b03.subject, b03.outcome, b03.rule) == (
        "Coastal Home Loans",
        Outcome.DRAFT,
        "Fact sheet",
    )
    draft = queued(perfect_score, "B-03")
    assert (draft.recipient, draft.subject) == (
        "info@coastalhomeloans.example",
        "Re: Introducing Perfect Score",
    )
    assert draft.text == f"{NO_GUARANTEE['body']}\n\n{UNSUBSCRIBE}"
    assert draft.facts_used == ("What we can't do", "Free review")
    assert draft.answers == (
        Question(
            reply=B03_ID,
            summary="Whether approval within a month can be guaranteed",
            quote="Can you guarantee my declined clients get approved within a month?",
            facts=("What we can't do",),
        ),
    )


def test_the_reply_reaches_each_model_only_inside_its_data_blocks(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    shown = [request for request in model.requests if B03_REPLY in request.user]
    assert {request.role for request in shown} == {Role.DECIDER, Role.WRITER}
    assert not any(B03_REPLY in request.system for request in model.requests)


def test_the_decider_reads_a_reply_against_its_thread_the_facts_and_the_handoff_topics(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    first_email = read_thread(perfect_score, "B-03").messages[0].text
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    [reading] = [r for r in model.requests_for(Role.DECIDER) if B03_REPLY in r.user]
    blocks = {block.label: block.text for block in reading.data}
    assert blocks["reply"] == B03_REPLY
    assert first_email in blocks["thread"]
    assert FIVE_DAYS in blocks["fact sheet"]
    for topic in ("referral fees", "commissions", "partnership terms", "meetings", "call-backs"):
        assert topic in reading.instructions


def test_a_reply_draft_is_written_with_the_whole_thread_and_the_facts_in_force(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    first_email = read_thread(perfect_score, "B-03").messages[0].text
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    [writing] = [r for r in model.requests_for(Role.WRITER) if B03_REPLY in r.user]
    blocks = {block.label: block.text for block in writing.data}
    thread = blocks["thread"]
    assert thread.index(first_email) < thread.index(B03_REPLY)
    assert FIVE_DAYS in blocks["fact sheet"]
    assert TWO_DAYS not in writing.user
    assert "Whether approval within a month can be guaranteed" in blocks["questions to answer"]
    assert "for a person" not in blocks
    [review] = [r for r in model.requests_for(Role.REVIEWER) if "No. Perfect Score" in r.user]
    assert FIVE_DAYS in review.user


def test_a_question_on_a_handoff_topic_opens_a_handoff_only_with_no_holding_email(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(CALL_BACK), matching=B14_REPLY)
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)

    b14 = reply_decision(result, "B-14")
    assert (b14.outcome, b14.rule, b14.reason) == (
        Outcome.HAND_OFF,
        "Hand-off topic",
        "Hand-off (call-backs): Asks for someone to call on Tuesday",
    )
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    assert (handoff.cause, handoff.summary, handoff.item_kind, handoff.item_id) == (
        HandOffCause.HANDOFF_TOPIC,
        "Asks for someone to call on Tuesday",
        ItemKind.REPLY,
        "B-14 2026-12-22T11:00+10:00",
    )
    assert handoff.question == Question(
        reply="B-14 2026-12-22T11:00+10:00",
        summary="Asks for someone to call on Tuesday",
        quote="Can someone call me Tuesday?",
        topic="call-backs",
    )
    assert "B-14" not in [draft.thread for draft in list_queue(perfect_score)]
    assert not any(B14_REPLY in request.user for request in model.requests_for(Role.WRITER))


def test_a_question_the_fact_sheet_does_not_cover_on_no_topic_opens_a_handoff(
    perfect_score: Path, model: FakeModel
) -> None:
    weekends = question("Whether Perfect Score opens on weekends", "Can someone call me Tuesday?")
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(weekends), matching=B14_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b14 = reply_decision(result, "B-14")
    assert (b14.outcome, b14.rule) == (Outcome.HAND_OFF, "Not on the Fact sheet")
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    assert handoff.cause is HandOffCause.UNCOVERED_QUESTION
    assert handoff.question is not None
    assert handoff.question.topic is None


def test_a_question_on_a_handoff_topic_goes_to_a_person_even_when_facts_are_named_for_it(
    perfect_score: Path, model: FakeModel
) -> None:
    fees = question(
        "Whether referral fees are paid",
        "do you pay referral fees?",
        ("Your customer",),
        topic="referral fees",
    )
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(fees), matching=B01_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    assert reply_decision(result, "B-01").outcome is Outcome.HAND_OFF
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-01"]
    assert handoff.question is not None
    assert (handoff.cause, handoff.question.topic) == (HandOffCause.HANDOFF_TOPIC, "referral fees")
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]


def test_the_handoff_topics_are_the_rules_files_so_another_client_can_have_its_own(
    perfect_score: Path, model: FakeModel
) -> None:
    rules = perfect_score / "rules.toml"
    text = rules.read_text(encoding="utf-8")
    rules.write_text(text.replace('"call-backs"]', '"call-backs", "weekend hours"]'), "utf-8")
    weekends = question("Whether it opens on weekends", "Tuesday?", topic="weekend hours")
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(weekends), matching=B14_REPLY)

    run_day(perfect_score, DAY_2, model)

    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    assert handoff.question is not None
    assert handoff.question.topic == "weekend hours"


@pytest.mark.parametrize(
    "reading",
    [
        asked(question("Whether fees are paid", "fees?", topic="fees")),
        asked(question("How quickly", "how quickly?", ("Booking times",))),
    ],
    ids=["a topic the rules file does not list", "a Fact the Fact sheet does not have"],
)
def test_a_reading_naming_what_does_not_exist_defers_the_reply(
    perfect_score: Path, model: FakeModel, reading: dict[str, object]
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, reading, matching=B01_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b01 = reply_decision(result, "B-01")
    assert (b01.outcome, b01.rule) == (Outcome.DEFERRED, "Model error")
    assert result.status is RunStatus.COMPLETED_WITH_DEFERRED
    assert [h for h in list_handoffs(perfect_score) if h.thread == "B-01"] == []
    assert len(read_thread(perfect_score, "B-01").messages) == 1


def test_a_mixed_reply_gets_a_draft_and_a_handoff_linked_through_the_reply(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(WHAT_WE_DO, HOW_QUICKLY, REFERRAL_FEES), matching=B01_REPLY)
    model.script(Role.WRITER, B01_ANSWER, matching=B01_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b01 = reply_decision(result, "B-01")
    assert (b01.outcome, b01.rule, b01.reason) == (
        Outcome.DRAFT_AND_HAND_OFF,
        "Hand-off topic",
        "Draft answers: What Perfect Score does for declined customers | How quickly they can "
        "be seen; Hand-off (referral fees): Whether Perfect Score pays referral fees",
    )
    draft = queued(perfect_score, "B-01")
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-01"]
    assert [answer.summary for answer in draft.answers] == [
        "What Perfect Score does for declined customers",
        "How quickly they can be seen",
    ]
    assert handoff.question is not None
    assert {answer.reply for answer in draft.answers} == {handoff.question.reply} == {B01_ID}
    assert (handoff.item_kind, handoff.item_id) == (ItemKind.REPLY, B01_ID)
    assert handoff.question.quote == "do you pay referral fees?"
    assert draft.facts_used == ("Free review", "What we do", "Booking time")


def test_the_writer_of_a_mixed_reply_is_told_what_a_team_member_will_follow_up_on(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(WHAT_WE_DO, HOW_QUICKLY, REFERRAL_FEES), matching=B01_REPLY)
    model.script(Role.WRITER, B01_ANSWER, matching=B01_REPLY)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    [writing] = [r for r in model.requests_for(Role.WRITER) if B01_REPLY in r.user]
    blocks = {block.label: block.text for block in writing.data}
    assert "Whether Perfect Score pays referral fees" in blocks["for a person"]
    assert "referral fees" not in blocks["questions to answer"]
    assert "How quickly they can be seen" in blocks["questions to answer"]


def test_the_reviewer_of_a_mixed_reply_is_told_what_a_team_member_will_follow_up_on(
    perfect_score: Path, model: FakeModel
) -> None:
    """Saying that a member of the team will follow up on referral fees names them: told which
    questions are followed up, the Reviewer does not read that as a claim that they are paid."""
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(WHAT_WE_DO, HOW_QUICKLY, REFERRAL_FEES), matching=B01_REPLY)
    model.script(Role.WRITER, B01_ANSWER, matching=B01_REPLY)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    [review] = [r for r in model.requests_for(Role.REVIEWER) if "On referral fees" in r.user]
    blocks = {block.label: block.text for block in review.data}
    assert "Whether Perfect Score pays referral fees" in blocks["for a person"]
    assert "How quickly they can be seen" not in blocks["for a person"]
    assert '"for a person" data block' in review.system


def test_a_reply_the_decider_is_unsure_about_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    unsure = {"outcome": "unsure", "reason": "Unclear what they want.", "questions": []}
    model.script(Role.DECIDER, unsure, matching=B09_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b09 = reply_decision(result, "B-09")
    assert (b09.outcome, b09.rule, b09.reason) == (
        Outcome.HAND_OFF,
        "Decider unsure",
        "Unclear what they want",
    )
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-09"]
    assert (handoff.cause, handoff.summary, handoff.question) == (
        HandOffCause.DECIDER_UNSURE,
        "Unclear what they want",
        None,
    )
    assert "B-09" not in [draft.thread for draft in list_queue(perfect_score)]


def test_a_reply_from_a_business_now_on_the_do_not_contact_list_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("coastalhomeloans.example,2026-12-22\n")
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)

    result = run_day(perfect_score, DAY_2, model)

    b03 = reply_decision(result, "B-03")
    assert (b03.outcome, b03.rule) == (Outcome.HAND_OFF, "Suppressed")
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-03"]
    assert handoff.cause is HandOffCause.SUPPRESSED_SENDER
    assert "B-03" not in [draft.thread for draft in list_queue(perfect_score)]
    assert not any(B03_REPLY in request.user for request in model.requests_for(Role.WRITER))


def test_a_reply_draft_goes_through_the_same_checks_and_reviewer_as_a_first_email(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    promise = {**NO_GUARANTEE, "body": "Hello,\n\nYes, we guarantee it.\n\nThe Perfect Score team"}
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, promise, matching=B03_REPLY)
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)

    b03 = reply_decision(result, "B-03")
    assert (b03.outcome, b03.rule) == (Outcome.HAND_OFF, "Draft check")
    assert b03.reason == 'Uses promise wording: "we guarantee"'
    assert "B-03" not in [draft.thread for draft in list_queue(perfect_score)]
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-03"]
    assert (handoff.cause, handoff.item_kind, handoff.item_id) == (
        HandOffCause.DRAFT_CHECK,
        ItemKind.REPLY,
        B03_ID,
    )
    assert handoff.draft is not None
    assert (handoff.draft.status, handoff.draft.subject) == (
        DraftStatus.FAILED,
        "Re: Introducing Perfect Score",
    )
    assert [check.name for check in handoff.draft.checks] == [
        "Client's name",
        "Unsubscribe line",
        "Promise wording",
        "Customer details",
    ]
    assert not any("we guarantee it" in r.user for r in model.requests_for(Role.REVIEWER))


def test_a_reply_draft_the_reviewer_fails_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)
    fails = {"verdict": "fail", "reason": "Names no such review"}
    model.script(Role.REVIEWER, fails, matching="No. Perfect Score never guarantees")

    result = run_day(perfect_score, DAY_2, model)

    b03 = reply_decision(result, "B-03")
    assert (b03.outcome, b03.rule, b03.reason) == (
        Outcome.HAND_OFF,
        "Reviewer",
        "Names no such review",
    )
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-03"]
    assert handoff.cause is HandOffCause.REVIEWER


# --- Day 2's answer key -------------------------------------------------------------------------


def test_day_2s_replies_are_decided_as_the_answer_key_says(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)

    result = run_day(perfect_score, DAY_2, model)

    replies = [d for d in result.decisions if d.item_kind is ItemKind.REPLY]
    assert [(d.subject, d.outcome, d.rule) for d in replies] == [
        ("Gold Coast Prestige Cars", Outcome.DRAFT_AND_HAND_OFF, "Hand-off topic"),
        ("Northside Finance Brokers", Outcome.STOP, "Stop keyword"),
        ("Coastal Home Loans", Outcome.DRAFT, "Fact sheet"),
        ("Banora Accounting", Outcome.DRAFT, "Fact sheet"),
        ("GC Business Accountants", Outcome.HAND_OFF, "Hand-off topic"),
    ]
    assert [
        (d.item_id, d.outcome) for d in result.decisions if d.item_kind is ItemKind.PROSPECT
    ] == [
        ("B-15", Outcome.DRAFT),
        ("B-16", Outcome.SKIP),
    ]
    assert result.status is RunStatus.COMPLETED


def test_day_2_queues_four_drafts_and_opens_two_handoffs(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)

    run_day(perfect_score, DAY_2, model)

    queue = list_queue(perfect_score)
    assert [(draft.thread, draft.subject) for draft in queue] == [
        ("B-01", "Re: Introducing Perfect Score"),
        ("B-03", "Re: Introducing Perfect Score"),
        ("B-09", "Re: Introducing Perfect Score"),
        ("B-15", "Introducing Perfect Score"),
    ]
    assert all(check.passed for draft in queue for check in draft.checks)
    handoffs = list_handoffs(perfect_score)
    assert [(h.thread, h.cause, h.question and h.question.topic) for h in handoffs] == [
        ("B-01", HandOffCause.HANDOFF_TOPIC, "referral fees"),
        ("B-14", HandOffCause.HANDOFF_TOPIC, "call-backs"),
    ]


def test_day_2s_b03_draft_says_what_can_and_cannot_be_done_and_promises_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)

    run_day(perfect_score, DAY_2, model)

    b03 = queued(perfect_score, "B-03")
    assert "never guarantees approval, a score or a timeframe" in b03.text
    assert [answer.facts for answer in b03.answers] == [("What we can't do",)]


def test_day_2s_b09_draft_declines_the_customers_details_and_says_customers_book_directly(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)

    run_day(perfect_score, DAY_2, model)

    b09 = queued(perfect_score, "B-09")
    assert "please don't send us your client's details or credit history" in b09.text
    assert "books a free credit file review with Perfect Score themselves" in b09.text
    customer_details = next(check for check in b09.checks if check.name == "Customer details")
    assert customer_details.passed


def test_an_approved_reply_draft_is_appended_to_its_thread_and_written_to_the_outbox(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    b03 = queued(perfect_score, "B-03")
    later = APPROVED_AT + timedelta(days=1)

    entry = approve(perfect_score, b03.id, later)

    assert (entry.thread, entry.recipient, entry.subject, entry.text) == (
        "B-03",
        "info@coastalhomeloans.example",
        "Re: Introducing Perfect Score",
        b03.text,
    )
    assert list_outbox(perfect_score)[-1] == entry
    first_email, reply, answer = read_thread(perfect_score, "B-03").messages
    assert (first_email.kind, reply.kind, answer.kind) == (
        MessageKind.EMAIL,
        MessageKind.REPLY,
        MessageKind.EMAIL,
    )
    assert (answer.subject, answer.text, answer.at, answer.draft_id) == (
        "Re: Introducing Perfect Score",
        b03.text,
        later,
        b03.id,
    )


# --- One Draft per Thread -----------------------------------------------------------------------

DAY_3 = date(2026, 12, 23)
#: A second reply on B-03, arriving while the answer to its first still waits.
B03_AGAIN = "Also, is the review free?"
B03_AGAIN_ID = "B-03 2026-12-23T09:00+10:00"
IS_IT_FREE = question("Whether the review is free", "is the review free?", ("Free review",))
BOTH_ANSWERED: dict[str, object] = {
    "body": (
        "Hello,\n\nYes, the credit file review is free. Perfect Score never guarantees "
        "approval, a score or a timeframe.\n\nThe Perfect Score team"
    ),
    "facts_used": ["Free review", "What we can't do"],
}


def test_a_reply_while_a_draft_waits_on_its_thread_gets_one_draft_that_answers_both(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-03")
    add_reply(perfect_score, DAY_3, "B-03", "2026-12-23T09:00+10:00", B03_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B03_AGAIN)
    model.script(Role.WRITER, BOTH_ANSWERED, matching=B03_AGAIN)
    model.requests.clear()

    result = run_day(perfect_score, DAY_3, model)

    new = queued(perfect_score, "B-03")
    assert new.id != waiting.id
    assert [(answer.reply, answer.summary) for answer in new.answers] == [
        (B03_ID, "Whether approval within a month can be guaranteed"),
        (B03_AGAIN_ID, "Whether the review is free"),
    ]
    reason = (
        f"A later reply on its Thread ({B03_AGAIN_ID}) is answered in one new Draft, which "
        "answers everything this one did as well"
    )
    withdrawn = read_draft(perfect_score, waiting.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    assert (str(waiting.id), Outcome.WITHDRAWN, "Withdrawn", reason) in [
        (d.item_id, d.outcome, d.rule, d.reason) for d in result.decisions
    ]
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert "Whether approval within a month can be guaranteed" in blocks["questions to answer"]
    assert "Whether the review is free" in blocks["questions to answer"]
    assert blocks["thread"].index(B03_REPLY) < blocks["thread"].index(B03_AGAIN)


def test_an_edited_draft_replaced_by_one_answering_a_new_reply_says_the_edits_were_dropped(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-03")
    edit_draft(perfect_score, waiting.id, "Hello,\n\nNo.\n\nThe Perfect Score team", APPROVED_AT)
    add_reply(perfect_score, DAY_3, "B-03", "2026-12-23T09:00+10:00", B03_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B03_AGAIN)
    model.script(Role.WRITER, BOTH_ANSWERED, matching=B03_AGAIN)

    run_day(perfect_score, DAY_3, model)

    withdrawn = read_draft(perfect_score, waiting.id)
    assert withdrawn.withdrawn_reason is not None
    assert withdrawn.withdrawn_reason.endswith(
        "; the edits a person made to it were not carried over"
    )
    new = queued(perfect_score, "B-03")
    assert new.text.startswith(str(BOTH_ANSWERED["body"]))
    assert (new.writer_text, new.edited_at) == (None, None)


def test_a_new_reply_says_a_team_member_will_follow_up_on_the_open_handoffs_of_what_it_answers(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    again = "And is the review free?"
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-23T09:00+10:00", again)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=again)
    model.script(Role.WRITER, BOTH_ANSWERED, matching=again)
    model.requests.clear()

    run_day(perfect_score, DAY_3, model)

    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert "Whether Perfect Score pays referral fees" in blocks["for a person"]
    assert "How quickly they can be seen" in blocks["questions to answer"]
    assert [draft.thread for draft in list_queue(perfect_score)].count("B-01") == 1


def test_a_draft_answering_a_new_reply_that_fails_its_checks_leaves_the_waiting_one_as_it_was(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    waiting = queued(perfect_score, "B-03")
    add_reply(perfect_score, DAY_3, "B-03", "2026-12-23T09:00+10:00", B03_AGAIN)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B03_AGAIN)
    promise = {**BOTH_ANSWERED, "body": "Hello,\n\nWe guarantee it.\n\nThe Perfect Score team"}
    model.script(Role.WRITER, promise, matching=B03_AGAIN)

    result = run_day(perfect_score, DAY_3, model)

    assert queued(perfect_score, "B-03") == waiting
    assert reply_decision(result, "B-03").rule == "Draft check"
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-03"]
    assert (handoff.cause, handoff.item_id) == (HandOffCause.DRAFT_CHECK, B03_AGAIN_ID)


# --- Changes overnight --------------------------------------------------------------------------

SEVEN_DAYS = "Free reviews are currently booked within 7 business days."
B01_IN_SEVEN_DAYS: dict[str, object] = {
    **B01_ANSWER,
    "body": str(B01_ANSWER["body"]).replace("5 business days", "7 business days"),
}


def test_a_waiting_reply_that_used_a_changed_fact_is_redrafted_by_the_reply_writer(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    old = queued(perfect_score, "B-01")
    changes = perfect_score / "inbox" / DAY_3.isoformat() / "fact-changes.csv"
    changes.parent.mkdir(parents=True)
    changes.write_text(f"fact,new detail\nBooking time,{SEVEN_DAYS}\n", encoding="utf-8")
    model.script(Role.WRITER, B01_IN_SEVEN_DAYS, matching=SEVEN_DAYS)
    model.requests.clear()

    result = run_day(perfect_score, DAY_3, model)

    new = queued(perfect_score, "B-01")
    assert new.id != old.id
    assert "within 7 business days" in new.text
    assert (new.recipient, new.subject, new.answers) == (old.recipient, old.subject, old.answers)
    assert (old.kind, new.kind) == (DraftKind.REPLY, DraftKind.REPLY)
    withdrawn = read_draft(perfect_score, old.id)
    assert withdrawn.withdrawn_reason == (
        "Used Booking time, which changed on 2026-12-23; redrafted from the current Facts"
    )
    [writing] = model.requests_for(Role.WRITER)
    blocks = {block.label: block.text for block in writing.data}
    assert B01_REPLY in blocks["thread"]
    assert "How quickly they can be seen" in blocks["questions to answer"]
    assert "Whether Perfect Score pays referral fees" in blocks["for a person"]
    assert FIVE_DAYS not in writing.user
    [change] = [d for d in result.decisions if d.item_kind is ItemKind.FACT_CHANGE]
    assert f"withdrawn: Draft {old.id} (B-01)" in change.reason


# --- Deferral, the Thread and the run log -------------------------------------------------------


def test_a_writer_error_on_a_reply_defers_it_and_a_rerun_answers_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)
    model.fail(Role.WRITER, "overloaded", matching=B01_REPLY)

    first = run_day(perfect_score, DAY_2, model)

    b01 = reply_decision(first, "B-01")
    assert (b01.outcome, b01.rule, b01.reason) == (Outcome.DEFERRED, "Model error", "overloaded")
    assert first.status is RunStatus.COMPLETED_WITH_DEFERRED
    assert [h.thread for h in list_handoffs(perfect_score)] == ["B-14"]
    assert len(read_thread(perfect_score, "B-01").messages) == 1
    assert reply_decision(first, "B-03").outcome is Outcome.DRAFT

    model.script(Role.WRITER, B01_ANSWER, matching=B01_REPLY)
    second = run_day(perfect_score, DAY_2, model)

    assert [d.item_id for d in second.decisions] == [B01_ID]
    assert second.decisions[0].outcome is Outcome.DRAFT_AND_HAND_OFF
    assert [h.thread for h in list_handoffs(perfect_score)] == ["B-14", "B-01"]
    assert len(read_thread(perfect_score, "B-01").messages) == 2
    assert queued(perfect_score, "B-01").answers[0].reply == B01_ID


def test_a_reply_draft_in_its_thread_says_why_it_was_drafted(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)

    first_email, answer = read_thread(perfect_score, "B-03").drafts

    assert (answer.draft.status, answer.run_date) == (DraftStatus.QUEUED, DAY_2)
    assert answer.reason == "Draft answers: Whether approval within a month can be guaranteed"
    assert first_email.reason == "Eligible"


def test_the_run_log_counts_replies_by_outcome(perfect_score: Path, model: FakeModel) -> None:
    day_2_answered(perfect_score, model)

    day_2 = list_runs(perfect_score)[-1]

    assert (day_2.prospects_read, day_2.replies_read) == (2, 5)
    assert dict(day_2.outcomes) == {
        Outcome.DRAFT: 3,
        Outcome.SKIP: 1,
        Outcome.HAND_OFF: 1,
        Outcome.STOP: 1,
        Outcome.DRAFT_AND_HAND_OFF: 1,
        Outcome.FACT_CHANGED: 1,
    }


# --- Odd cases ----------------------------------------------------------------------------------


def test_a_reply_answered_before_a_later_stop_in_the_same_run_is_not_answered(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    answer_day_2(model)
    add_reply(perfect_score, DAY_2, "B-03", "2026-12-22T18:00+10:00", "Actually, remove me.")

    result = run_day(perfect_score, DAY_2, model)

    first, stop = [d for d in result.decisions if d.item_id.startswith("B-03 ")]
    assert (first.outcome, first.rule, first.reason) == (
        Outcome.SKIP,
        "Suppressed",
        "Not answered: Coastal Home Loans asked to stop in a later reply",
    )
    assert stop.outcome is Outcome.STOP
    assert "B-03" not in [draft.thread for draft in list_queue(perfect_score)]
    assert [h for h in list_handoffs(perfect_score) if h.thread == "B-03"] == []


def test_a_reply_a_later_dates_file_repeats_is_not_read_appended_or_answered_again(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    thread, queue, handoffs = (
        read_thread(perfect_score, "B-01"),
        list_queue(perfect_score),
        list_handoffs(perfect_score),
    )
    # Day 3's export overlaps Day 2's: it repeats B-01's reply, then brings a new one.
    add_reply(perfect_score, DAY_3, "B-01", "2026-12-21T13:20+10:00", B01_REPLY)
    add_reply(perfect_score, DAY_3, "B-14", "2026-12-23T09:00+10:00", "Thanks.")
    model.requests.clear()

    result = run_day(perfect_score, DAY_3, model)

    assert [(d.item_kind, d.item_id) for d in result.decisions] == [
        (ItemKind.REPLY, "B-14 2026-12-23T09:00+10:00")
    ]
    assert not any(B01_REPLY in request.user for request in model.requests)
    assert read_thread(perfect_score, "B-01") == thread
    assert list_queue(perfect_score) == queue
    assert [h for h in list_handoffs(perfect_score) if h.thread == "B-01"] == [
        h for h in handoffs if h.thread == "B-01"
    ]
    assert run_day(perfect_score, DAY_3, model).nothing_new


def test_a_reply_on_a_thread_whose_first_email_still_waits_replaces_it_with_one_that_introduces(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    first_email = queued(perfect_score, "B-03")
    model.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    model.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    reply = queued(perfect_score, "B-03")
    # Nothing has been sent in the Thread, but it answers the Business's reply: a reply.
    assert (first_email.kind, reply.kind) == (DraftKind.FIRST_EMAIL, DraftKind.REPLY)
    assert reply.subject == "Re: Introducing Perfect Score"
    assert read_draft(perfect_score, first_email.id).status is DraftStatus.WITHDRAWN
    [writing] = [r for r in model.requests_for(Role.WRITER) if B03_REPLY in r.user]
    assert "introduce Perfect Score" in writing.instructions


def test_the_decider_reading_a_reply_can_name_only_the_facts_in_force_and_the_handoff_topics(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)

    # The Decider answers in a shape that lists them, so the real model cannot name a Fact
    # there is not, such as a Fact's name run together with its changed detail.
    readings = [
        request
        for request in model.requests_for(Role.DECIDER)
        if issubclass(request.output, ReplyVerdict)
    ]
    assert readings
    for request in readings:
        assert FIVE_DAYS in request.user
        asked = request.output.model_json_schema()["$defs"]["AskedQuestion"]["properties"]
        assert asked["facts"]["items"]["enum"] == [
            "Who we are",
            "Free education",
            "Free review",
            "What we do",
            "What we can't do",
            "Booking time",
            "Your customer",
            "How to refer",
        ]
        topics, nothing = asked["topic"]["anyOf"]
        assert topics["enum"] == [
            "referral fees",
            "commissions",
            "partnership terms",
            "meetings",
            "call-backs",
        ]
        assert nothing == {"type": "null"}
