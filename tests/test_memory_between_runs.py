"""Memory between runs: a finished date is never run twice, and a later day knows what an
earlier one did and what a person approved or rejected since."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    Decision,
    ItemKind,
    MessageKind,
    Outcome,
    RunStatus,
    approve_all,
    list_outbox,
    list_prospects,
    list_queue,
    list_runs,
    read_thread,
    reject,
    run_day,
)
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))


def prospects_decided(decisions: tuple[Decision, ...]) -> list[Decision]:
    return [decision for decision in decisions if decision.item_kind is ItemKind.PROSPECT]


def test_running_a_finished_date_again_reports_nothing_new_and_changes_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    queue, runs, prospects = (
        list_queue(perfect_score),
        list_runs(perfect_score),
        list_prospects(perfect_score, DAY_1),
    )
    model.requests.clear()

    again = run_day(perfect_score, DAY_1, model)

    assert again.nothing_new
    assert again.decisions == ()
    assert model.requests == []
    assert list_queue(perfect_score) == queue
    assert list_runs(perfect_score) == runs
    assert list_prospects(perfect_score, DAY_1) == prospects
    assert list_outbox(perfect_score) == []


def test_the_first_completed_run_of_a_date_with_nothing_to_decide_is_logged_and_no_later_one(
    perfect_score: Path, model: FakeModel
) -> None:
    empty_day = date(2027, 1, 4)
    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)
    fact_sheet = perfect_score / "fact-sheet.csv"
    as_supplied = fact_sheet.read_bytes()
    fact_sheet.unlink()
    stopped = run_day(perfect_score, empty_day, model)
    fact_sheet.write_bytes(as_supplied)
    model.requests.clear()

    first = run_day(perfect_score, empty_day, model)
    again = run_day(perfect_score, empty_day, model)

    assert stopped.status is RunStatus.STOPPED
    assert (first.status, first.decisions, first.nothing_new) == (RunStatus.COMPLETED, (), False)
    assert again.nothing_new
    assert model.requests == []
    assert [(run.run_id, run.run_date, run.status) for run in list_runs(perfect_score)] == [
        (1, DAY_1, RunStatus.COMPLETED),
        (2, DAY_2, RunStatus.COMPLETED),
        (stopped.run_id, empty_day, RunStatus.STOPPED),
        (first.run_id, empty_day, RunStatus.COMPLETED),
    ]


def test_a_rerun_decides_only_the_prospects_not_yet_processed_for_that_date(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    with (perfect_score / "inbox" / "2026-12-21" / "prospects.csv").open(
        "a", encoding="utf-8"
    ) as file:
        file.write(
            "B-17,Robina Car Finance,finance broker,Robina,4226,broker,"
            "hello@robinacarfinance.example,website,active,\n"
        )

    again = run_day(perfect_score, DAY_1, model)

    assert [(d.item_id, d.outcome) for d in again.decisions] == [("B-17", Outcome.DRAFT)]
    assert [draft.thread for draft in list_queue(perfect_score)].count("B-01") == 1
    assert len(list_queue(perfect_score)) == 7
    assert len(list_prospects(perfect_score, DAY_1)) == 15


def test_after_day_1_is_approved_day_2_skips_b16_as_b01_already_contacted_and_drafts_b15(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)

    result = run_day(perfect_score, DAY_2, model)

    b15, b16 = prospects_decided(result.decisions)
    assert (b15.item_id, b15.outcome, b15.reason) == ("B-15", Outcome.DRAFT, "Eligible")
    assert (b16.item_id, b16.outcome, b16.rule, b16.reason) == (
        "B-16",
        Outcome.SKIP,
        "One contact per Business",
        "Same Business as B-01, already Contacted",
    )
    assert [(draft.thread, draft.recipient) for draft in list_queue(perfect_score)] == [
        ("B-15", "dp@nerangmotors.example")
    ]
    assert len(list_outbox(perfect_score)) == 6


def test_a_rejected_draft_is_not_redrafted_on_a_later_run(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = next(draft for draft in list_queue(perfect_score) if draft.thread == "B-01")
    reject(perfect_score, b01.id)
    approve_all(perfect_score, APPROVED_AT)
    model.requests.clear()

    again = run_day(perfect_score, DAY_1, model)
    day_2 = run_day(perfect_score, DAY_2, model)

    b16 = prospects_decided(day_2.decisions)[1]
    assert again.nothing_new
    assert (b16.outcome, b16.reason) == (Outcome.SKIP, "Same Business as B-01, already Claimed")
    assert [draft.thread for draft in list_queue(perfect_score)] == ["B-15"]
    assert "B-01" not in [entry.thread for entry in list_outbox(perfect_score)]
    assert [
        message
        for message in read_thread(perfect_score, "B-01").messages
        if message.kind is MessageKind.EMAIL
    ] == []
    assert all("gcprestige" not in request.user for request in model.requests)
