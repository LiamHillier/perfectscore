"""The list of Threads and a Thread read whole: what the Threads screen shows."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    BusinessState,
    Draft,
    DraftStatus,
    MessageKind,
    Outcome,
    approve,
    approve_all,
    list_queue,
    list_threads,
    read_thread,
    reject,
    run_day,
)
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
#: The Threads Day 1 drafts a first email for, in the order queued.
DAY_1_DRAFTED = ["B-01", "B-02", "B-03", "B-04", "B-09", "B-14"]


def queued(client_folder: Path, thread: str) -> Draft:
    return next(draft for draft in list_queue(client_folder) if draft.thread == thread)


def test_there_are_no_threads_before_anything_is_drafted(perfect_score: Path) -> None:
    assert list_threads(perfect_score) == []


def test_a_claimed_business_whose_first_email_is_waiting_is_listed_with_its_draft(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    threads = list_threads(perfect_score)

    assert [row.business.thread for row in threads] == DAY_1_DRAFTED
    b01 = threads[0]
    assert (b01.business.name, b01.business.domain, b01.business.state) == (
        "Gold Coast Prestige Cars",
        "gcprestige.example",
        BusinessState.CLAIMED,
    )
    assert b01.waiting_draft == queued(perfect_score, "B-01")
    assert (b01.message_count, b01.last_message) == (0, None)


def test_an_approved_first_email_keeps_its_thread_listed_with_nothing_waiting(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve(perfect_score, queued(perfect_score, "B-01").id, APPROVED_AT)

    b01 = list_threads(perfect_score)[0]

    assert b01.business.state is BusinessState.CONTACTED
    assert b01.waiting_draft is None
    assert b01.message_count == 1
    assert b01.last_message is not None
    assert (b01.last_message.kind, b01.last_message.at) == (MessageKind.EMAIL, APPROVED_AT)


def test_a_business_whose_only_draft_was_rejected_leaves_the_list(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    reject(perfect_score, queued(perfect_score, "B-02").id)

    assert "B-02" not in [row.business.thread for row in list_threads(perfect_score)]
    assert len(list_threads(perfect_score)) == 5


def test_a_thread_holds_every_draft_written_for_it_with_why_it_was_drafted(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b04 = queued(perfect_score, "B-04")

    thread = read_thread(perfect_score, "B-04")

    [written] = thread.drafts
    assert written.draft == b04
    assert written.run_date == DAY_1
    assert written.reason == "Eligible; instruction-like text in notes ignored"


def test_a_thread_gives_each_drafts_body_and_the_unsubscribe_line_code_appends_apart(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    thread = read_thread(perfect_score, "B-04")

    [written] = thread.drafts
    assert thread.unsubscribe_line == (
        'If you would rather not hear from us, reply "remove me" and we will not contact you '
        "again."
    )
    assert written.body == FIRST_EMAIL["body"]
    assert written.draft.text == f"{written.body}\n\n{thread.unsubscribe_line}"


def test_a_decided_draft_stays_in_its_thread_with_its_new_status(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01, b02 = queued(perfect_score, "B-01"), queued(perfect_score, "B-02")

    approve(perfect_score, b01.id, APPROVED_AT)
    reject(perfect_score, b02.id)

    [approved] = read_thread(perfect_score, "B-01").drafts
    [rejected] = read_thread(perfect_score, "B-02").drafts
    assert (approved.draft.id, approved.draft.status) == (b01.id, DraftStatus.APPROVED)
    assert (rejected.draft.id, rejected.draft.status) == (b02.id, DraftStatus.REJECTED)


def test_a_thread_names_each_prospect_of_its_business_and_what_was_decided(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    run_day(perfect_score, DAY_2, model)

    thread = read_thread(perfect_score, "B-01")

    assert [
        (p.decision.item_id, p.run_date, p.decision.outcome, p.decision.reason)
        for p in thread.prospects
    ] == [
        ("B-01", DAY_1, Outcome.DRAFT, "Eligible"),
        ("B-16", DAY_2, Outcome.SKIP, "Same Business as B-01, already Contacted"),
    ]
    fields = {field.name: field.value for field in thread.prospects[0].fields}
    assert (fields["type"], fields["postcode"]) == ("car dealer", "4215")
