"""New Client's API, through FastAPI's test client: splitting a Brief writes nothing, and creating
a Client makes its folder through the core or refuses with every failing part."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from outreach.api import create_app

REPO = Path(__file__).resolve().parents[1]
BRIEF = REPO / "docs" / "reference" / "brief.md"


@pytest.fixture
def api(clients_dir: Path) -> Iterator[TestClient]:
    with TestClient(create_app(clients_dir)) as client:
        yield client


def test_a_brief_is_split_and_nothing_is_written(api: TestClient, clients_dir: Path) -> None:
    before = files_in(clients_dir)

    response = api.post("/api/briefs/split", json={"text": BRIEF.read_text(encoding="utf-8")})

    assert response.status_code == 200
    split = response.json()
    assert [(b["kind"], b["day"], b["run_date"]) for b in split["blocks"]] == [
        ("business list", 1, "2026-12-21"),
        ("fact sheet", None, None),
        ("do-not-contact list", None, None),
        ("business list", 2, "2026-12-22"),
        ("fact changes", 2, "2026-12-22"),
        ("replies", 2, "2026-12-22"),
    ]
    assert split["blocks"][2] == {
        "kind": "do-not-contact list",
        "text": "email_domain,added\nredcliffecars.example,2026-10-14\n",
        "line": 116,
        "heading": "### Do-not-contact list",
        "day": None,
        "run_date": None,
    }
    assert split["unplaced"] == []
    assert files_in(clients_dir) == before


def test_a_fragment_s_undated_day_takes_the_date_given_to_start_from(api: TestClient) -> None:
    fragment = "DAY 3 REPLIES\nthread,received_at,message\nB-09,2026-12-23T08:15+10:00,Hi.\n"

    response = api.post("/api/briefs/split", json={"text": fragment, "undated_from": "2026-12-23"})

    assert [(b["day"], b["run_date"]) for b in response.json()["blocks"]] == [(3, "2026-12-23")]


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
