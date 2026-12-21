"""New Client's API, through FastAPI's test client: reviewing a Brief and the Brief reader's
proposal write nothing, and creating a Client makes its folder through the core or refuses with
every failing part."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from outreach import read_setup
from outreach.api import create_app, get_brief_reader
from outreach.model import Role
from tests.fakes.model import FakeModel
from tests.test_brief_reader import reading_of

REPO = Path(__file__).resolve().parents[1]
BRIEF = REPO / "docs" / "reference" / "brief.md"


@pytest.fixture
def api(clients_dir: Path) -> Iterator[TestClient]:
    with TestClient(create_app(clients_dir)) as client:
        yield client


def test_a_brief_is_reviewed_by_code_and_nothing_is_written(
    api: TestClient, clients_dir: Path
) -> None:
    before = files_in(clients_dir)

    response = api.post("/api/briefs/review", json={"text": BRIEF.read_text(encoding="utf-8")})

    assert response.status_code == 200
    review = response.json()
    client = review["client"]
    assert [(f["file"], f["day"], f["run_date"]) for f in client["inbox"]] == [
        ("business list", 1, "2026-12-21"),
        ("business list", 2, "2026-12-22"),
        ("fact changes", 2, "2026-12-22"),
        ("replies", 2, "2026-12-22"),
    ]
    assert client["do_not_contact_list"] == "email_domain,added\nredcliffecars.example,2026-10-14\n"
    assert client["rules"]["columns"] == [
        {"field": "id", "column": ""},
        {"field": "business", "column": ""},
        {"field": "email", "column": ""},
    ]
    assert (review["unplaced"], review["notices"], review["usage"]) == ([], [], None)
    assert files_in(clients_dir) == before


def test_later_days_are_placed_from_the_day_after_the_last_and_nothing_is_written(
    api: TestClient, clients_dir: Path
) -> None:
    fragment = "DAY 3 REPLIES\nthread,received_at,message\nB-09,2026-12-23T08:15+10:00,Hi.\n"
    before = files_in(clients_dir)

    response = api.post("/api/clients/perfect-score/setup/inbox/place", json={"text": fragment})

    placed = response.json()
    assert [(f["file"], f["day"], f["run_date"]) for f in placed["files"]] == [
        ("replies", 3, "2026-12-23")
    ]
    assert (placed["not_saved"], placed["problems"]) == ([], [])
    assert files_in(clients_dir) == before


def test_the_brief_reader_proposes_the_rules_identity_and_skill_and_nothing_is_written(
    clients_dir: Path, perfect_score: Path
) -> None:
    model = FakeModel()
    model.script(Role.BRIEF_READER, reading_of(read_setup(perfect_score)))
    app = create_app(clients_dir)
    app.dependency_overrides[get_brief_reader] = lambda: model
    before = files_in(clients_dir)

    with TestClient(app) as api:
        response = api.post("/api/briefs/propose", json={"text": BRIEF.read_text("utf-8")})

    assert response.status_code == 200
    proposal = response.json()
    by_code = api_review(clients_dir)
    # The data is never the model's: it comes from splitting the Brief.
    for data in ("fact_sheet", "do_not_contact_list", "inbox"):
        assert proposal["client"][data] == by_code["client"][data]
    assert proposal["client"]["identity"]["name"] == "Perfect Score"
    assert proposal["client"]["rules"]["field_rules"][3]["value"] == ["4000-4299", "2485-2486"]
    assert proposal["usage"] == {
        "model": "fake-brief_reader",
        "input_tokens": 100,
        "output_tokens": 20,
        "cost_usd": 0.25,
    }
    assert proposal["problems"] == []
    assert files_in(clients_dir) == before


def api_review(clients_dir: Path) -> dict[str, Any]:
    """The brief's review by code, from the API."""
    with TestClient(create_app(clients_dir)) as api:
        review: dict[str, Any] = api.post(
            "/api/briefs/review", json={"text": BRIEF.read_text("utf-8")}
        ).json()
    return review


def test_with_no_brief_reader_settings_the_proposal_is_refused_with_the_reason(
    clients_dir: Path, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=sk-test\nDECIDER_MODEL=d\n", encoding="utf-8")

    with TestClient(create_app(clients_dir, env_file=env_file)) as api:
        response = api.post("/api/briefs/propose", json={"text": BRIEF.read_text("utf-8")})

    assert response.status_code == 503
    assert response.json()["detail"] == (
        f"{env_file}: no value for BRIEF_READER_MODEL, BRIEF_READER_INPUT_USD_PER_MTOK, "
        "BRIEF_READER_OUTPUT_USD_PER_MTOK"
    )


def test_a_brief_reader_with_no_usable_answer_is_refused_with_the_reason(
    clients_dir: Path,
) -> None:
    model = FakeModel()
    model.fail(Role.BRIEF_READER, "the Brief reader gave no usable answer: it refused")
    app = create_app(clients_dir)
    app.dependency_overrides[get_brief_reader] = lambda: model

    with TestClient(app) as api:
        response = api.post("/api/briefs/propose", json={"text": BRIEF.read_text("utf-8")})

    assert response.status_code == 502
    assert response.json() == {"detail": "the Brief reader gave no usable answer: it refused"}


def test_a_client_is_created_from_its_parts_and_listed(api: TestClient) -> None:
    response = api.post("/api/clients", json=harbour_bakery())

    assert response.status_code == 201
    assert response.json() == {
        "client": "harbour-bakery",
        "name": "Harbour Bakery",
        "tagline": None,
        "problem": None,
    }
    listed = [each["client"] for each in api.get("/api/clients").json()["clients"]]
    assert listed == ["harbour-bakery", "perfect-score"]
    setup = api.get("/api/clients/harbour-bakery/setup").json()
    assert setup["problems"] == []
    assert setup["rules"]["field_rules"][0]["name"] == "Local"
    files = api.get("/api/clients/harbour-bakery/setup/files").json()
    assert [day["run_date"] for day in files["inbox_days"]] == ["2027-01-05"]
    assert api.get("/api/clients/harbour-bakery/simulation").json()["next_date"] == "2027-01-05"


def test_a_client_with_a_failing_part_is_refused_with_every_part_and_nothing_is_written(
    api: TestClient, clients_dir: Path
) -> None:
    broken = harbour_bakery()
    broken["folder"] = "perfect-score"
    broken["skill"]["name"] = "Harbour Bakery"
    broken["inbox"][0]["run_date"] = None
    before = files_in(clients_dir)

    response = api.post("/api/clients", json=broken)

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "Not created: The clients folder already has perfect-score: give the new Client "
            "another name (and 2 more)"
        ),
        "problems": [
            {
                "part": "folder",
                "cause": (
                    "The clients folder already has perfect-score: give the new Client another name"
                ),
                "file": None,
                "inbox_file": None,
            },
            {
                "part": "skill",
                "cause": "the frontmatter needs a name of lower-case letters, digits and hyphens",
                "file": "SKILL.md",
                "inbox_file": None,
            },
            {
                "part": "inbox",
                "cause": "It has no date: give the date it arrives on",
                "file": None,
                "inbox_file": 0,
            },
        ],
    }
    assert files_in(clients_dir) == before


def test_a_new_client_is_checked_as_create_checks_it_and_nothing_is_written(
    api: TestClient, clients_dir: Path
) -> None:
    unmapped = harbour_bakery()
    unmapped["rules"]["columns"][3]["column"] = "post code"
    before = files_in(clients_dir)

    good = api.post("/api/clients/check", json=harbour_bakery())
    checked = api.post("/api/clients/check", json=unmapped)

    assert (good.status_code, good.json()) == (200, [])
    assert checked.status_code == 200
    assert checked.json() == [
        {
            "part": "rules",
            "cause": "no column 'post code'",
            "file": "inbox/2027-01-05/prospects.csv",
            "inbox_file": None,
        },
        {
            "part": "inbox",
            "cause": "no column 'post code'",
            "file": "inbox/2027-01-05/prospects.csv",
            "inbox_file": 0,
        },
    ]
    assert files_in(clients_dir) == before


def harbour_bakery() -> dict[str, Any]:
    """A new Client's parts as New Client sends them."""
    return {
        "folder": "harbour-bakery",
        "identity": {
            "name": "Harbour Bakery",
            "sender_name": "The Harbour Bakery team",
            "sign_off": "Warm regards,\nHarbour Bakery",
            "unsubscribe_line": "Reply stop and we will not write again.",
            "first_email_subject": "Fresh bread for your cafe",
            "tagline": "",
        },
        "skill": {
            "name": "harbour-bakery",
            "description": "How Harbour Bakery writes to cafes.",
            "body": "Write warmly and briefly.",
        },
        "rules": {
            "columns": [
                {"field": "id", "column": "id"},
                {"field": "business", "column": "name"},
                {"field": "email", "column": "email"},
                {"field": "postcode", "column": "postcode"},
            ],
            "field_rules": [
                {
                    "name": "Local",
                    "field": "postcode",
                    "operator": "in ranges",
                    "value": ["2000-2099"],
                    "reason": "Postcode {value} is too far",
                    "withdraws_queued_draft": True,
                }
            ],
            "judgement_rules": ["Skip a business that bakes its own bread."],
            "first_email_leaves_out": [],
            "handoff_topics": ["prices"],
            "stop_keywords": ["stop"],
            "promise_wording": ["we guarantee"],
        },
        "fact_sheet": "fact,detail\nDelivery,Every morning before 7.\n",
        "do_not_contact_list": "email_domain,added\n",
        "inbox": [
            {
                "run_date": "2027-01-05",
                "file": "business list",
                "text": "id,name,email,postcode\nH-1,Dock Cafe,hi@dock.example,2000\n",
            }
        ],
    }


def files_in(folder: Path) -> dict[str, bytes]:
    """Every file under a folder, by its path within it, with what it holds."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
