"""Simulating the days on the dashboard's API: run the next inbox date, run the last again without
the Fact sheet, and start over, each through the core's public interface, with the fake model in
place of the real one."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import HandOffOpener, Model, approve_all, list_runs, run_day
from outreach.api import Clock, create_app, get_clock, get_handoff_opener, get_model
from tests.answer_key import answer_day_2
from tests.fakes.held import HeldModel, Running
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
CLIENT = "/api/clients/perfect-score"
SIMULATION = f"{CLIENT}/simulation"


def serve(client_folder: Path, model: Model) -> TestClient:
    """The API for the folder with the clock stopped, the given model in place of the real one,
    and a run's Hand-offs opened directly."""
    app = create_app(client_folder.parent)

    def stopped_clock() -> Clock:
        return lambda: APPROVED_AT

    def given_model() -> Model:
        return model

    def directly() -> HandOffOpener | None:
        return None

    app.dependency_overrides[get_clock] = stopped_clock
    app.dependency_overrides[get_model] = given_model
    app.dependency_overrides[get_handoff_opener] = directly
    return TestClient(app)


@pytest.fixture
def api(perfect_score: Path, model: FakeModel) -> Iterator[TestClient]:
    with serve(perfect_score, model) as client:
        yield client


def test_the_simulation_lists_the_inbox_dates_and_says_which_is_next(api: TestClient) -> None:
    response = api.get(SIMULATION)

    assert response.status_code == 200
    assert response.json() == {
        "dates": ["2026-12-21", "2026-12-22"],
        "next_date": "2026-12-21",
        "running": None,
    }


def test_run_next_runs_day_1_then_day_2_and_then_there_is_no_next_date(
    api: TestClient, model: FakeModel
) -> None:
    day_1 = api.post(f"{SIMULATION}/run-next")

    assert day_1.status_code == 200
    assert {key: day_1.json()[key] for key in ("run_id", "run_date", "status", "alert")} == {
        "run_id": 1,
        "run_date": "2026-12-21",
        "status": "completed",
        "alert": None,
    }
    assert api.get(SIMULATION).json()["next_date"] == "2026-12-22"

    api.post(f"{CLIENT}/drafts/approve-all")
    answer_day_2(model)
    day_2 = api.post(f"{SIMULATION}/run-next")

    assert (day_2.json()["run_id"], day_2.json()["run_date"]) == (2, "2026-12-22")
    assert api.get(SIMULATION).json()["next_date"] is None

    again = api.post(f"{SIMULATION}/run-next")

    assert again.status_code == 409
    assert again.json() == {"detail": "Every inbox date has been run; the last was 2026-12-22"}


def test_run_again_without_the_fact_sheet_stops_with_its_alert_and_puts_the_file_back(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    fact_sheet = perfect_score / "fact-sheet.csv"
    as_supplied = fact_sheet.read_bytes()

    response = api.post(f"{SIMULATION}/run-again-without-fact-sheet")

    assert response.status_code == 200
    stopped = response.json()
    assert (stopped["run_id"], stopped["run_date"], stopped["status"]) == (
        3,
        "2026-12-22",
        "stopped",
    )
    assert (stopped["alert"]["path"], stopped["alert"]["cause"]) == (
        str(fact_sheet),
        "file is missing",
    )
    assert fact_sheet.read_bytes() == as_supplied


def test_start_over_clears_the_runs_and_the_outbox_and_leaves_the_clients_files_as_they_were(
    api: TestClient, perfect_score: Path
) -> None:
    as_supplied = every_file(perfect_score)
    api.post(f"{SIMULATION}/run-next")
    api.post(f"{CLIENT}/drafts/approve-all")

    response = api.post(f"{SIMULATION}/start-over")

    assert response.status_code == 204
    assert every_file(perfect_score) == as_supplied
    assert api.get(f"{CLIENT}/runs").json()["runs"] == []
    assert api.get(f"{CLIENT}/outbox").json() == []
    assert api.get(SIMULATION).json()["next_date"] == "2026-12-21"


def test_while_a_run_is_going_it_is_named_and_another_run_or_start_over_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    held = HeldModel(model)
    with serve(perfect_score, held) as api:
        first = Running(lambda: api.post(f"{SIMULATION}/run-next"))
        held.wait_until_asked()
        try:
            assert api.get(SIMULATION).json()["running"] == "2026-12-21"
            for action in ("run-next", "run-again-without-fact-sheet", "start-over"):
                refused = api.post(f"{SIMULATION}/{action}")
                assert refused.status_code == 409
                assert refused.json() == {
                    "detail": "The run of 2026-12-21 is still going; wait until it ends"
                }
        finally:
            held.let_go()
        assert first.result().json()["status"] == "completed"
        assert api.get(SIMULATION).json()["running"] is None


def test_with_no_model_settings_a_run_is_refused_with_the_reason_and_nothing_changes(
    perfect_score: Path, tmp_path: Path
) -> None:
    missing = tmp_path / "no-such-folder" / ".env"
    with TestClient(create_app(perfect_score.parent, env_file=missing)) as api:
        response = api.post(f"{SIMULATION}/run-next")

    assert response.status_code == 503
    assert response.json() == {
        "detail": f"{missing}: file is missing; copy .env.example to .env and fill it in"
    }
    assert list_runs(perfect_score) == []


def test_running_again_without_the_fact_sheet_needs_no_model_settings(
    perfect_score: Path, model: FakeModel, tmp_path: Path
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    missing = tmp_path / "no-such-folder" / ".env"

    with TestClient(create_app(perfect_score.parent, env_file=missing)) as api:
        response = api.post(f"{SIMULATION}/run-again-without-fact-sheet")

    assert response.status_code == 200
    assert (response.json()["run_id"], response.json()["status"]) == (3, "stopped")


def every_file(client_folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(client_folder).as_posix(): path.read_bytes()
        for path in sorted(client_folder.rglob("*"))
        if path.is_file()
    }
