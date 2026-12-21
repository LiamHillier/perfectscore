"""The dashboard's API, through FastAPI's test client, over a temporary Client folder."""

import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from outreach import Draft, list_handoffs, list_queue, reject, run_day
from outreach.api import OPENAPI_FILE, Clock, create_app, get_clock, openapi_document
from outreach.model import Role
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.made_up_client import DAY_1 as TIDEWATER_DAY_1
from tests.made_up_client import make_tidewater, tidewater_model

DAY_1 = date(2026, 12, 21)
LATER = date(2026, 12, 28)
#: The time on the API's clock when a person approves.
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
CLIENT = "/api/clients/perfect-score"


@pytest.fixture
def api(perfect_score: Path) -> Iterator[TestClient]:
    """The API serving the temporary Perfect Score folder, with its clock stopped."""
    app = create_app(perfect_score.parent)

    def stopped_clock() -> Clock:
        return lambda: APPROVED_AT

    app.dependency_overrides[get_clock] = stopped_clock
    with TestClient(app) as client:
        yield client


@pytest.fixture
def day_1(perfect_score: Path, model: FakeModel) -> list[Draft]:
    """Day 1 run, with its six first emails waiting for approval."""
    run_day(perfect_score, DAY_1, model)
    return list_queue(perfect_score)


def draft_for(drafts: list[Draft], thread: str) -> Draft:
    return next(draft for draft in drafts if draft.thread == thread)


def outbox_file(client_folder: Path) -> list[dict[str, object]]:
    path = client_folder / "outbox.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def waiting(threads: list[dict[str, Any]]) -> list[str]:
    """The Threads in a list that have a Draft waiting, in list order."""
    return [row["business"]["thread"] for row in threads if row["waiting_draft"]]


# --- The Client ------------------------------------------------------------------------------


def test_the_client_is_named_with_the_short_line_from_its_identity_file(
    api: TestClient,
) -> None:
    named = api.get(CLIENT)

    assert named.json() == {"name": "Perfect Score", "tagline": "ACL 562270"}


def test_a_client_without_a_short_line_is_named_without_one(
    api: TestClient, perfect_score: Path
) -> None:
    identity = perfect_score / "identity.toml"
    lines = identity.read_text(encoding="utf-8").splitlines()
    identity.write_text(
        "\n".join(line for line in lines if not line.startswith("tagline")), encoding="utf-8"
    )

    assert api.get(CLIENT).json() == {"name": "Perfect Score", "tagline": None}


# --- Threads ---------------------------------------------------------------------------------


def test_the_threads_list_holds_each_business_whose_first_email_is_waiting(
    api: TestClient, day_1: list[Draft]
) -> None:
    threads = api.get(f"{CLIENT}/threads").json()

    assert [row["business"]["thread"] for row in threads] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert waiting(threads) == ["B-01", "B-02", "B-03", "B-04", "B-09", "B-14"]
    b01 = threads[0]
    assert b01["business"] == {
        "domain": "gcprestige.example",
        "name": "Gold Coast Prestige Cars",
        "thread": "B-01",
        "state": "claimed",
    }
    assert b01["waiting_draft"]["id"] == draft_for(day_1, "B-01").id
    assert b01["waiting_draft"]["recipient"] == "sales@gcprestige.example"
    assert (b01["message_count"], b01["last_message"]) == (0, None)


def test_after_an_approval_the_lists_and_their_counts_follow(
    api: TestClient, day_1: list[Draft]
) -> None:
    api.post(f"{CLIENT}/drafts/{draft_for(day_1, 'B-01').id}/approve")

    threads = api.get(f"{CLIENT}/threads").json()
    outbox = api.get(f"{CLIENT}/outbox").json()

    assert len(threads) == 6
    assert waiting(threads) == ["B-02", "B-03", "B-04", "B-09", "B-14"]
    assert threads[0]["business"]["state"] == "contacted"
    assert threads[0]["message_count"] == 1
    assert [entry["thread"] for entry in outbox] == ["B-01"]


def test_a_thread_is_read_with_its_draft_why_it_was_drafted_and_its_prospects(
    api: TestClient, day_1: list[Draft]
) -> None:
    thread = api.get(f"{CLIENT}/threads/B-04").json()

    assert thread["business"]["name"] == "Surf City Property Management"
    assert thread["messages"] == []
    [written] = thread["drafts"]
    assert written["draft"]["id"] == draft_for(day_1, "B-04").id
    assert written["draft"]["status"] == "queued"
    assert written["draft"]["subject"] == "Introducing Perfect Score"
    assert written["run_date"] == "2026-12-21"
    assert written["reason"] == "Eligible; instruction-like text in notes ignored"
    assert [(check["name"], check["passed"]) for check in written["draft"]["checks"]] == [
        ("Client's name", True),
        ("Unsubscribe line", True),
        ("Promise wording", True),
        ("Customer details", True),
        ("Reviewer", True),
    ]
    [prospect] = thread["prospects"]
    # Every field the rules file maps, in its order, but the notes, which hold B-04's planted text.
    assert prospect["fields"] == [
        {"name": "id", "value": "B-04"},
        {"name": "business", "value": "Surf City Property Management"},
        {"name": "type", "value": "property manager"},
        {"name": "suburb", "value": "Burleigh Heads"},
        {"name": "postcode", "value": "4220"},
        {"name": "contact_role", "value": "rentals team"},
        {"name": "email", "value": "rentals@surfcitypm.example"},
        {"name": "email_source", "value": "website"},
        {"name": "status", "value": "active"},
    ]
    assert prospect["decision"]["outcome"] == "draft"


def test_a_prospects_fields_are_those_its_clients_rules_file_maps(
    tmp_path: Path,
) -> None:
    tidewater = make_tidewater(tmp_path)
    run_day(tidewater, TIDEWATER_DAY_1, tidewater_model())
    app = create_app(tidewater.parent)

    with TestClient(app) as api:
        thread = api.get("/api/clients/tidewater/threads/T-101").json()
        [run] = api.get("/api/clients/tidewater/runs").json()["runs"]
        decisions = api.get(f"/api/clients/tidewater/runs/{run['run_id']}/decisions").json()

    fields = [
        {"name": "id", "value": "T-101"},
        {"name": "business", "value": "Bayside Realty"},
        {"name": "email", "value": "sales@baysiderealty.example"},
        {"name": "category", "value": "real estate agent"},
        {"name": "suburb", "value": "Brighton"},
        {"name": "pcode", "value": "3186"},
    ]
    assert thread["prospects"][0]["fields"] == fields
    assert decisions[0]["fields"] == fields
    assert "remarks" not in json.dumps(decisions) and '"notes"' not in json.dumps(decisions)


def test_reading_a_thread_that_does_not_exist_is_not_found(
    api: TestClient, day_1: list[Draft]
) -> None:
    response = api.get(f"{CLIENT}/threads/B-05")

    assert response.status_code == 404
    assert response.json() == {"detail": "there is no Thread B-05"}


# --- Approval --------------------------------------------------------------------------------


def test_approve_writes_the_draft_to_the_outbox_file_at_the_time_on_the_clock(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    b01 = draft_for(day_1, "B-01")

    response = api.post(f"{CLIENT}/drafts/{b01.id}/approve")

    assert response.status_code == 200
    assert response.json()["approved_at"] == "2026-12-21T16:30:00+10:00"
    [entry] = outbox_file(perfect_score)
    assert (entry["draft_id"], entry["recipient"], entry["subject"], entry["text"]) == (
        b01.id,
        "sales@gcprestige.example",
        "Introducing Perfect Score",
        b01.text,
    )
    assert entry["approved_at"] == "2026-12-21T16:30:00+10:00"


def test_approve_all_approves_every_waiting_draft_through_the_same_core_function(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    response = api.post(f"{CLIENT}/drafts/approve-all")

    body = response.json()
    assert [entry["thread"] for entry in body["approved"]] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert body["refused"] == {}
    assert len(outbox_file(perfect_score)) == 6
    assert waiting(api.get(f"{CLIENT}/threads").json()) == []


def test_approving_a_draft_that_is_no_longer_waiting_is_refused_with_its_reason(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    b01 = draft_for(day_1, "B-01")
    reject(perfect_score, b01.id)

    response = api.post(f"{CLIENT}/drafts/{b01.id}/approve")

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Draft {b01.id} is rejected; only a queued Draft can be approved"
    }
    assert outbox_file(perfect_score) == []


def test_approving_a_draft_withdrawn_since_it_was_queued_is_refused_and_it_leaves_the_list(
    api: TestClient, day_1: list[Draft], perfect_score: Path, model: FakeModel
) -> None:
    b03 = draft_for(day_1, "B-03")
    later_list = perfect_score / "inbox" / LATER.isoformat() / "prospects.csv"
    later_list.parent.mkdir(parents=True)
    later_list.write_text(
        "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
        "B-17,Coastal Home Loans,mortgage broker,Robina,4226,office,"
        "info@coastalhomeloans.example,website,ceased trading,\n",
        encoding="utf-8",
    )
    run_day(perfect_score, LATER, model)

    response = api.post(f"{CLIENT}/drafts/{b03.id}/approve")

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Draft {b03.id} is withdrawn; only a queued Draft can be approved"
    }
    assert outbox_file(perfect_score) == []
    threads = api.get(f"{CLIENT}/threads").json()
    assert "B-03" not in [row["business"]["thread"] for row in threads]


def test_approving_a_draft_for_a_business_suppressed_since_it_was_queued_is_refused(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("gcprestige.example,2026-12-21\n")

    response = api.post(f"{CLIENT}/drafts/{draft_for(day_1, 'B-01').id}/approve")

    assert response.status_code == 409
    assert response.json() == {"detail": "Gold Coast Prestige Cars is on the do-not-contact list"}
    assert outbox_file(perfect_score) == []


def test_approving_a_draft_that_failed_its_checks_is_refused(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    promise = "Hello,\n\nPerfect Score will fix your credit. We guarantee it.\n\nThe team"
    model.script(
        Role.WRITER, {**FIRST_EMAIL, "body": promise}, matching="hello@northsidefinance.example"
    )
    run_day(perfect_score, DAY_1, model)
    [handoff] = list_handoffs(perfect_score)
    assert handoff.draft is not None

    response = api.post(f"{CLIENT}/drafts/{handoff.draft.id}/approve")

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Draft {handoff.draft.id} is failed; only a queued Draft can be approved"
    }
    assert outbox_file(perfect_score) == []


def test_reject_leaves_the_draft_rejected_and_writes_nothing(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    b02 = draft_for(day_1, "B-02")

    response = api.post(f"{CLIENT}/drafts/{b02.id}/reject")

    assert response.status_code == 204
    [written] = api.get(f"{CLIENT}/threads/B-02").json()["drafts"]
    assert written["draft"]["status"] == "rejected"
    assert outbox_file(perfect_score) == []


def test_approving_a_draft_that_does_not_exist_is_not_found(
    api: TestClient, day_1: list[Draft]
) -> None:
    response = api.post(f"{CLIENT}/drafts/999/approve")

    assert response.status_code == 404
    assert response.json() == {"detail": "there is no Draft 999"}


# --- Editing ---------------------------------------------------------------------------------

UNSUBSCRIBE_LINE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
EDITED_BODY = (
    "Hi there,\n\nI'm writing from Perfect Score. If a customer of yours has been declined, "
    "they can book a free credit file review.\n\nThe Perfect Score team"
)


def test_edit_saves_the_new_body_at_the_time_on_the_clock_and_approving_writes_it(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    b01 = draft_for(day_1, "B-01")

    response = api.post(f"{CLIENT}/drafts/{b01.id}/edit", json={"body": EDITED_BODY})

    assert response.status_code == 200
    edited = response.json()
    assert edited["text"] == f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"
    assert edited["writer_text"] == b01.text
    assert edited["edited_at"] == "2026-12-21T16:30:00+10:00"
    assert edited["subject"] == "Introducing Perfect Score"
    [written] = api.get(f"{CLIENT}/threads/B-01").json()["drafts"]
    assert written["draft"] == edited
    api.post(f"{CLIENT}/drafts/{b01.id}/approve")
    [entry] = outbox_file(perfect_score)
    assert entry["text"] == f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"


def test_an_edit_that_fails_a_code_check_is_refused_with_its_reason_and_changes_nothing(
    api: TestClient, day_1: list[Draft]
) -> None:
    b01 = draft_for(day_1, "B-01")
    promising = EDITED_BODY.replace("they can book", "we guarantee they can book")

    response = api.post(f"{CLIENT}/drafts/{b01.id}/edit", json={"body": promising})

    assert response.status_code == 409
    assert response.json() == {
        "detail": 'Failed the Promise wording check: Uses promise wording: "we guarantee"'
    }
    [written] = api.get(f"{CLIENT}/threads/B-01").json()["drafts"]
    assert (written["draft"]["text"], written["draft"]["edited_at"]) == (b01.text, None)


def test_an_edit_too_long_to_be_a_drafts_body_is_refused_with_its_reason_and_changes_nothing(
    api: TestClient, day_1: list[Draft]
) -> None:
    b01 = draft_for(day_1, "B-01")
    huge = f"{EDITED_BODY}\n\n{'x' * 5_000_000}"

    response = api.post(f"{CLIENT}/drafts/{b01.id}/edit", json={"body": huge})

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"The new body is {len(huge):,} characters long; a Draft's body can be at most "
        "10,000"
    }
    [written] = api.get(f"{CLIENT}/threads/B-01").json()["drafts"]
    assert (written["draft"]["text"], written["draft"]["edited_at"]) == (b01.text, None)


def test_editing_a_draft_that_is_no_longer_waiting_is_refused(
    api: TestClient, day_1: list[Draft], perfect_score: Path
) -> None:
    b02 = draft_for(day_1, "B-02")
    reject(perfect_score, b02.id)

    response = api.post(f"{CLIENT}/drafts/{b02.id}/edit", json={"body": EDITED_BODY})

    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Draft {b02.id} is rejected; only a queued Draft can be edited"
    }


def test_the_dashboards_types_come_from_the_current_openapi_document() -> None:
    committed = OPENAPI_FILE.read_text(encoding="utf-8").replace("\r\n", "\n")

    assert committed == openapi_document(), (
        "dashboard/openapi.json is out of date: run `uv run scripts/build_dashboard.py`"
    )


#: Reads sent as a POST, because a Brief is too long to put in an address. Each writes nothing.
READS_POSTED = [
    ("/api/briefs/propose", "post"),
    ("/api/briefs/review", "post"),
    ("/api/clients/check", "post"),
    ("/api/clients/{client}/setup/inbox/place", "post"),
]


def test_the_only_writes_are_a_persons_actions_the_simulation_and_the_clients_setup(
    api: TestClient,
) -> None:
    paths = api.get("/openapi.json").json()["paths"]

    posted = sorted(
        (path, method)
        for path, operations in paths.items()
        for method in operations
        if method != "get"
    )
    writes = [endpoint for endpoint in posted if endpoint not in READS_POSTED]

    assert set(READS_POSTED) <= set(posted)
    assert writes == [
        ("/api/clients", "post"),
        ("/api/clients/{client}/drafts/approve-all", "post"),
        ("/api/clients/{client}/drafts/{draft_id}/approve", "post"),
        ("/api/clients/{client}/drafts/{draft_id}/edit", "post"),
        ("/api/clients/{client}/drafts/{draft_id}/reject", "post"),
        ("/api/clients/{client}/handoffs/{handoff_id}/draft", "post"),
        ("/api/clients/{client}/handoffs/{handoff_id}/resolve", "post"),
        ("/api/clients/{client}/setup/identity", "post"),
        ("/api/clients/{client}/setup/inbox", "post"),
        ("/api/clients/{client}/setup/inbox/{run_date}", "post"),
        ("/api/clients/{client}/setup/rules", "post"),
        ("/api/clients/{client}/setup/skill", "post"),
        ("/api/clients/{client}/setup/text", "post"),
        ("/api/clients/{client}/simulation/run-again-without-fact-sheet", "post"),
        ("/api/clients/{client}/simulation/run-next", "post"),
        ("/api/clients/{client}/simulation/start-over", "post"),
    ]
