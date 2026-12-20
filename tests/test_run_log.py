"""The run log: each run records what it read, its counts by outcome, the calls, tokens and cost
of each role with the model that answered, its total cost, and its status."""

from datetime import date
from pathlib import Path

from outreach import Outcome, RoleUsage, RunStatus, list_runs, run_day
from outreach.model import Role
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
B02 = "hello@northsidefinance.example"


def test_a_run_records_what_it_read_its_outcomes_and_what_each_role_cost(
    perfect_score: Path, model: FakeModel
) -> None:
    result = run_day(perfect_score, DAY_1, model)

    [run] = list_runs(perfect_score)

    assert (run.run_id, run.run_date, run.status) == (result.run_id, DAY_1, RunStatus.COMPLETED)
    assert (run.prospects_read, run.replies_read) == (14, 0)
    assert run.outcomes == {Outcome.DRAFT: 6, Outcome.SKIP: 8}
    # The fake reports 100 tokens in, 20 out and $0.25 for every call it answers.
    assert run.usage == (
        RoleUsage(Role.DECIDER, "fake-decider", 6, 600, 120, 1.5),
        RoleUsage(Role.WRITER, "fake-writer", 6, 600, 120, 1.5),
        RoleUsage(Role.REVIEWER, "fake-reviewer", 6, 600, 120, 1.5),
    )
    assert run.cost_usd == 4.5
    assert result.usage == run.usage


def test_a_failed_call_is_counted_and_its_item_shows_as_deferred(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached", matching=B02)
    run_day(perfect_score, DAY_1, model)

    [run] = list_runs(perfect_score)

    assert run.status is RunStatus.COMPLETED_WITH_DEFERRED
    assert run.outcomes == {Outcome.DRAFT: 5, Outcome.SKIP: 8, Outcome.DEFERRED: 1}
    assert run.usage[1:] == (
        RoleUsage(Role.WRITER, "fake-writer", 6, 500, 100, 1.25),
        RoleUsage(Role.REVIEWER, "fake-reviewer", 5, 500, 100, 1.25),
    )
    assert run.cost_usd == 4.0


def test_a_run_of_the_same_date_again_records_only_what_it_took_up(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached", matching=B02)
    run_day(perfect_score, DAY_1, model)
    model.fail(Role.WRITER, "the Writer could not be reached again", matching=B02)
    run_day(perfect_score, DAY_1, model)

    _, again = list_runs(perfect_score)

    assert (again.prospects_read, again.outcomes) == (1, {Outcome.DEFERRED: 1})
    assert again.usage == (
        RoleUsage(Role.DECIDER, "fake-decider", 1, 100, 20, 0.25),
        RoleUsage(Role.WRITER, "fake-writer", 1, 0, 0, 0.0),
    )


def test_a_stopped_run_read_nothing_and_cost_nothing(perfect_score: Path, model: FakeModel) -> None:
    (perfect_score / "fact-sheet.csv").unlink()
    run_day(perfect_score, DAY_1, model)

    [run] = list_runs(perfect_score)

    assert run.status is RunStatus.STOPPED
    assert (run.prospects_read, run.replies_read, run.outcomes) == (0, 0, {})
    assert (run.usage, run.cost_usd) == ((), 0.0)
