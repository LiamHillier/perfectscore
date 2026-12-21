"""One dashboard for every Client in the clients folder: the API lists them, and resolves each
Client it is asked about in the folder, through FastAPI's test client."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import run_day
from outreach.api import create_app
from tests.conftest import day_1_model
from tests.made_up_client import DAY_1 as TIDEWATER_DAY_1
from tests.made_up_client import make_tidewater, tidewater_model

PERFECT_SCORE_DAY_1 = date(2026, 12, 21)


@pytest.fixture
def both(clients_dir: Path) -> Path:
    """A clients folder holding Perfect Score and the made-up second Client, Tidewater."""
    make_tidewater(clients_dir)
    return clients_dir


@pytest.fixture
def api(both: Path) -> Iterator[TestClient]:
    with TestClient(create_app(both)) as client:
        yield client


def test_every_client_in_the_clients_folder_is_listed_by_name_with_its_short_line(
    api: TestClient,
) -> None:
    listed = api.get("/api/clients").json()

    assert listed["clients"] == [
        {
            "client": "perfect-score",
            "name": "Perfect Score",
            "tagline": "ACL 562270",
            "problem": None,
        },
        {"client": "tidewater", "name": "Tidewater Home Loans", "tagline": None, "problem": None},
    ]


def test_a_client_whose_identity_file_fails_is_listed_by_its_folder_with_why(
    both: Path, api: TestClient
) -> None:
    identity = both / "tidewater" / "identity.toml"
    identity.write_text('name = "Tidewater Home Loans"\n', encoding="utf-8")

    [_, tidewater] = api.get("/api/clients").json()["clients"]

    assert tidewater["client"] == tidewater["name"] == "tidewater"
    assert tidewater["tagline"] is None
    assert tidewater["problem"].startswith("identity.toml: ")
    assert "sender_name" in tidewater["problem"]


def test_a_client_added_to_the_clients_folder_while_the_server_runs_is_listed_and_served(
    clients_dir: Path,
) -> None:
    with TestClient(create_app(clients_dir)) as api:
        before = api.get("/api/clients").json()["clients"]
        make_tidewater(clients_dir)
        after = api.get("/api/clients").json()["clients"]
        tidewater = api.get("/api/clients/tidewater/setup")

    assert [listed["client"] for listed in before] == ["perfect-score"]
    assert [listed["client"] for listed in after] == ["perfect-score", "tidewater"]
    assert tidewater.status_code == 200
    assert tidewater.json()["identity"]["name"] == "Tidewater Home Loans"


def test_the_dashboard_opens_on_the_first_client_by_name_unless_serve_named_one(
    both: Path,
) -> None:
    with TestClient(create_app(both)) as api:
        first = api.get("/api/clients").json()["opens_on"]
    with TestClient(create_app(both, opens_on="tidewater")) as api:
        named = api.get("/api/clients").json()["opens_on"]

    assert (first, named) == ("perfect-score", "tidewater")


def test_with_no_client_in_the_clients_folder_the_dashboard_opens_on_none(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(tmp_path)) as api:
        listed = api.get("/api/clients").json()

    assert listed == {"clients": [], "opens_on": None}


def test_each_clients_threads_are_its_own(both: Path, api: TestClient) -> None:
    run_day(both / "perfect-score", PERFECT_SCORE_DAY_1, day_1_model())
    run_day(both / "tidewater", TIDEWATER_DAY_1, tidewater_model())

    perfect_score = api.get("/api/clients/perfect-score/threads").json()
    tidewater = api.get("/api/clients/tidewater/threads").json()

    assert [row["business"]["thread"] for row in perfect_score] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert [row["business"]["thread"] for row in tidewater] == ["T-101", "T-102", "T-108"]
    assert api.get("/api/clients/tidewater/threads/B-01").status_code == 404


def test_a_client_the_clients_folder_does_not_hold_is_not_found_with_why(
    both: Path, api: TestClient
) -> None:
    (both / "not-a-client").mkdir()

    for name in ("nobody", "not-a-client"):
        response = api.get(f"/api/clients/{name}/threads")

        assert response.status_code == 404
        assert response.json() == {"detail": f"there is no Client {name} in the clients folder"}


@pytest.mark.parametrize(
    "name",
    [
        "%2E%2E",  # ..
        "..%5Cclients%5Cperfect-score",  # ..\clients\perfect-score: Perfect Score, by a path
        "perfect-score%5C..%5Ctidewater",
        "%2E",
    ],
)
def test_a_name_that_would_leave_the_clients_folder_is_refused(api: TestClient, name: str) -> None:
    response = api.get(f"/api/clients/{name}/threads")

    assert response.status_code == 400
    assert "is not a Client's name" in response.json()["detail"]
