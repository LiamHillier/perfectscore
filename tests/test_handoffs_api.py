"""Hand-offs on the dashboard's API: the Threads list and a Thread carry them, and a person closes
one with a note, over the same core functions as the command line."""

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
from tests.conftest import ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
CLIENT = "/api/clients/perfect-score"
B14_EMAIL = "partners@gcbizacc.example"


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
def day_2(perfect_score: Path, model: FakeModel) -> None:
    """Day 1 approved and Day 2 run as the answer key says."""
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)


def row(threads: list[dict[str, Any]], thread: str) -> dict[str, Any]:
    return next(each for each in threads if each["business"]["thread"] == thread)


# --- The Threads list ------------------------------------------------------------------------


def test_each_row_of_the_threads_list_carries_its_open_handoffs(
    api: TestClient, day_2: None
) -> None:
    threads = api.get(f"{CLIENT}/threads").json()

    [fees] = row(threads, "B-01")["handoffs"]
    assert (fees["cause"], fees["summary"], fees["status"]) == (
        "hand-off topic",
        "Whether Perfect Score pays referral fees",
        "open",
    )
    assert (fees["question"]["topic"], fees["question"]["quote"]) == (
        "referral fees",
        "do you pay referral fees?",
    )
    assert row(threads, "B-01")["waiting_draft"] is not None
    [call_back] = row(threads, "B-14")["handoffs"]
    assert call_back["question"]["topic"] == "call-backs"
    assert row(threads, "B-14")["waiting_draft"] is None
    assert row(threads, "B-03")["handoffs"] == []


def test_a_business_whose_first_email_failed_its_checks_is_listed_with_its_handoff(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    promise = "Hello,\n\nPerfect Score will fix your credit. We guarantee it.\n\nThe team"
    model.script(Role.WRITER, {**FIRST_EMAIL, "body": promise}, matching=B14_EMAIL)
    run_day(perfect_score, DAY_1, model)

    b14 = row(api.get(f"{CLIENT}/threads").json(), "B-14")

    assert (b14["business"]["state"], b14["waiting_draft"], b14["message_count"]) == (
        "claimed",
        None,
        0,
    )
    [failed] = b14["handoffs"]
    assert failed["cause"] == "draft check"
    assert failed["draft"]["status"] == "failed"
    assert failed["draft"]["text"].startswith(promise)


def test_a_prospect_the_decider_was_unsure_about_has_a_thread_of_its_own_with_its_handoff(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching=B14_EMAIL,
    )
    run_day(perfect_score, DAY_1, model)

    b14 = row(api.get(f"{CLIENT}/threads").json(), "B-14")
    thread = api.get(f"{CLIENT}/threads/B-14").json()

    assert b14["business"] == {
        "domain": "gcbizacc.example",
        "name": "GC Business Accountants",
        "thread": "B-14",
        "state": "new",
    }
    [unsure] = b14["handoffs"]
    assert (unsure["cause"], unsure["item_kind"]) == ("decider unsure", "prospect")
    assert thread["business"] == b14["business"]
    assert (thread["messages"], thread["drafts"]) == ([], [])
    [prospect] = thread["prospects"]
    assert {"name": "suburb", "value": "Surfers Paradise"} in prospect["fields"]
    assert prospect["decision"]["outcome"] == "hand off"
    assert [handoff["id"] for handoff in thread["handoffs"]] == [unsure["id"]]


def test_a_suppressed_businesss_thread_carries_the_stop_and_why(
    api: TestClient, day_2: None
) -> None:
    thread = api.get(f"{CLIENT}/threads/B-02").json()

    assert thread["business"]["state"] == "suppressed"
    assert thread["stop"] == {
        "domain": "northsidefinance.example",
        "business": "Northside Finance Brokers",
        "thread": "B-02",
        "suppressed_on": "2026-12-22",
        "reply": "B-02 2026-12-21T15:45+10:00",
        "rule": "Stop keyword",
        "reason": 'Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft',
    }
    assert api.get(f"{CLIENT}/threads/B-01").json()["stop"] is None


# --- Closing a Hand-off ----------------------------------------------------------------------

NOTE = "Called them on Tuesday; they will send customers our way."


def test_closing_a_handoff_with_a_note_resolves_it_and_drafts_nothing(
    api: TestClient, day_2: None, perfect_score: Path
) -> None:
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    outbox_before = (perfect_score / "outbox.jsonl").read_text(encoding="utf-8")

    response = api.post(f"{CLIENT}/handoffs/{call_back.id}/resolve", json={"note": NOTE})

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["note"]) == ("resolved", NOTE)
    assert row(api.get(f"{CLIENT}/threads").json(), "B-14")["handoffs"] == []
    thread = api.get(f"{CLIENT}/threads/B-14").json()
    [closed] = thread["handoffs"]
    assert (closed["id"], closed["status"], closed["note"]) == (call_back.id, "resolved", NOTE)
    assert [draft for draft in thread["drafts"] if draft["draft"]["status"] == "queued"] == []
    assert (perfect_score / "outbox.jsonl").read_text(encoding="utf-8") == outbox_before


def test_closing_a_handoff_needs_a_note(api: TestClient, day_2: None, perfect_score: Path) -> None:
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]

    response = api.post(f"{CLIENT}/handoffs/{call_back.id}/resolve", json={"note": "  "})

    assert response.status_code == 409
    assert response.json() == {"detail": f"Hand-off {call_back.id} needs a note to be resolved"}
    assert call_back in list_handoffs(perfect_score)


def test_closing_a_handoff_that_is_not_open_is_refused_with_its_reason(
    api: TestClient, day_2: None, perfect_score: Path
) -> None:
    [call_back] = [h for h in list_handoffs(perfect_score) if h.thread == "B-14"]
    api.post(f"{CLIENT}/handoffs/{call_back.id}/resolve", json={"note": NOTE})

    again = api.post(f"{CLIENT}/handoffs/{call_back.id}/resolve", json={"note": "Again"})

    assert again.status_code == 409
    assert again.json() == {"detail": f"Hand-off {call_back.id} is already resolved"}
