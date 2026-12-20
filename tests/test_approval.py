"""Approval: a person approves or rejects each Draft, and only approval reaches the Outbox."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    Draft,
    Message,
    MessageKind,
    NotFoundError,
    RefusedError,
    approve,
    approve_all,
    list_outbox,
    list_queue,
    read_thread,
    reject,
    run_day,
)
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
BRISBANE = timezone(timedelta(hours=10))
#: When the person approves, as the command line would pass it in.
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
#: The Threads Day 1 drafts a first email for, in the order queued.
DAY_1_DRAFTED = ["B-01", "B-02", "B-03", "B-04", "B-09", "B-14"]


def outbox_file(client_folder: Path) -> list[dict[str, object]]:
    """Every entry in the Client's Outbox file, in the order written."""
    path = client_folder / "outbox.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def queued(client_folder: Path, thread: str) -> Draft:
    return next(draft for draft in list_queue(client_folder) if draft.thread == thread)


def test_approving_a_draft_appends_it_to_the_outbox_file_with_the_time_of_approval(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")

    approve(perfect_score, b01.id, APPROVED_AT)

    [entry] = outbox_file(perfect_score)
    assert entry["recipient"] == "sales@gcprestige.example"
    assert entry["subject"] == "Introducing Perfect Score"
    assert entry["text"] == b01.text
    assert entry["approved_at"] == "2026-12-21T16:30:00+10:00"


def test_nothing_is_in_the_outbox_before_a_draft_is_approved(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    assert len(list_queue(perfect_score)) == 6
    assert list_outbox(perfect_score) == []
    assert outbox_file(perfect_score) == []


def test_an_approved_draft_leaves_the_queue_for_the_outbox(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")

    entry = approve(perfect_score, b01.id, APPROVED_AT)

    assert b01.id not in [draft.id for draft in list_queue(perfect_score)]
    assert len(list_queue(perfect_score)) == 5
    assert list_outbox(perfect_score) == [entry]
    assert (entry.draft_id, entry.thread, entry.business, entry.recipient) == (
        b01.id,
        "B-01",
        "Gold Coast Prestige Cars",
        "sales@gcprestige.example",
    )
    assert (entry.subject, entry.text, entry.approved_at) == (b01.subject, b01.text, APPROVED_AT)


def test_approval_makes_the_business_contacted_and_starts_its_thread(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    before = read_thread(perfect_score, "B-01")

    approve(perfect_score, b01.id, APPROVED_AT)

    thread = read_thread(perfect_score, "B-01")
    assert (before.business.state, before.messages) == (BusinessState.CLAIMED, ())
    assert thread.business.state is BusinessState.CONTACTED
    assert (thread.business.name, thread.business.domain) == (
        "Gold Coast Prestige Cars",
        "gcprestige.example",
    )
    assert thread.messages == (
        Message(
            kind=MessageKind.EMAIL,
            at=APPROVED_AT,
            subject="Introducing Perfect Score",
            text=b01.text,
            draft_id=b01.id,
        ),
    )


def test_reading_a_thread_that_does_not_exist_names_it(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(NotFoundError, match="no Thread B-05"):
        read_thread(perfect_score, "B-05")


def test_approve_all_writes_every_queued_draft_to_the_outbox_in_queue_order(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    queue = list_queue(perfect_score)

    result = approve_all(perfect_score, APPROVED_AT)

    assert list_queue(perfect_score) == []
    assert list_outbox(perfect_score) == list(result.approved)
    assert [entry.draft_id for entry in result.approved] == [draft.id for draft in queue]
    assert [entry["thread"] for entry in outbox_file(perfect_score)] == DAY_1_DRAFTED
    assert result.refused == {}
    for thread in DAY_1_DRAFTED:
        assert read_thread(perfect_score, thread).business.state is BusinessState.CONTACTED


def test_approve_all_approves_the_rest_when_one_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b03 = queued(perfect_score, "B-03")
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("coastalhomeloans.example,2026-12-21\n")

    result = approve_all(perfect_score, APPROVED_AT)

    assert [entry.thread for entry in result.approved] == [
        thread for thread in DAY_1_DRAFTED if thread != "B-03"
    ]
    assert result.refused == {b03.id: "Coastal Home Loans is on the do-not-contact list"}
    assert list_queue(perfect_score) == [b03]


def test_approve_all_with_nothing_queued_approves_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    result = approve_all(perfect_score, APPROVED_AT)

    assert (result.approved, result.refused) == ((), {})
    assert outbox_file(perfect_score) == []


def test_approving_an_approved_draft_again_is_refused_with_a_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    entry = approve(perfect_score, b01.id, APPROVED_AT)

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, b01.id, APPROVED_AT + timedelta(minutes=5))

    reason = refused.value.reason
    assert reason == f"Draft {b01.id} is approved; only a queued Draft can be approved"
    assert list_outbox(perfect_score) == [entry]
    assert len(outbox_file(perfect_score)) == 1


def test_approval_refuses_a_draft_whose_business_was_suppressed_after_it_was_queued(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("GCPrestige.example,2026-12-21\n")

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, b01.id, APPROVED_AT)

    assert refused.value.reason == "Gold Coast Prestige Cars is on the do-not-contact list"
    assert list_outbox(perfect_score) == []
    assert outbox_file(perfect_score) == []
    assert b01 in list_queue(perfect_score)


def test_a_rejected_draft_leaves_the_queue_and_its_business_uncontacted(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")

    reject(perfect_score, b01.id)

    thread = read_thread(perfect_score, "B-01")
    assert b01.id not in [draft.id for draft in list_queue(perfect_score)]
    assert thread.business.state is not BusinessState.CONTACTED
    assert thread.messages == ()
    assert list_outbox(perfect_score) == []
    assert outbox_file(perfect_score) == []


def test_a_rejected_draft_can_be_neither_approved_nor_rejected_again(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    reject(perfect_score, b01.id)

    with pytest.raises(RefusedError) as approving:
        approve(perfect_score, b01.id, APPROVED_AT)
    with pytest.raises(RefusedError) as rejecting:
        reject(perfect_score, b01.id)

    refusal = f"Draft {b01.id} is rejected; only a queued Draft can be"
    assert approving.value.reason == f"{refusal} approved"
    assert rejecting.value.reason == f"{refusal} rejected"
    assert list_outbox(perfect_score) == []


def test_an_approved_draft_cannot_be_rejected(perfect_score: Path, model: FakeModel) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    entry = approve(perfect_score, b01.id, APPROVED_AT)

    with pytest.raises(RefusedError, match="is approved; only a queued Draft can be rejected"):
        reject(perfect_score, b01.id)

    assert list_outbox(perfect_score) == [entry]
    assert read_thread(perfect_score, "B-01").business.state is BusinessState.CONTACTED


def test_approving_a_draft_that_does_not_exist_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(NotFoundError, match="no Draft 99"):
        approve(perfect_score, 99, APPROVED_AT)

    assert list_outbox(perfect_score) == []
    assert outbox_file(perfect_score) == []
