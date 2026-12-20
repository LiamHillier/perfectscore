"""Runs on the dashboard's API: every run with its figures, and what one run decided and why,
over the same core functions as the command line."""

import shutil
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from outreach import Model, approve_all, list_handoffs, run_day
from outreach.api import Clock, create_app, get_clock, get_model
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.conftest import CLIENTS
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
CLIENT = "/api/clients/perfect-score"
B02 = "hello@northsidefinance.example"


@pytest.fixture
def api(perfect_score: Path, model: FakeModel) -> Iterator[TestClient]:
    """The API serving the temporary Perfect Score folder, with its clock stopped and the fake
    model in place of the real one."""
    app = create_app(perfect_score.parent)

    def stopped_clock() -> Clock:
        return lambda: APPROVED_AT

    def fake_model() -> Model:
        return model

    app.dependency_overrides[get_clock] = stopped_clock
    app.dependency_overrides[get_model] = fake_model
    with TestClient(app) as client:
        yield client


@pytest.fixture
def three_runs(perfect_score: Path, model: FakeModel) -> None:
    """The brief's three runs: Day 1 approved, Day 2, then Day 2 again without the Fact sheet."""
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    (perfect_score / "fact-sheet.csv").unlink()
    run_day(perfect_score, DAY_2, model)


def by_item(decisions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["decision"]["item_id"]: row for row in decisions}


def test_every_run_is_listed_with_what_it_read_decided_and_cost(
    api: TestClient, three_runs: None
) -> None:
    log = api.get(f"{CLIENT}/runs").json()

    day_1, day_2, stopped = log["runs"]
    assert (day_1["run_date"], day_1["status"]) == ("2026-12-21", "completed")
    assert (day_1["prospects_read"], day_1["replies_read"]) == (14, 0)
    assert day_1["outcomes"] == {"draft": 6, "skip": 8}
    assert [(u["role"], u["model"], u["calls"]) for u in day_1["usage"]] == [
        ("decider", "fake-decider", 6),
        ("writer", "fake-writer", 6),
        ("reviewer", "fake-reviewer", 6),
    ]
    assert (day_1["usage"][0]["input_tokens"], day_1["usage"][0]["cost_usd"]) == (600, 1.5)
    assert (day_2["run_date"], day_2["prospects_read"], day_2["replies_read"]) == (
        "2026-12-22",
        2,
        5,
    )
    assert day_2["outcomes"]["draft and hand off"] == 1
    assert (stopped["run_date"], stopped["status"], stopped["usage"]) == (
        "2026-12-22",
        "stopped",
        [],
    )
    assert log["outside_runs"] == []


def test_a_stopped_run_carries_its_alert_and_the_path_of_the_alert_file(
    api: TestClient, three_runs: None, perfect_score: Path
) -> None:
    stopped = api.get(f"{CLIENT}/runs").json()["runs"][-1]

    alert = stopped["alert"]
    assert (Path(alert["path"]), alert["cause"]) == (
        perfect_score / "fact-sheet.csv",
        "file is missing",
    )
    assert Path(alert["file"]).parent == perfect_score / "alerts"
    assert Path(alert["file"]).is_file()
    assert api.get(f"{CLIENT}/runs/{stopped['run_id']}/decisions").json() == []


def test_drafting_from_guidance_is_costed_on_its_own_line_outside_the_runs(
    api: TestClient, three_runs: None, perfect_score: Path, model: FakeModel
) -> None:
    shutil.copy(CLIENTS / "perfect-score" / "fact-sheet.csv", perfect_score)
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    api.post(f"{CLIENT}/handoffs/{call_back.id}/draft", json={"guidance": "Yes, Tuesday."})

    outside = api.get(f"{CLIENT}/runs").json()["outside_runs"]

    assert [(u["role"], u["calls"], u["cost_usd"]) for u in outside] == [
        ("writer", 1, 0.25),
        ("reviewer", 1, 0.25),
    ]


def test_a_runs_decisions_each_say_which_thread_the_business_name_opens(
    api: TestClient, three_runs: None
) -> None:
    day_1, day_2, _ = api.get(f"{CLIENT}/runs").json()["runs"]

    first = by_item(api.get(f"{CLIENT}/runs/{day_1['run_id']}/decisions").json())
    second = by_item(api.get(f"{CLIENT}/runs/{day_2['run_id']}/decisions").json())

    assert len(first) == 14
    b04 = first["B-04"]
    assert (b04["decision"]["outcome"], b04["decision"]["rule"], b04["thread"]) == (
        "draft",
        "Passed all rules",
        "B-04",
    )
    assert {"name": "suburb", "value": "Burleigh Heads"} in b04["fields"]
    assert "notes" not in [field["name"] for field in b04["fields"]]
    assert b04["received_at"] is None
    assert (first["B-05"]["decision"]["outcome"], first["B-05"]["thread"]) == ("skip", None)
    assert first["B-10"]["thread"] == "B-03"
    assert second["B-16"]["thread"] == "B-01"
    reply = second["B-01 2026-12-21T13:20+10:00"]
    assert (reply["decision"]["outcome"], reply["thread"], reply["fields"]) == (
        "draft and hand off",
        "B-01",
        [],
    )
    assert reply["received_at"] == "2026-12-21T13:20:00+10:00"
    change = second["2026-12-22 Booking time"]
    assert (change["decision"]["outcome"], change["thread"]) == ("fact changed", None)


def test_reading_the_decisions_of_a_run_that_does_not_exist_is_not_found(
    api: TestClient, three_runs: None
) -> None:
    response = api.get(f"{CLIENT}/runs/99/decisions")

    assert response.status_code == 404
    assert response.json() == {"detail": "there is no run 99"}


def test_a_deferred_item_says_which_roles_call_failed(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    model.fail(Role.WRITER, "overloaded", matching=B02)
    run_day(perfect_score, DAY_1, model)
    [run] = api.get(f"{CLIENT}/runs").json()["runs"]

    b02 = by_item(api.get(f"{CLIENT}/runs/{run['run_id']}/decisions").json())["B-02"]

    assert run["status"] == "completed with deferred items"
    assert (b02["decision"]["outcome"], b02["decision"]["rule"]) == ("deferred", "Model error")
    assert (b02["decision"]["role"], b02["decision"]["reason"]) == ("writer", "overloaded")
    assert b02["thread"] is None
