"""A model error defers that item only: it gets no Draft and a decision "deferred: model error",
and the rest of the run carries on. A later run of the same date takes up only what was deferred.
"""

from datetime import date
from pathlib import Path

from outreach import (
    Decision,
    Outcome,
    RunStatus,
    list_decisions,
    list_handoffs,
    list_prospects,
    list_queue,
    run_day,
)
from outreach.model import Role
from tests.conftest import ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
B02 = "hello@northsidefinance.example"


def by_prospect(decisions: tuple[Decision, ...]) -> dict[str, Decision]:
    return {decision.item_id: decision for decision in decisions}


def test_a_writer_error_defers_that_prospect_and_the_run_carries_on(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached: overloaded", matching=B02)

    result = run_day(perfect_score, DAY_1, model)

    b02 = by_prospect(result.decisions)["B-02"]
    assert (b02.outcome, b02.rule, b02.reason) == (
        Outcome.DEFERRED,
        "Model error",
        "the Writer could not be reached: overloaded",
    )
    assert [draft.thread for draft in list_queue(perfect_score)] == [
        "B-01",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert result.status is RunStatus.COMPLETED_WITH_DEFERRED


def test_a_decider_error_defers_that_prospect_before_anything_is_written(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.DECIDER, "the Decider refused to answer", matching=B02)

    b02 = by_prospect(run_day(perfect_score, DAY_1, model).decisions)["B-02"]

    assert (b02.outcome, b02.reason) == (Outcome.DEFERRED, "the Decider refused to answer")
    assert not any(B02 in request.user for request in model.requests_for(Role.WRITER))


def test_a_reviewer_error_defers_that_prospect_and_hands_nothing_off(
    perfect_score: Path, model: FakeModel
) -> None:
    body = "Hello Northside,\n\nPerfect Score here.\n\nThe Perfect Score team"
    model.script(Role.WRITER, {**FIRST_EMAIL, "body": body}, matching=B02)
    model.fail(Role.REVIEWER, "the Reviewer could not be reached", matching="Hello Northside")

    result = run_day(perfect_score, DAY_1, model)

    b02 = by_prospect(result.decisions)["B-02"]
    assert (b02.outcome, b02.reason) == (Outcome.DEFERRED, "the Reviewer could not be reached")
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]
    assert list_handoffs(perfect_score) == []


def test_an_answer_that_fails_validation_defers_that_prospect(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(Role.WRITER, {"body": "Hello."}, matching=B02)

    b02 = by_prospect(run_day(perfect_score, DAY_1, model).decisions)["B-02"]

    assert b02.outcome is Outcome.DEFERRED
    assert b02.reason.startswith("the writer's output is invalid")
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]


def test_running_the_date_again_takes_up_only_the_deferred_prospect(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached: overloaded", matching=B02)
    first = run_day(perfect_score, DAY_1, model)
    assert first.run_id is not None
    model.script(Role.WRITER, FIRST_EMAIL, matching=B02)
    model.requests.clear()

    again = run_day(perfect_score, DAY_1, model)

    assert [(d.item_id, d.outcome) for d in again.decisions] == [("B-02", Outcome.DRAFT)]
    assert again.status is RunStatus.COMPLETED
    assert [r.role for r in model.requests] == [Role.DECIDER, Role.WRITER, Role.REVIEWER]
    assert all(
        B02 in r.user for r in model.requests_for(Role.DECIDER) + model.requests_for(Role.WRITER)
    )
    assert sorted(draft.thread for draft in list_queue(perfect_score)) == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert list_decisions(perfect_score, first.run_id) == list(first.decisions)
    assert len(list_prospects(perfect_score, DAY_1)) == 14


def test_a_prospect_deferred_twice_is_still_taken_up_by_the_next_run(
    perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.DECIDER, "the Decider could not be reached", matching=B02)
    run_day(perfect_score, DAY_1, model)
    second = run_day(perfect_score, DAY_1, model)
    model.script(Role.DECIDER, ELIGIBLE, matching=B02)

    third = run_day(perfect_score, DAY_1, model)

    assert [(d.item_id, d.outcome) for d in second.decisions] == [("B-02", Outcome.DEFERRED)]
    assert [(d.item_id, d.outcome) for d in third.decisions] == [("B-02", Outcome.DRAFT)]
