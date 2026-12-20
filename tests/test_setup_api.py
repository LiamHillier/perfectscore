"""The setup screen's API, through FastAPI's test client: read fresh, written only through the
data files' saves, and no secrets."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import run_day
from outreach.api import create_app
from tests.fakes.model import FakeModel
from tests.made_up_client import make_tidewater

SETUP = "/api/clients/perfect-score/setup"


@pytest.fixture
def api(perfect_score: Path) -> Iterator[TestClient]:
    with TestClient(create_app(perfect_score.parent)) as client:
        yield client


def test_the_setup_is_read_for_the_named_client(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, date(2026, 12, 21), model)
    run_day(perfect_score, date(2026, 12, 22), model)

    response = api.get(SETUP)

    assert response.status_code == 200
    setup = response.json()
    assert setup["identity"]["name"] == "Perfect Score"
    assert setup["identity"]["tagline"] == "ACL 562270"
    assert setup["skill"]["name"] == "perfect-score-outreach"
    assert setup["rules"]["field_rules"][3] == {
        "name": "Service area",
        "field": "postcode",
        "operator": "in ranges",
        "value": ["4000-4299", "2485-2486"],
        "withdraws_queued_draft": True,
    }
    assert setup["rules"]["field_rules"][4]["value"] is None
    assert setup["rules"]["field_rules"][4]["withdraws_queued_draft"] is False
    assert setup["rules"]["handoff_topics"][0] == "referral fees"
    assert setup["guarantees"][0] == "A Business is never Claimed or Contacted twice."
    assert setup["fact_sheet"]["as_at"] == "2026-12-22"
    assert setup["fact_sheet"]["facts"][5] == {
        "name": "Booking time",
        "detail": "Free reviews are currently booked within 5 business days (was 2).",
        "changed_on": "2026-12-22",
        "was": "Free reviews are currently booked within 2 business days.",
    }
    assert [(row["domain"], row["source"], row["since"]) for row in setup["never_contact"]] == [
        ("redcliffecars.example", "do-not-contact list", "2026-10-14"),
        ("northsidefinance.example", "stop", "2026-12-22"),
    ]
    assert setup["problems"] == []


def test_a_rule_edited_in_the_clients_files_shows_on_the_next_read_with_no_restart(
    api: TestClient, perfect_score: Path
) -> None:
    before = api.get(SETUP).json()["rules"]["field_rules"][3]["value"]
    rules = perfect_score / "rules.toml"
    rules.write_text(
        rules.read_text(encoding="utf-8").replace('"4000-4299", ', '"4000-4399", '),
        encoding="utf-8",
    )

    after = api.get(SETUP).json()["rules"]["field_rules"][3]["value"]

    assert (before, after) == (["4000-4299", "2485-2486"], ["4000-4399", "2485-2486"])


def test_a_rules_file_that_fails_validation_is_reported_not_refused(
    api: TestClient, perfect_score: Path
) -> None:
    rules = perfect_score / "rules.toml"
    rules.write_text("[columns\n", encoding="utf-8")

    response = api.get(SETUP)

    assert response.status_code == 200
    setup = response.json()
    assert setup["rules"] is None
    [problem] = setup["problems"]
    assert problem["part"] == "rules"
    assert problem["path"] == str(rules)
    assert problem["cause"].startswith("not valid TOML: ")
    assert setup["identity"]["name"] == "Perfect Score"


def test_another_client_is_served_its_own_setup(tmp_path: Path) -> None:
    tidewater = make_tidewater(tmp_path)

    with TestClient(create_app(tidewater.parent)) as api:
        setup = api.get("/api/clients/tidewater/setup").json()

    assert setup["identity"]["name"] == "Tidewater Home Loans"
    assert setup["rules"]["handoff_topics"] == ["rates", "exclusivity"]
    assert "Perfect Score" not in str(setup)


# --- Read fresh, changed only through the data files' saves, and no secrets -------------------


def test_the_setup_is_only_read_and_only_its_data_files_are_written_on_the_api(
    api: TestClient,
) -> None:
    paths = api.get("/openapi.json").json()["paths"]

    setup_writes = {
        (path, method)
        for path, operations in paths.items()
        for method in operations
        if method != "get" and path.startswith("/api/clients/{client}/setup")
    }

    assert set(paths["/api/clients/{client}/setup"]) == {"get"}
    assert setup_writes == {
        ("/api/clients/{client}/setup/do-not-contact-list", "post"),
        ("/api/clients/{client}/setup/fact-sheet", "post"),
        ("/api/clients/{client}/setup/inbox/{run_date}", "post"),
    }


def test_reading_the_setup_changes_none_of_the_clients_files(
    api: TestClient, perfect_score: Path
) -> None:
    before = _files(perfect_score)

    api.get(SETUP)

    assert _files(perfect_score) == before


def test_no_secret_is_returned(
    api: TestClient, perfect_score: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoy = "sk-ant-decoy-0123456789"
    monkeypatch.setenv("ANTHROPIC_API_KEY", decoy)
    (perfect_score / ".env").write_text(f"ANTHROPIC_API_KEY={decoy}\n", encoding="utf-8")

    response = api.get(SETUP)

    assert decoy not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text
    assert set(response.json()) == {
        "identity",
        "skill",
        "rules",
        "guarantees",
        "fact_sheet",
        "never_contact",
        "problems",
    }


def _files(folder: Path) -> dict[str, bytes]:
    """The Client's own files, by path. Memory is the run's, not the Client's, so it is left out."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.name.startswith("memory.sqlite3")
    }
