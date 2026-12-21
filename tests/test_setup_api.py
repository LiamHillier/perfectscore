"""The setup screen's API, through FastAPI's test client: read fresh, written only through the
saves of each part (the rules, identity and Skill here; the data files have their own tests),
and no secrets."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import run_day
from outreach.api import create_app, get_handoff_opener, get_model
from tests.fakes.held import HeldModel, Running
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
        "reason": "Postcode {value} is outside the area",
        "withdraws_queued_draft": True,
    }
    assert setup["rules"]["field_rules"][4]["value"] is None
    assert setup["rules"]["columns"][:3] == [
        {"field": "id", "column": "biz_id"},
        {"field": "business", "column": "business"},
        {"field": "type", "column": "type"},
    ]
    assert setup["rules"]["first_email_leaves_out"] == ["Booking time"]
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


# --- Saving the rules, the identity and the Skill ---------------------------------------------


def test_a_field_rule_saved_is_written_to_the_rules_file_and_read_back(
    api: TestClient, perfect_score: Path
) -> None:
    rules = api.get(SETUP).json()["rules"]
    rules["field_rules"][3]["value"] = ["4000-4399", "2485-2486"]
    rules["field_rules"].insert(0, rules["field_rules"].pop(6))

    response = api.post(f"{SETUP}/rules", json=rules)

    assert response.status_code == 204
    assert api.get(SETUP).json()["rules"] == rules
    text = (perfect_score / "rules.toml").read_text(encoding="utf-8")
    assert 'value = ["4000-4399", "2485-2486"]' in text
    assert text.index('name = "Still trading"') < text.index('name = "Not a competitor"')


def test_a_rule_the_run_would_stop_on_is_refused_with_the_runs_message(
    api: TestClient, perfect_score: Path
) -> None:
    rules = api.get(SETUP).json()["rules"]
    rules["field_rules"][6]["value"] = ["active", "trading"]
    before = _files(perfect_score)

    response = api.post(f"{SETUP}/rules", json=rules)

    assert response.status_code == 422
    cause = "field rule 'Still trading': 'equals' needs a single value"
    assert response.json() == {
        "detail": f"rules.toml: {cause}",
        "path": "rules.toml",
        "cause": cause,
    }
    assert _files(perfect_score) == before


def test_a_refused_save_names_the_file_from_inside_the_clients_folder(
    api: TestClient, perfect_score: Path
) -> None:
    rules = api.get(SETUP).json()["rules"]
    rules["columns"].append({"field": "distance", "column": "distance_km"})

    response = api.post(f"{SETUP}/rules", json=rules)

    assert response.status_code == 422
    assert response.json() == {
        "detail": "inbox/2026-12-21/prospects.csv: no column 'distance_km'",
        "path": "inbox/2026-12-21/prospects.csv",
        "cause": "no column 'distance_km'",
    }
    assert str(perfect_score) not in response.text


def test_a_file_a_run_would_stop_on_is_shown_as_text_and_fixed_as_text(
    api: TestClient, perfect_score: Path
) -> None:
    rules_file = perfect_score / "rules.toml"
    as_supplied = rules_file.read_text(encoding="utf-8")
    broken = as_supplied.replace('biz_id"', "biz_id", 1)
    rules_file.write_text(broken, encoding="utf-8")
    [problem] = api.get(SETUP).json()["problems"]
    assert (problem["part"], problem["text"]) == ("rules", broken)

    still_broken = api.post(f"{SETUP}/text", json={"part": "rules", "text": broken})
    fixed = api.post(f"{SETUP}/text", json={"part": "rules", "text": as_supplied})

    assert still_broken.status_code == 422
    assert still_broken.json()["cause"] == problem["cause"]
    assert fixed.status_code == 204
    assert api.get(SETUP).json()["problems"] == []


def test_the_identity_and_skill_saved_are_written_and_read_back(
    api: TestClient, perfect_score: Path
) -> None:
    identity = {**api.get(SETUP).json()["identity"], "sign_off": "Regards,\nThe team"}
    skill = {**api.get(SETUP).json()["skill"], "body": "# Tone\n\nPlain and short."}

    saved_identity = api.post(f"{SETUP}/identity", json=identity)
    saved_skill = api.post(f"{SETUP}/skill", json=skill)

    assert (saved_identity.status_code, saved_skill.status_code) == (204, 204)
    setup = api.get(SETUP).json()
    assert (setup["identity"], setup["skill"]) == (identity, skill)
    assert (
        (perfect_score / "SKILL.md")
        .read_text(encoding="utf-8")
        .endswith("---\n\n# Tone\n\nPlain and short.\n")
    )


def test_an_identity_with_a_blank_line_is_refused_with_the_runs_message(
    api: TestClient, perfect_score: Path
) -> None:
    identity = {**api.get(SETUP).json()["identity"], "first_email_subject": ""}

    response = api.post(f"{SETUP}/identity", json=identity)

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "identity.toml: first_email_subject: String should have at least 1 character"
    )


def test_a_save_while_a_run_is_going_is_refused(perfect_score: Path, model: FakeModel) -> None:
    held = HeldModel(model)
    app = create_app(perfect_score.parent)
    app.dependency_overrides[get_model] = lambda: held
    app.dependency_overrides[get_handoff_opener] = lambda: None
    with TestClient(app) as api:
        rules = api.get(SETUP).json()["rules"]
        running = Running(lambda: api.post("/api/clients/perfect-score/simulation/run-next"))
        held.wait_until_asked()
        try:
            refused = api.post(f"{SETUP}/rules", json=rules)
        finally:
            held.let_go()
        assert running.result().status_code == 200

    assert refused.status_code == 409
    assert refused.json() == {"detail": "The run of 2026-12-21 is still going; wait until it ends"}


# --- Read fresh, changed only through each part's save, and no secrets -------------------------


def test_the_setup_is_only_read_and_each_part_is_written_by_its_own_save(api: TestClient) -> None:
    paths = api.get("/openapi.json").json()["paths"]

    setup_writes = {
        (path, method)
        for path, operations in paths.items()
        for method in operations
        if method != "get"
        and path.startswith("/api/clients/{client}/setup")
        # Placing pasted days only reads: it is posted because the days can be long.
        and path != "/api/clients/{client}/setup/inbox/place"
    }

    assert set(paths["/api/clients/{client}/setup"]) == {"get"}
    assert setup_writes == {
        ("/api/clients/{client}/setup/identity", "post"),
        ("/api/clients/{client}/setup/inbox", "post"),
        ("/api/clients/{client}/setup/inbox/{run_date}", "post"),
        ("/api/clients/{client}/setup/rules", "post"),
        ("/api/clients/{client}/setup/skill", "post"),
        ("/api/clients/{client}/setup/text", "post"),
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
