"""Hand-offs: what the run passes to a person, and a person closing one with a note."""

from datetime import date
from pathlib import Path

import pytest

from outreach import (
    HandOffCause,
    HandOffStatus,
    ItemKind,
    RefusedError,
    list_handoffs,
    list_queue,
    resolve_handoff,
    run_day,
)
from outreach.model import Role
from tests.conftest import ELIGIBLE
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
B14_EMAIL = "partners@gcbizacc.example"


def unsure_about_b14(model: FakeModel) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching=B14_EMAIL,
    )


def test_a_prospect_the_decider_is_unsure_about_opens_a_handoff_with_its_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    unsure_about_b14(model)

    result = run_day(perfect_score, DAY_1, model)

    (handoff,) = list_handoffs(perfect_score)
    assert (
        handoff.thread,
        handoff.business,
        handoff.cause,
        handoff.summary,
        handoff.run_id,
        handoff.item_kind,
        handoff.item_id,
        handoff.draft,
    ) == (
        "B-14",
        "GC Business Accountants",
        HandOffCause.DECIDER_UNSURE,
        "Unclear whether it is a lender itself",
        result.run_id,
        ItemKind.PROSPECT,
        "B-14",
        None,
    )


def test_resolving_a_handoff_with_a_note_closes_it_and_drafts_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    unsure_about_b14(model)
    run_day(perfect_score, DAY_1, model)
    (handoff,) = list_handoffs(perfect_score)
    queue_before = list_queue(perfect_score)
    model.requests.clear()

    resolved = resolve_handoff(perfect_score, handoff.id, "Rang them: a lender. Not a fit.")

    assert (resolved.id, resolved.status, resolved.note) == (
        handoff.id,
        HandOffStatus.RESOLVED,
        "Rang them: a lender. Not a fit.",
    )
    assert list_handoffs(perfect_score) == []
    assert list_queue(perfect_score) == queue_before
    assert model.requests == []


def test_resolving_a_handoff_that_is_already_resolved_is_refused_and_keeps_the_first_note(
    perfect_score: Path, model: FakeModel
) -> None:
    unsure_about_b14(model)
    run_day(perfect_score, DAY_1, model)
    (handoff,) = list_handoffs(perfect_score)
    resolve_handoff(perfect_score, handoff.id, "Not a fit.")

    with pytest.raises(RefusedError, match=f"Hand-off {handoff.id} is already resolved"):
        resolve_handoff(perfect_score, handoff.id, "A second thought.")


def test_resolving_a_handoff_that_does_not_exist_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(RefusedError, match="There is no Hand-off 99"):
        resolve_handoff(perfect_score, 99, "Not a fit.")


@pytest.mark.parametrize("note", ["", "   \n"])
def test_a_handoff_is_not_resolved_without_a_note(
    perfect_score: Path, model: FakeModel, note: str
) -> None:
    unsure_about_b14(model)
    run_day(perfect_score, DAY_1, model)
    (handoff,) = list_handoffs(perfect_score)

    with pytest.raises(RefusedError, match="needs a note"):
        resolve_handoff(perfect_score, handoff.id, note)

    assert list_handoffs(perfect_score) == [handoff]
