"""A Prospect's id names its Business's Thread, so one id names one Business. A blank id, an id an
earlier row of the list has, and an id naming another Business's Thread are refused in code before
any model is asked, whatever list a person writes. Thread ids are trimmed and compared ignoring
case wherever a file names one; a reply naming no Thread matches none."""

import csv
import io
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    Decision,
    HandOffCause,
    ItemKind,
    Outcome,
    RunResult,
    RunStatus,
    approve_all,
    draft_from_handoff,
    list_handoffs,
    list_queue,
    list_run_decisions,
    list_suppressions,
    read_thread,
    run_day,
)
from outreach.model import Role
from tests.answer_key import asked, question
from tests.conftest import ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.test_simulation_api import CLIENT, SIMULATION, serve

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
LATER = date(2027, 1, 4)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
HEADER = "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes"


def write_list(client_folder: Path, day: date, rows: list[tuple[str, str, str]]) -> None:
    """A day's business list of eligible car dealers in Southport, one per (id, business, email)."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(HEADER.split(","))
    for prospect, business, email in rows:
        dealer = ["car dealer", "Southport", "4215", "sales"]
        writer.writerow([prospect, business, *dealer, email, "website", "active", ""])
    path = client_folder / "inbox" / day.isoformat() / "prospects.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.getvalue(), encoding="utf-8")


def write_replies(client_folder: Path, day: date, rows: list[tuple[str, str]]) -> None:
    """A day's replies file: one reply per (thread, message), received a minute apart."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["thread", "received_at", "message"])
    for minute, (thread, message) in enumerate(rows):
        writer.writerow([thread, f"{day.isoformat()}T09:{minute:02}+10:00", message])
    path = client_folder / "inbox" / day.isoformat() / "replies.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.getvalue(), encoding="utf-8")


def prospect_decisions(result: RunResult) -> list[tuple[str, Outcome, str, str]]:
    return [
        (d.item_id, d.outcome, d.rule, d.reason)
        for d in result.decisions
        if d.item_kind is ItemKind.PROSPECT
    ]


def reply_decisions(result: RunResult) -> list[Decision]:
    return [d for d in result.decisions if d.item_kind is ItemKind.REPLY]


def asked_about(model: FakeModel, text: str) -> bool:
    """Whether any model was sent a request holding the text."""
    return any(text in request.user for request in model.requests)


def day_1_approved(client_folder: Path, model: FakeModel) -> None:
    run_day(client_folder, DAY_1, model)
    approve_all(client_folder, APPROVED_AT)


# --- A blank id ------------------------------------------------------------------------------


def test_a_prospect_with_a_blank_id_is_refused_before_any_model_is_asked(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(
        perfect_score,
        DAY_1,
        [("", "Blank Id Motors", "hello@blankid.example"), ("  ", "Spaces", "hi@spaces.example")],
    )

    result = run_day(perfect_score, DAY_1, model)

    no_id = (Outcome.SKIP, "No Prospect id", "No Prospect id to name its Thread by")
    assert prospect_decisions(result) == [("", *no_id), ("#2", *no_id)]
    assert result.status is RunStatus.COMPLETED
    assert model.requests == []
    assert list_queue(perfect_score) == []
    assert run_day(perfect_score, DAY_1, model).nothing_new


def test_a_reply_naming_no_thread_matches_none_and_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(perfect_score, DAY_1, [("", "Blank Id Motors", "hello@blankid.example")])
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    write_replies(perfect_score, LATER, [("", "Please remove me from your mailing list - Dave")])

    result = run_day(perfect_score, LATER, model)

    [decision] = reply_decisions(result)
    assert (decision.outcome, decision.rule) == (Outcome.HAND_OFF, "Unknown Thread")
    assert list_suppressions(perfect_score) == []
    [handoff] = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.cause) == ("", HandOffCause.UNKNOWN_THREAD)


# --- An id repeated within one list ----------------------------------------------------------


def test_a_row_repeating_an_earlier_rows_id_is_refused_and_the_first_kept(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(
        perfect_score,
        DAY_1,
        [
            ("X-1", "Alpha Motors", "a@alpha.example"),
            ("X-1", "Beta Cars", "b@beta.example"),
            ("x-1", "Gamma Autos", "g@gamma.example"),
            ("X-2", "Beta Cars", "sales@beta.example"),
        ],
    )

    result = run_day(perfect_score, DAY_1, model)

    assert prospect_decisions(result) == [
        ("X-1", Outcome.DRAFT, "Passed all rules", "Eligible"),
        (
            "X-1 #2",
            Outcome.SKIP,
            "One Business per id",
            "X-1 is also the id of an earlier row of the list (Alpha Motors)",
        ),
        (
            "x-1 #3",
            Outcome.SKIP,
            "One Business per id",
            "x-1 is also the id of an earlier row of the list (Alpha Motors)",
        ),
        ("X-2", Outcome.DRAFT, "Passed all rules", "Eligible"),
    ]
    assert result.status is RunStatus.COMPLETED
    assert not asked_about(model, "gamma.example")
    assert [(d.thread, d.recipient) for d in list_queue(perfect_score)] == [
        ("X-1", "a@alpha.example"),
        ("X-2", "sales@beta.example"),
    ]
    assert run_day(perfect_score, DAY_1, model).nothing_new


def test_a_row_written_twice_is_decided_once(perfect_score: Path, model: FakeModel) -> None:
    write_list(
        perfect_score,
        DAY_1,
        [("X-1", "Alpha Motors", "a@alpha.example"), ("X-1", "Alpha Motors", "a@alpha.example")],
    )

    result = run_day(perfect_score, DAY_1, model)

    assert [(item_id, outcome) for item_id, outcome, _, _ in prospect_decisions(result)] == [
        ("X-1", Outcome.DRAFT),
        ("X-1 #2", Outcome.SKIP),
    ]
    assert [draft.thread for draft in list_queue(perfect_score)] == ["X-1"]


def test_a_row_repeating_the_id_of_a_deferred_row_is_refused_again_when_its_date_runs_again(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(
        perfect_score,
        DAY_1,
        [("X-1", "Alpha Motors", "a@alpha.example"), ("X-1", "Beta Cars", "b@beta.example")],
    )
    model.fail(Role.WRITER, "overloaded", matching="a@alpha.example")

    first = run_day(perfect_score, DAY_1, model)
    model.script(Role.WRITER, FIRST_EMAIL, matching="a@alpha.example")
    again = run_day(perfect_score, DAY_1, model)

    assert [(i, o) for i, o, _, _ in prospect_decisions(first)] == [
        ("X-1", Outcome.DEFERRED),
        ("X-1 #2", Outcome.SKIP),
    ]
    assert [(i, o) for i, o, _, _ in prospect_decisions(again)] == [
        ("X-1", Outcome.DRAFT),
        ("X-1 #2", Outcome.SKIP),
    ]
    assert [draft.recipient for draft in list_queue(perfect_score)] == ["a@alpha.example"]


# --- An id naming another Business's Thread --------------------------------------------------


@pytest.mark.parametrize("reused", ["B-01", "b-01"])
def test_an_id_naming_another_businesss_thread_is_refused_before_any_model_is_asked(
    perfect_score: Path, model: FakeModel, reused: str
) -> None:
    day_1_approved(perfect_score, model)
    write_list(
        perfect_score,
        LATER,
        [(reused, "New Biz", "hi@newbiz.example"), ("C-02", "Other", "x@other.example")],
    )

    result = run_day(perfect_score, LATER, model)

    assert prospect_decisions(result) == [
        (
            reused,
            Outcome.SKIP,
            "One Business per id",
            f"{reused} already names Thread B-01, of Gold Coast Prestige Cars (gcprestige.example)",
        ),
        ("C-02", Outcome.DRAFT, "Passed all rules", "Eligible"),
    ]
    assert result.status is RunStatus.COMPLETED
    assert not asked_about(model, "newbiz.example")
    assert [draft.thread for draft in list_queue(perfect_score)] == ["C-02"]
    assert read_thread(perfect_score, "B-01").business.domain == "gcprestige.example"


def test_an_id_naming_its_own_businesss_thread_on_a_later_day_is_one_contact_per_business(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    write_list(perfect_score, LATER, [("B-01", "GC Prestige", "finance@gcprestige.example")])

    result = run_day(perfect_score, LATER, model)

    assert prospect_decisions(result) == [
        (
            "B-01",
            Outcome.SKIP,
            "One contact per Business",
            "Same Business as B-01, already Contacted",
        )
    ]


def test_an_id_naming_the_thread_of_a_handoff_is_refused_so_guidance_reaches_its_business(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unsure: Alpha may be a broker"},
        matching="hello@alpha.example",
    )
    write_list(perfect_score, DAY_1, [("X-1", "Alpha Motors", "hello@alpha.example")])
    run_day(perfect_score, DAY_1, model)
    [handoff] = list_handoffs(perfect_score)
    write_list(perfect_score, LATER, [("X-1", "Beta Cars", "hello@beta.example")])

    result = run_day(perfect_score, LATER, model)
    guided = draft_from_handoff(
        perfect_score,
        handoff.id,
        "Alpha is in our area; offer the free review.",
        APPROVED_AT,
        model,
    )

    assert prospect_decisions(result) == [
        (
            "X-1",
            Outcome.SKIP,
            "One Business per id",
            "X-1 already names Thread X-1, of Alpha Motors (alpha.example)",
        )
    ]
    assert (guided.draft.thread, guided.draft.recipient) == ("X-1", "hello@alpha.example")
    assert read_thread(perfect_score, "X-1").business.domain == "alpha.example"


def test_a_list_repeating_an_id_runs_on_the_dashboard_and_the_next_date_follows(
    perfect_score: Path, model: FakeModel
) -> None:
    listed = "\n".join(
        [
            HEADER,
            "B-01,Gold Coast Prestige Cars,car dealer,Southport,4215,sales,"
            "sales@gcprestige.example,website,active,",
            "B-01,Gold Coast Prestige Cars,car dealer,Southport,4215,sales,"
            "sales@gcprestige.example,website,active,",
        ]
    )
    with serve(perfect_score, model) as api:
        saved = api.post(
            f"{CLIENT}/setup/inbox/2026-12-21", json={"files": {"business list": listed}}
        )
        runs = [api.post(f"{SIMULATION}/run-next") for _ in range(2)]

    assert saved.status_code == 204
    assert [response.status_code for response in runs] == [200, 200]
    assert [response.json()["run_date"] for response in runs] == ["2026-12-21", "2026-12-22"]


# --- Thread ids named by replies --------------------------------------------------------------


@pytest.mark.parametrize("named", ["b-02", " B-02 ", "b-02 "])
def test_a_stop_naming_its_thread_in_another_case_or_with_spaces_suppresses_its_business(
    perfect_score: Path, model: FakeModel, named: str
) -> None:
    day_1_approved(perfect_score, model)
    write_replies(perfect_score, LATER, [(named, "Remove me from your list.")])

    result = run_day(perfect_score, LATER, model)

    [decision] = reply_decisions(result)
    assert (decision.subject, decision.outcome) == ("Northside Finance Brokers", Outcome.STOP)
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED
    assert [s.thread for s in list_suppressions(perfect_score)] == ["B-02"]


def test_a_reply_naming_its_thread_in_another_case_is_read_and_handed_off_on_that_thread(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1_approved(perfect_score, model)
    call_me = "Happy to chat. Can someone call me Tuesday?"
    write_replies(perfect_score, LATER, [("b-14", call_me)])
    model.script(
        Role.DECIDER,
        asked(question("Can someone call Tuesday", "Can someone call me Tuesday?")),
        matching=call_me,
    )

    result = run_day(perfect_score, LATER, model)

    [decision] = reply_decisions(result)
    assert (decision.subject, decision.outcome) == ("GC Business Accountants", Outcome.HAND_OFF)
    [handoff] = list_handoffs(perfect_score)
    assert handoff.thread == "B-14"
    thread = read_thread(perfect_score, "B-14")
    assert thread.messages[-1].reply_id == decision.item_id == "b-14 2027-01-04T09:00+10:00"
    assert result.run_id is not None
    [row] = [
        row
        for row in list_run_decisions(perfect_score, result.run_id)
        if row.decision.item_kind is ItemKind.REPLY
    ]
    assert row.thread == "B-14"
