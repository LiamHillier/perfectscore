"""The API's write endpoint for drafting from a Hand-off's Guidance, over the same core function
as the command line."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import HandOff, Model, approve_all, list_handoffs, list_queue, run_day
from outreach.api import Clock, create_app, get_clock, get_model
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
#: The time on the API's clock when a person drafts.
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
CLIENT = "/api/clients/perfect-score"
GUIDANCE = "We don't pay referral fees. We keep the review free for the customer instead."
ANSWER: dict[str, object] = {
    "body": (
        "Hello,\n\nPerfect Score offers a free credit file review. We don't pay referral fees; "
        "we keep the review free for your customer instead.\n\nThe Perfect Score team"
    ),
    "facts_used": ["Free review"],
}


@pytest.fixture
def api(perfect_score: Path, model: FakeModel) -> Iterator[TestClient]:
    """The API serving the temporary Perfect Score folder, with its clock stopped and the fake
    model in place of the real one."""
    app = create_app(perfect_score.parent)

    def stopped_clock() -> Clock:
        return lambda: DRAFTED_AT

    def fake_model() -> Model:
        return model

    app.dependency_overrides[get_clock] = stopped_clock
    app.dependency_overrides[get_model] = fake_model
    with TestClient(app) as client:
        yield client


@pytest.fixture
def fees(perfect_score: Path, model: FakeModel) -> HandOff:
    """Day 1 approved and Day 2 run as the answer key says: B-01's referral-fees Hand-off."""
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-01"]
    return handoff


def test_drafting_from_a_handoff_queues_the_draft_at_the_time_on_the_clock(
    api: TestClient, fees: HandOff, perfect_score: Path, model: FakeModel
) -> None:
    [waiting] = [draft for draft in list_queue(perfect_score) if draft.thread == "B-01"]
    model.script(Role.WRITER, ANSWER, matching=GUIDANCE)

    response = api.post(f"{CLIENT}/handoffs/{fees.id}/draft", json={"guidance": GUIDANCE})

    assert response.status_code == 200
    body = response.json()
    assert body["draft"]["status"] == "queued"
    assert body["draft"]["guidance"] == [{"handoff_id": fees.id, "text": GUIDANCE}]
    assert body["draft"]["written_at"] == "2026-12-22T14:00:00+10:00"
    assert body["replaced"]["id"] == waiting.id
    assert body["replaced"]["status"] == "withdrawn"
    [written] = [
        d
        for d in api.get(f"{CLIENT}/threads/B-01").json()["drafts"]
        if d["draft"]["id"] == body["draft"]["id"]
    ]
    assert written["draft"] == body["draft"]
    assert written["run_date"] is None


def test_a_draft_that_fails_its_checks_is_returned_failed_and_queues_nothing(
    api: TestClient, fees: HandOff, perfect_score: Path, model: FakeModel
) -> None:
    queue_before = list_queue(perfect_score)
    promise = {**ANSWER, "body": "Hello,\n\nWe guarantee approval.\n\nThe Perfect Score team"}
    model.script(Role.WRITER, promise, matching="Promise approval.")

    response = api.post(
        f"{CLIENT}/handoffs/{fees.id}/draft", json={"guidance": "Promise approval."}
    )

    assert response.status_code == 200
    assert response.json()["draft"]["status"] == "failed"
    assert response.json()["replaced"] is None
    assert list_queue(perfect_score) == queue_before


def test_a_refused_draft_is_a_conflict_with_its_reason(
    api: TestClient, fees: HandOff, perfect_score: Path, model: FakeModel
) -> None:
    (perfect_score / "fact-sheet.csv").unlink()
    model.requests.clear()

    response = api.post(f"{CLIENT}/handoffs/{fees.id}/draft", json={"guidance": GUIDANCE})

    assert response.status_code == 409
    assert "fact-sheet.csv: file is missing" in response.json()["detail"]
    assert model.requests == []


def test_a_model_error_is_reported_and_changes_nothing(
    api: TestClient, fees: HandOff, perfect_score: Path, model: FakeModel
) -> None:
    queue_before = list_queue(perfect_score)
    model.fail(Role.WRITER, "overloaded", matching=GUIDANCE)

    response = api.post(f"{CLIENT}/handoffs/{fees.id}/draft", json={"guidance": GUIDANCE})

    assert response.status_code == 502
    assert "overloaded" in response.json()["detail"]
    assert list_queue(perfect_score) == queue_before


def test_without_model_settings_drafting_is_unavailable_and_says_why(
    perfect_score: Path, fees: HandOff, tmp_path: Path
) -> None:
    app = create_app(perfect_score.parent, env_file=tmp_path / "no-such.env")
    with TestClient(app) as api:
        response = api.post(f"{CLIENT}/handoffs/{fees.id}/draft", json={"guidance": GUIDANCE})

    assert response.status_code == 503
    assert "no-such.env: file is missing" in response.json()["detail"]
