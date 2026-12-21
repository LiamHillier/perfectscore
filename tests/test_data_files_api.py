"""Changing a Client's data files on the dashboard's API: the Fact sheet, the do-not-contact list
and an inbox date's files, each through the core's public interface. A day added after the
others is run from the simulation, with the fake model in place of the real one."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from outreach import read_setup, run_day
from outreach.model import Role
from tests.answer_key import answer_day_2, asked, question
from tests.conftest import FIRST_EMAIL
from tests.fakes.held import HeldModel, Running
from tests.fakes.model import FakeModel
from tests.test_simulation_api import serve

CLIENT = "/api/clients/perfect-score"
SETUP = f"{CLIENT}/setup"
DAY_1 = date(2026, 12, 21)
FIRST_EMAIL_OPENING = str(FIRST_EMAIL["body"]).split("\n\n")[1][:60]


@pytest.fixture
def api(perfect_score: Path, model: FakeModel) -> Iterator[TestClient]:
    with serve(perfect_score, model) as client:
        yield client


def test_a_fact_sheet_saved_on_the_api_is_what_setup_and_the_next_run_read(
    api: TestClient, perfect_score: Path
) -> None:
    saved = (
        (perfect_score / "fact-sheet.csv")
        .read_text(encoding="utf-8")
        .replace("within 2 business days", "within 3 business days")
    )

    response = api.post(f"{SETUP}/text", json={"part": "fact sheet", "text": saved})

    assert response.status_code == 204
    assert api.get(f"{SETUP}/files").json()["fact_sheet"] == {"text": saved, "rows": 8}
    setup = read_setup(perfect_score)
    assert setup.fact_sheet is not None
    assert "within 3 business days" in setup.fact_sheet.facts[5].detail


def test_a_file_a_run_would_stop_on_is_refused_with_the_runs_path_and_cause(
    api: TestClient, perfect_score: Path
) -> None:
    replies = perfect_score / "inbox" / "2026-12-22" / "replies.csv"
    as_supplied = replies.read_bytes()

    response = api.post(
        f"{SETUP}/inbox/2026-12-22",
        json={"files": {"replies": "thread,received_at,message\nB-01,soon,Hello\n"}},
    )

    assert response.status_code == 422
    cause = (
        "reply 1: received_at 'soon' is not a date and time with its UTC offset, such as "
        "2027-01-04T09:30+10:00"
    )
    assert response.json() == {
        "detail": f"inbox/2026-12-22/replies.csv: {cause}",
        "path": "inbox/2026-12-22/replies.csv",
        "cause": cause,
    }
    assert replies.read_bytes() == as_supplied


def test_a_change_to_a_date_already_run_is_refused(
    api: TestClient, perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    response = api.post(f"{SETUP}/inbox/2026-12-21", json={"files": {"business list": None}})

    assert response.status_code == 409
    assert response.json() == {"detail": "Already run: Start over first"}
    assert (perfect_score / "inbox" / "2026-12-21" / "prospects.csv").is_file()


def test_every_save_is_refused_while_a_run_is_going(perfect_score: Path, model: FakeModel) -> None:
    held = HeldModel(model)
    with serve(perfect_score, held) as api:
        going = Running(lambda: api.post(f"{CLIENT}/simulation/run-next"))
        held.wait_until_asked()
        try:
            for path, body in (
                ("text", {"part": "fact sheet", "text": "fact,detail\nWho we are,Us.\n"}),
                ("text", {"part": "do-not-contact list", "text": "email_domain\nus.example\n"}),
                ("inbox/2026-12-23", {"files": {"replies": "thread,received_at,message\n"}}),
            ):
                refused = api.post(f"{SETUP}/{path}", json=body)
                assert refused.status_code == 409
                assert refused.json() == {
                    "detail": "The run of 2026-12-21 is still going; wait until it ends"
                }
        finally:
            held.let_go()
        assert going.result().json()["status"] == "completed"


# --- A third day, added on the API and run from the simulation --------------------------------

#: Day 3's business list: a new Business, and a second contact at Nerang Motors (B-15, Day 2).
DAY_3_BUSINESS_LIST = (
    "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
    "B-17,Robina Car Finance,finance broker,Robina,4226,broker,hello@robinacarfinance.example,"
    "website,active,\n"
    "B-18,Nerang Motors,car dealer,Nerang,4211,sales,sales@nerangmotors.example,website,active,\n"
)
B15_REPLY = "Thanks. Is the review free for my customers?"
B03_STOP = "Please unsubscribe us."
#: Day 3's replies: a question on B-15's Thread, begun on Day 2, and a Stop on B-03's, begun on
#: Day 1.
DAY_3_REPLIES = (
    "thread,received_at,message\n"
    f"B-15,2026-12-23T09:00+10:00,{B15_REPLY}\n"
    f"B-03,2026-12-23T10:00+10:00,{B03_STOP}\n"
)
IS_IT_FREE = question("Whether the review is free", "Is the review free", ("Free review",))
YES_FREE: dict[str, object] = {
    "body": "Hello,\n\nYes, the review is free for your customers.\n\nThe Perfect Score team",
    "facts_used": ["Free review"],
}


def test_a_third_day_added_on_the_api_is_run_next_and_answers_threads_from_earlier_days(
    api: TestClient, model: FakeModel
) -> None:
    simulation = f"{CLIENT}/simulation"
    api.post(f"{simulation}/run-next")
    api.post(f"{CLIENT}/drafts/approve-all")
    answer_day_2(model)
    api.post(f"{simulation}/run-next")
    api.post(f"{CLIENT}/drafts/approve-all")
    assert api.post(f"{simulation}/run-again-without-fact-sheet").json()["status"] == "stopped"
    assert api.get(simulation).json()["next_date"] is None

    added = api.post(
        f"{SETUP}/inbox/2026-12-23",
        json={"files": {"business list": DAY_3_BUSINESS_LIST, "replies": DAY_3_REPLIES}},
    )

    assert added.status_code == 204
    assert api.get(simulation).json() == {
        "dates": ["2026-12-21", "2026-12-22", "2026-12-23"],
        "next_date": "2026-12-23",
        "running": None,
    }
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching=B15_REPLY)
    model.script(Role.WRITER, YES_FREE, matching=B15_REPLY)
    model.requests.clear()

    day_3 = api.post(f"{simulation}/run-next").json()

    assert (day_3["run_date"], day_3["status"]) == ("2026-12-23", "completed")
    decisions = {d["item_id"]: (d["outcome"], d["reason"]) for d in day_3["decisions"]}
    assert decisions["B-15 2026-12-23T09:00+10:00"][0] == "draft"
    assert decisions["B-03 2026-12-23T10:00+10:00"][0] == "stop"
    assert decisions["B-17"][0] == "draft"
    assert decisions["B-18"] == ("skip", "Same Business as B-15, already Contacted")
    # The reply is read and answered against its Thread: B-15's first email, approved on Day 2.
    [reading] = [r for r in model.requests_for(Role.DECIDER) if B15_REPLY in r.user]
    thread = {block.label: block.text for block in reading.data}["thread"]
    assert thread.startswith("[Our email, ")
    assert FIRST_EMAIL_OPENING in thread
    [writing] = [r for r in model.requests_for(Role.WRITER) if B15_REPLY in r.user]
    assert {block.label: block.text for block in writing.data}["thread"] == thread + (
        f"\n\n[Their reply, 2026-12-23T09:00:00+10:00]\n{B15_REPLY}"
    )
    queued = {
        row["waiting_draft"]["thread"]
        for row in api.get(f"{CLIENT}/threads").json()
        if row["waiting_draft"]
    }
    assert queued == {"B-15", "B-17"}
    never = api.get(SETUP).json()["never_contact"]
    assert ("coastalhomeloans.example", "stop") in [(n["domain"], n["source"]) for n in never]
    assert api.get(simulation).json()["next_date"] is None
