"""Simulating the days: the owner walks a client through the brief's three runs, one inbox date
at a time, then Run 3 without the Fact sheet, then starts over. Through the core's public
interface, with the fake model, on a temporary copy of the Client folder."""

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    Outcome,
    RefusedError,
    RunStatus,
    approve_all,
    list_outbox,
    list_queue,
    list_runs,
    list_threads,
    read_simulation,
    run_again_without_fact_sheet,
    run_and_report,
    run_day,
    run_next_date,
    start_over,
)
from outreach.client import MOVED_ASIDE
from outreach.lock import Holding, hold
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.conftest import ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.made_up_client import DAY_1 as TIDEWATER_DAY_1
from tests.made_up_client import DAY_2 as TIDEWATER_DAY_2
from tests.made_up_client import make_tidewater, tidewater_model
from tests.test_scenario import everything_remembered

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
#: Day 1's first Prospect, B-01.
B01 = "sales@gcprestige.example"
APPROVED_AT = datetime(2026, 12, 21, 8, 30, tzinfo=timezone(timedelta(hours=10)))


def test_the_inbox_dates_are_listed_oldest_first_and_the_first_is_next(
    perfect_score: Path,
) -> None:
    simulation = read_simulation(perfect_score)

    assert simulation.dates == (DAY_1, DAY_2)
    assert simulation.next_date == DAY_1
    assert simulation.running is None


def test_running_the_next_date_runs_day_1_then_day_2_as_the_answer_key_says(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1 = run_next_date(perfect_score, model)

    assert (day_1.run_date, day_1.status) == (DAY_1, RunStatus.COMPLETED)
    assert [draft.thread for draft in list_queue(perfect_score)] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert read_simulation(perfect_score).next_date == DAY_2

    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    day_2 = run_next_date(perfect_score, model)

    assert (day_2.run_date, day_2.status) == (DAY_2, RunStatus.COMPLETED)
    assert [draft.thread for draft in list_queue(perfect_score)] == ["B-01", "B-03", "B-09", "B-15"]
    assert [d.reason for d in day_2.decisions if d.item_id == "B-16"] == [
        "Same Business as B-01, already Contacted"
    ]
    assert [d.outcome for d in day_2.decisions if d.item_id.startswith("B-02 ")] == [Outcome.STOP]
    assert [(run.run_date, run.status) for run in list_runs(perfect_score)] == [
        (DAY_1, RunStatus.COMPLETED),
        (DAY_2, RunStatus.COMPLETED),
    ]
    assert read_simulation(perfect_score).next_date is None


def test_once_every_date_has_been_run_running_the_next_is_refused_and_changes_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)
    runs = list_runs(perfect_score)
    model.requests.clear()

    with pytest.raises(RefusedError) as refused:
        run_next_date(perfect_score, model)

    assert refused.value.reason == "Every inbox date has been run; the last was 2026-12-22"
    assert list_runs(perfect_score) == runs
    assert model.requests == []


def test_a_client_with_no_inbox_dates_has_nothing_to_run(
    perfect_score: Path, model: FakeModel
) -> None:
    shutil.rmtree(perfect_score / "inbox")

    simulation = read_simulation(perfect_score)
    with pytest.raises(RefusedError) as refused:
        run_next_date(perfect_score, model)

    assert (simulation.dates, simulation.next_date) == ((), None)
    assert refused.value.reason == "The Client has no inbox dates to run"


def test_a_date_whose_run_deferred_an_item_stays_next_until_a_run_takes_it_up(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "overloaded", matching="sales@gcprestige.example")

    deferred = run_next_date(perfect_score, model)

    assert (deferred.run_date, deferred.status) == (DAY_1, RunStatus.COMPLETED_WITH_DEFERRED)
    assert read_simulation(perfect_score).next_date == DAY_1

    model.script(Role.WRITER, FIRST_EMAIL, matching="sales@gcprestige.example")
    taken_up = run_next_date(perfect_score, model)

    assert (taken_up.run_date, taken_up.status) == (DAY_1, RunStatus.COMPLETED)
    assert [d.item_id for d in taken_up.decisions] == ["B-01"]
    assert read_simulation(perfect_score).next_date == DAY_2


def test_a_date_with_nothing_in_it_is_run_once_and_the_walk_through_moves_past_it(
    perfect_score: Path, model: FakeModel
) -> None:
    header = "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes"
    day_3, day_4 = date(2026, 12, 23), date(2026, 12, 24)
    # An export of an empty day: a business list holding only its header.
    (perfect_score / "inbox" / "2026-12-23").mkdir()
    (perfect_score / "inbox" / "2026-12-23" / "prospects.csv").write_text(
        f"{header}\n", encoding="utf-8"
    )
    (perfect_score / "inbox" / "2026-12-24").mkdir()
    (perfect_score / "inbox" / "2026-12-24" / "prospects.csv").write_text(
        f"{header}\nZ-01,Zeta Motors,car dealer,Southport,4215,manager,sales@zeta.example,"
        "website,active,\n",
        encoding="utf-8",
    )
    run_next_date(perfect_score, model)
    run_next_date(perfect_score, model)
    model.requests.clear()

    empty = run_next_date(perfect_score, model)

    assert (empty.run_date, empty.status, empty.decisions) == (day_3, RunStatus.COMPLETED, ())
    assert not empty.nothing_new
    assert model.requests == []
    assert (list_runs(perfect_score)[-1].run_date, list_runs(perfect_score)[-1].status) == (
        day_3,
        RunStatus.COMPLETED,
    )
    assert read_simulation(perfect_score).next_date == day_4

    runs = list_runs(perfect_score)
    assert run_day(perfect_score, day_3, model).nothing_new
    assert list_runs(perfect_score) == runs

    later = run_next_date(perfect_score, model)

    assert (later.run_date, [d.item_id for d in later.decisions]) == (day_4, ["Z-01"])
    assert read_simulation(perfect_score).next_date is None


# --- Run 3: the last date again without the Fact sheet ---------------------------------------


@pytest.fixture
def both_days(perfect_score: Path, model: FakeModel) -> Path:
    """Day 1 run and approved, and Day 2 run, as the answer key says."""
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    model.requests.clear()
    return perfect_score


def test_the_last_date_again_without_the_fact_sheet_stops_with_its_alert_and_changes_nothing(
    both_days: Path, model: FakeModel
) -> None:
    fact_sheet = both_days / "fact-sheet.csv"
    as_supplied = fact_sheet.read_bytes()
    runs = list_runs(both_days)
    remembered = everything_remembered(both_days, [run.run_id for run in runs])
    outbox_file = (both_days / "outbox.jsonl").read_bytes()

    result = run_again_without_fact_sheet(both_days)

    assert (result.run_date, result.status) == (DAY_2, RunStatus.STOPPED)
    assert result.alert is not None
    assert (result.alert.path, result.alert.cause) == (fact_sheet, "file is missing")
    assert str(fact_sheet) in result.alert.file.read_text(encoding="utf-8")
    assert model.requests == []
    [*earlier, stopped] = list_runs(both_days)
    assert earlier == runs
    assert (stopped.run_id, stopped.status) == (result.run_id, RunStatus.STOPPED)
    assert everything_remembered(both_days, [run.run_id for run in runs]) == remembered
    assert (both_days / "outbox.jsonl").read_bytes() == outbox_file
    # The Fact sheet is back, as supplied, and nothing is left beside it.
    assert fact_sheet.read_bytes() == as_supplied
    assert not (both_days / MOVED_ASIDE).exists()
    assert read_simulation(both_days).next_date is None


def test_the_last_date_cannot_be_run_again_before_it_has_been_run(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(RefusedError) as refused:
        run_again_without_fact_sheet(perfect_score)

    assert refused.value.reason == "Run every inbox date first; 2026-12-22 is next"
    assert [run.run_date for run in list_runs(perfect_score)] == [DAY_1]
    assert (perfect_score / "fact-sheet.csv").is_file()


def test_the_fact_sheet_is_put_back_even_when_the_run_raises(
    both_days: Path, model: FakeModel
) -> None:
    fact_sheet = both_days / "fact-sheet.csv"
    as_supplied = fact_sheet.read_bytes()
    # A file where the alerts folder should be: the stopped run cannot write its alert.
    (both_days / "alerts").write_text("not a folder", encoding="utf-8")

    # A file where a folder should be: whatever the platform says about it is an OSError.
    with pytest.raises(OSError):
        run_again_without_fact_sheet(both_days)

    assert fact_sheet.read_bytes() == as_supplied
    assert not (both_days / MOVED_ASIDE).exists()


def test_a_fact_sheet_left_moved_aside_by_a_crash_is_put_back_before_the_next_run(
    perfect_score: Path, model: FakeModel
) -> None:
    fact_sheet = perfect_score / "fact-sheet.csv"
    as_supplied = fact_sheet.read_bytes()
    fact_sheet.rename(perfect_score / MOVED_ASIDE)

    result = run_next_date(perfect_score, model)

    assert (result.run_date, result.status) == (DAY_1, RunStatus.COMPLETED)
    assert fact_sheet.read_bytes() == as_supplied
    assert not (perfect_score / MOVED_ASIDE).exists()


def test_a_fact_sheet_moved_aside_beside_another_one_refuses_every_action_with_the_reason(
    both_days: Path, model: FakeModel
) -> None:
    fact_sheet = both_days / "fact-sheet.csv"
    aside = both_days / MOVED_ASIDE
    aside.write_bytes(fact_sheet.read_bytes())
    runs = list_runs(both_days)
    files = input_files(both_days)

    for action in (
        lambda: run_next_date(both_days, model),
        lambda: run_again_without_fact_sheet(both_days),
        lambda: start_over(both_days),
    ):
        with pytest.raises(RefusedError) as refused:
            action()

        assert refused.value.reason == (
            f"A Fact sheet moved aside by an earlier run is still at {aside}, and there is "
            f"another at {fact_sheet}: keep the right one, delete the other, and try again"
        )
    assert list_runs(both_days) == runs
    assert input_files(both_days) == files
    assert model.requests == []


def test_each_run_saves_its_report_as_a_run_from_the_command_line_does(
    perfect_score: Path, model: FakeModel
) -> None:
    run_next_date(perfect_score, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_next_date(perfect_score, model)
    run_again_without_fact_sheet(perfect_score)

    reports = perfect_score / "reports"
    assert sorted(file.name for file in reports.iterdir()) == [
        "run-1-2026-12-21.txt",
        "run-2-2026-12-22.txt",
        "run-3-2026-12-22.txt",
    ]
    assert "Outcomes: draft 6, skip 8" in (reports / "run-1-2026-12-21.txt").read_text("utf-8")
    assert "Approval queue: 4 Drafts" in (reports / "run-2-2026-12-22.txt").read_text("utf-8")
    assert "(stopped)" in (reports / "run-3-2026-12-22.txt").read_text("utf-8")


# --- Starting over ---------------------------------------------------------------------------


def test_start_over_clears_memory_the_outbox_alerts_and_reports_and_leaves_every_input_file(
    perfect_score: Path, model: FakeModel
) -> None:
    as_supplied = every_file(perfect_score)
    run_next_date(perfect_score, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_next_date(perfect_score, model)
    run_again_without_fact_sheet(perfect_score)
    assert {"outbox.jsonl", "memory.sqlite3"} <= set(every_file(perfect_score))
    assert any(name.startswith("alerts/") for name in every_file(perfect_score))
    assert any(name.startswith("reports/") for name in every_file(perfect_score))

    start_over(perfect_score)

    # Exactly the files the Client was supplied with are left, each byte for byte as it was.
    assert every_file(perfect_score) == as_supplied
    assert not (perfect_score / "alerts").exists()
    assert not (perfect_score / "reports").exists()
    assert list_runs(perfect_score) == []
    assert list_threads(perfect_score) == []
    assert list_outbox(perfect_score) == []
    assert read_simulation(perfect_score).next_date == DAY_1


def test_after_starting_over_day_1_runs_as_it_did_the_first_time(
    perfect_score: Path, model: FakeModel
) -> None:
    first = run_next_date(perfect_score, model)
    approve_all(perfect_score, APPROVED_AT)
    start_over(perfect_score)

    again = run_next_date(perfect_score, model)

    assert again.run_date == DAY_1
    assert [(d.item_id, d.outcome, d.reason) for d in again.decisions] == [
        (d.item_id, d.outcome, d.reason) for d in first.decisions
    ]
    assert len(list_queue(perfect_score)) == 6


# --- Nothing is specific to Perfect Score ----------------------------------------------------


def test_the_second_clients_two_days_run_the_same_way(tmp_path: Path) -> None:
    tidewater = make_tidewater(tmp_path)
    as_supplied = every_file(tidewater)
    model = tidewater_model()

    assert read_simulation(tidewater).dates == (TIDEWATER_DAY_1, TIDEWATER_DAY_2)
    day_1 = run_next_date(tidewater, model)
    approve_all(tidewater, APPROVED_AT)
    day_2 = run_next_date(tidewater, model)
    without = run_again_without_fact_sheet(tidewater)

    assert [(r.run_date, r.status) for r in (day_1, day_2, without)] == [
        (TIDEWATER_DAY_1, RunStatus.COMPLETED),
        (TIDEWATER_DAY_2, RunStatus.COMPLETED),
        (TIDEWATER_DAY_2, RunStatus.STOPPED),
    ]
    assert without.alert is not None
    assert without.alert.path == tidewater / "fact-sheet.csv"
    assert read_simulation(tidewater).next_date is None

    start_over(tidewater)

    assert every_file(tidewater) == as_supplied
    assert read_simulation(tidewater).next_date == TIDEWATER_DAY_1


# --- Holding the Client ----------------------------------------------------------------------


def test_a_run_holds_the_client_until_it_ends_naming_its_date(
    perfect_score: Path, model: FakeModel
) -> None:
    seen: list[object] = []

    def meanwhile() -> None:
        seen.append(read_simulation(perfect_score).running)
        with pytest.raises(RefusedError) as refused:
            start_over(perfect_score)
        seen.append(refused.value.reason)

    model.script(Role.DECIDER, ELIGIBLE, matching=B01, doing=meanwhile)

    result = run_next_date(perfect_score, model)

    assert seen == [DAY_1, "The run of 2026-12-21 is still going; wait until it ends"]
    assert result.status is RunStatus.COMPLETED
    assert read_simulation(perfect_score).running is None


def test_while_the_client_is_held_no_run_or_start_over_begins(
    perfect_score: Path, model: FakeModel
) -> None:
    before = every_file(perfect_score)

    with hold(perfect_score, Holding.CHANGE):
        for action in (
            lambda: run_and_report(perfect_score, DAY_1, model),
            lambda: run_next_date(perfect_score, model),
            lambda: run_again_without_fact_sheet(perfect_score),
            lambda: start_over(perfect_score),
        ):
            with pytest.raises(RefusedError) as refused:
                action()
            assert refused.value.reason == (
                "Saving a change to the Client's files is still going; wait until it ends"
            )

    assert every_file(perfect_score) == before
    assert model.requests == []


def test_a_run_that_raises_lets_the_next_one_start(both_days: Path, model: FakeModel) -> None:
    (both_days / "alerts").write_text("not a folder", encoding="utf-8")
    with pytest.raises(OSError):
        run_again_without_fact_sheet(both_days)
    (both_days / "alerts").unlink()

    result = run_again_without_fact_sheet(both_days)

    assert result.status is RunStatus.STOPPED
    assert read_simulation(both_days).running is None


def every_file(client_folder: Path) -> dict[str, bytes]:
    """Every file in the Client folder, by path, with its bytes."""
    return {
        path.relative_to(client_folder).as_posix(): path.read_bytes()
        for path in sorted(client_folder.rglob("*"))
        if path.is_file()
    }


def input_files(client_folder: Path) -> dict[str, bytes]:
    """Every file in the Client folder but those a run writes (memory, alerts, reports, the
    Outbox)."""
    return {
        name: content
        for name, content in every_file(client_folder).items()
        if not name.startswith(("memory.sqlite3", "alerts/", "reports/", "outbox.jsonl"))
    }
