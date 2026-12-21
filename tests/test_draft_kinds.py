"""A Draft's kind and a reply's identifier, each said once by the core and read back as stored:
every Draft says whether it is a first email, a reply or a Follow-up, the email approved from it
and its Outbox entry carry the same kind, and every reply in a Thread carries the identifier its
decision, its Hand-offs and any Stop name it by."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    DraftKind,
    MessageKind,
    approve,
    draft_from_handoff,
    list_outbox,
    list_queue,
    list_threads,
    read_thread,
    run_day,
)
from outreach.model import Role
from tests.answer_key import B14_ID, answer_day_2
from tests.fakes.model import FakeModel
from tests.threads import (
    APPROVED_AT,
    DAY_1,
    DAY_2,
    NO_REFERRAL_FEES,
    add_reply,
    day_1_approved,
    day_2_answered,
    queued,
    referral_fees,
)

BRISBANE = timezone(timedelta(hours=10))
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
APPROVED_LATER = datetime(2026, 12, 22, 15, 0, tzinfo=BRISBANE)
APPROVED_LAST = datetime(2026, 12, 22, 16, 0, tzinfo=BRISBANE)

#: The Writer's Follow-up on referral fees alone.
NO_FEES: dict[str, object] = {
    "body": "Hello again,\n\nWe don't pay referral fees.\n\nThe Perfect Score team",
    "facts_used": [],
}

FIRST, REPLY, FOLLOW_UP = DraftKind.FIRST_EMAIL, DraftKind.REPLY, DraftKind.FOLLOW_UP


def test_a_first_email_says_so_in_the_queue_its_thread_and_the_outbox(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    assert {draft.kind for draft in list_queue(perfect_score)} == {FIRST}
    b01 = queued(perfect_score, "B-01")

    approve(perfect_score, b01.id, APPROVED_AT)

    [written] = read_thread(perfect_score, "B-01").drafts
    [email] = read_thread(perfect_score, "B-01").messages
    [entry] = list_outbox(perfect_score)
    [row] = [row for row in list_threads(perfect_score) if row.business.thread == "B-01"]
    assert row.last_message == email
    assert (written.draft.kind, email.draft_kind, entry.kind) == (FIRST, FIRST, FIRST)
    assert (email.draft_id, email.reply_id) == (b01.id, None)


def test_a_reply_draft_says_so_and_so_do_the_email_and_outbox_entry_approved_from_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    reply = queued(perfect_score, "B-03")
    assert reply.kind is REPLY

    approve(perfect_score, reply.id, APPROVED_LATER)

    messages = read_thread(perfect_score, "B-03").messages
    assert [(message.kind, message.draft_kind) for message in messages] == [
        (MessageKind.EMAIL, FIRST),
        (MessageKind.REPLY, None),
        (MessageKind.EMAIL, REPLY),
    ]
    assert list_outbox(perfect_score)[-1].kind is REPLY


def test_a_follow_up_says_so_and_so_do_the_email_and_outbox_entry_approved_from_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    approve(perfect_score, queued(perfect_score, "B-01").id, APPROVED_LATER)
    model.script(Role.WRITER, NO_FEES, matching=NO_REFERRAL_FEES)
    fees = referral_fees(perfect_score)

    follow_up = draft_from_handoff(
        perfect_score, fees.id, NO_REFERRAL_FEES, DRAFTED_AT, model
    ).draft
    approve(perfect_score, follow_up.id, APPROVED_LAST)

    assert follow_up.kind is FOLLOW_UP
    thread = read_thread(perfect_score, "B-01")
    assert [message.draft_kind for message in thread.messages] == [FIRST, None, REPLY, FOLLOW_UP]
    assert [entry.kind for entry in list_outbox(perfect_score) if entry.thread == "B-01"] == [
        FIRST,
        REPLY,
        FOLLOW_UP,
    ]


def test_each_reply_carries_the_identifier_its_handoffs_and_stop_name_it_by(
    perfect_score: Path, model: FakeModel
) -> None:
    # A second reply on B-14 received at the same moment as the first: told apart by " #2".
    day_1_approved(perfect_score, model)
    add_reply(perfect_score, DAY_2, "B-14", "2026-12-22T11:00+10:00", "And is the review free?")
    answer_day_2(model)

    run_day(perfect_score, DAY_2, model)

    b14 = read_thread(perfect_score, "B-14")
    replies = [message for message in b14.messages if message.kind is MessageKind.REPLY]
    assert [(reply.reply_id, reply.at) for reply in replies] == [
        (B14_ID, replies[0].at),
        (f"{B14_ID} #2", replies[0].at),
    ]
    assert replies[1].text == "And is the review free?"
    assert [handoff.item_id for handoff in b14.handoffs] == [B14_ID, f"{B14_ID} #2"]
    b02 = read_thread(perfect_score, "B-02")
    assert b02.stop is not None
    assert [m.reply_id for m in b02.messages if m.kind is MessageKind.REPLY] == [b02.stop.reply]
