"""A Draft and the Facts it used: a Draft holds only while every Fact it used is still in force
with the detail it was written from. Approval refuses one that no longer holds, whether a Fact
change, an edit of the Fact sheet on Setup or a Fact deleted from it is why, and every run
withdraws it and redrafts it from the Facts in force, whatever the run's date brings. A missed
earlier date run after a later one writes from the newest Facts already in force. Through the
core's public interface, with the fake model, on a temporary copy of the Client folder."""

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    ClientFolderError,
    ClientPart,
    Decision,
    DraftStatus,
    Fact,
    HandOffCause,
    ItemKind,
    Outcome,
    RefusedError,
    RunStatus,
    approve,
    approve_all,
    list_decisions,
    list_facts_in_force,
    list_handoffs,
    list_outbox,
    list_queue,
    read_draft,
    run_day,
    save_file_text,
)
from outreach.model import Role
from tests.answer_key import B01_ANSWER, B01_REPLY, answer_day_2
from tests.conftest import CLIENTS
from tests.fakes.model import FakeModel
from tests.threads import DAY_1, DAY_2, day_1_approved, day_2_answered, queued

DAY_3 = date(2026, 12, 23)
APPROVED_LATER = datetime(2026, 12, 23, 9, 0, tzinfo=timezone(timedelta(hours=10)))
FACT_SHEET = (CLIENTS / "perfect-score" / "fact-sheet.csv").read_text(encoding="utf-8")
TWO_DAYS = "Free reviews are currently booked within 2 business days."
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."
WHAT_WE_DO = (
    "We dispute listings that may be incorrect or unfair with the credit provider or bureau."
)
WE_REVIEW = "We review listings with you, and dispute those that may be incorrect or unfair."

#: B-01's answer as the Writer words it from "What we do" as edited.
B01_REVIEWED: dict[str, object] = {
    **B01_ANSWER,
    "body": str(B01_ANSWER["body"]).replace(
        "we dispute listings that may be incorrect or unfair with the credit provider or bureau",
        "we review listings with you, and dispute those that may be incorrect or unfair",
    ),
}
#: B-01's answer as the Writer words it with "What we do" gone from the Fact sheet.
B01_WITHOUT_WHAT_WE_DO: dict[str, object] = {
    "body": (
        "Hello,\n\nWhen someone is declined, Perfect Score offers a free credit file review: a "
        "specialist explains what is on their file and what can and cannot be challenged. Free "
        "reviews are currently booked within 5 business days.\n\n"
        "On referral fees, a member of our team will follow up with you.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["Free review", "Booking time"],
}
#: The answer a code check fails: Perfect Score never promises approval.
PROMISE: dict[str, object] = {
    **B01_REVIEWED,
    "body": "Hello,\n\nPerfect Score: we guarantee approval.\n\nThe team",
}


def edit_fact(client_folder: Path, fact: str, detail: str) -> None:
    """Change a Fact's detail in the Fact sheet on Setup, as a person does: no dated Fact
    change."""
    [line] = [line for line in FACT_SHEET.splitlines() if line.startswith(f"{fact},")]
    edited = FACT_SHEET.replace(line, f'{fact},"{detail}"')
    save_file_text(client_folder, ClientPart.FACT_SHEET, edited)


def delete_fact(client_folder: Path, fact: str) -> None:
    """Take a Fact out of the Fact sheet on Setup."""
    lines = FACT_SHEET.splitlines(keepends=True)
    kept = "".join(line for line in lines if not line.startswith(f"{fact},"))
    save_file_text(client_folder, ClientPart.FACT_SHEET, kept)


def add_list(client_folder: Path, day: date, row: str) -> None:
    """A business list for a later date, with one Prospect: the brief's columns."""
    path = client_folder / "inbox" / day.isoformat() / "prospects.csv"
    path.parent.mkdir(parents=True)
    header = "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes"
    path.write_text(f"{header}\n{row}\n", encoding="utf-8")


def on_draft(decisions: tuple[Decision, ...], draft_id: int) -> Decision:
    """The run's decision on a Draft."""
    [decision] = [
        d for d in decisions if d.item_kind is ItemKind.DRAFT and d.item_id == str(draft_id)
    ]
    return decision


def fact_sheet_shown(model: FakeModel, matching: str) -> str:
    """The Fact sheet the Writer was shown in the one request whose data holds ``matching``."""
    [writing] = [r for r in model.requests_for(Role.WRITER) if matching in r.user]
    return {block.label: block.text for block in writing.data}["fact sheet"]


# --- A Fact deleted from the Fact sheet -----------------------------------------------------


def test_a_draft_that_used_a_fact_since_deleted_from_the_fact_sheet_is_refused_at_approval(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    b01 = queued(perfect_score, "B-01")
    assert "What we do" in b01.facts_used
    delete_fact(perfect_score, "What we do")

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, b01.id, APPROVED_LATER)

    assert refused.value.reason == (
        f"Draft {b01.id} used What we do, which is no longer on the Fact sheet; "
        "the next run withdraws it and redrafts it from the Facts in force"
    )
    assert b01.id not in [entry.draft_id for entry in list_outbox(perfect_score)]
    assert queued(perfect_score, "B-01") == b01


def test_any_next_run_redrafts_a_draft_that_used_a_deleted_fact_without_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    old = queued(perfect_score, "B-01")
    delete_fact(perfect_score, "What we do")
    model.script(Role.WRITER, B01_WITHOUT_WHAT_WE_DO, matching=B01_REPLY)
    model.requests.clear()

    # Day 2 again: every item of the date was processed, but a Draft no longer holds.
    run = run_day(perfect_score, DAY_2, model)

    reason = (
        "Used What we do, which is no longer on the Fact sheet; redrafted from the current Facts"
    )
    withdrawn = read_draft(perfect_score, old.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    assert run.status is RunStatus.COMPLETED
    assert [(d.item_kind, d.item_id, d.outcome, d.rule, d.reason) for d in run.decisions] == [
        (ItemKind.DRAFT, str(old.id), Outcome.WITHDRAWN, "Withdrawn", reason)
    ]
    new = queued(perfect_score, "B-01")
    assert (new.answers, new.facts_used) == (old.answers, ("Free review", "Booking time"))
    shown = fact_sheet_shown(model, B01_REPLY)
    assert "What we do" not in shown
    assert WHAT_WE_DO not in shown
    assert approve(perfect_score, new.id, APPROVED_LATER).draft_id == new.id


# --- A Fact's detail edited on Setup ---------------------------------------------------------


def test_a_draft_that_used_a_fact_edited_on_setup_is_refused_until_the_next_run_redrafts_it(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    old = queued(perfect_score, "B-01")
    edit_fact(perfect_score, "What we do", WE_REVIEW)

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, old.id, APPROVED_LATER)
    add_list(
        perfect_score,
        DAY_3,
        "Z-1,Zeta Cars,car dealer,Southport,4215,manager,sales@zetacars.example,website,active,",
    )
    model.script(Role.WRITER, B01_REVIEWED, matching=B01_REPLY)
    model.requests.clear()
    day_3 = run_day(perfect_score, DAY_3, model)

    assert refused.value.reason == (
        f"Draft {old.id} used What we do, which has changed since it was written; "
        "the next run withdraws it and redrafts it from the Facts in force"
    )
    reason = (
        "Used What we do, which has changed since it was written; redrafted from the current Facts"
    )
    withdrawn = read_draft(perfect_score, old.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    decision = on_draft(day_3.decisions, old.id)
    assert (decision.outcome, decision.rule, decision.reason) == (
        Outcome.WITHDRAWN,
        "Withdrawn",
        reason,
    )
    shown = fact_sheet_shown(model, B01_REPLY)
    assert WE_REVIEW in shown
    assert WHAT_WE_DO not in shown
    new = queued(perfect_score, "B-01")
    assert "we review listings with you" in new.text
    assert approve(perfect_score, new.id, APPROVED_LATER).draft_id == new.id


def test_a_redraft_for_an_edited_fact_the_model_gives_no_answer_for_is_deferred_on_its_draft(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    old = queued(perfect_score, "B-01")
    edit_fact(perfect_score, "What we do", WE_REVIEW)
    model.fail(Role.WRITER, "the Writer could not be reached: overloaded", matching=B01_REPLY)

    run = run_day(perfect_score, DAY_2, model)

    assert run.status is RunStatus.COMPLETED_WITH_DEFERRED
    [deferred] = run.decisions
    assert (
        deferred.item_kind,
        deferred.item_id,
        deferred.subject,
        deferred.outcome,
        deferred.rule,
        deferred.reason,
        deferred.role,
    ) == (
        ItemKind.DRAFT,
        str(old.id),
        "Gold Coast Prestige Cars",
        Outcome.DEFERRED,
        "Model error",
        "Used What we do, which has changed since it was written; not yet redrafted, so not "
        "approvable: the Writer could not be reached: overloaded",
        Role.WRITER,
    )
    assert run.run_id is not None
    assert list_decisions(perfect_score, run.run_id) == list(run.decisions)
    assert queued(perfect_score, "B-01") == old
    with pytest.raises(RefusedError, match="the next run withdraws it and redrafts it"):
        approve(perfect_score, old.id, APPROVED_LATER)

    model.script(Role.WRITER, B01_REVIEWED, matching=B01_REPLY)
    again = run_day(perfect_score, DAY_2, model)

    assert again.status is RunStatus.COMPLETED
    assert [(d.item_kind, d.outcome) for d in again.decisions] == [
        (ItemKind.DRAFT, Outcome.WITHDRAWN)
    ]
    assert read_draft(perfect_score, old.id).status is DraftStatus.WITHDRAWN
    new = queued(perfect_score, "B-01")
    assert approve(perfect_score, new.id, APPROVED_LATER).draft_id == new.id


def test_a_redraft_for_an_edited_fact_that_fails_its_checks_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    old = queued(perfect_score, "B-01")
    edit_fact(perfect_score, "What we do", WE_REVIEW)
    model.script(Role.WRITER, PROMISE, matching=B01_REPLY)

    run = run_day(perfect_score, DAY_2, model)

    withdrawn = read_draft(perfect_score, old.id)
    assert withdrawn.status is DraftStatus.WITHDRAWN
    assert withdrawn.withdrawn_reason is not None
    assert withdrawn.withdrawn_reason.startswith(
        "Used What we do, which has changed since it was written; "
        "the redraft failed its checks and went to a person: "
    )
    assert on_draft(run.decisions, old.id).reason == withdrawn.withdrawn_reason
    [handoff] = [h for h in list_handoffs(perfect_score) if h.item_kind is ItemKind.DRAFT]
    assert (handoff.thread, handoff.cause, handoff.item_id) == (
        "B-01",
        HandOffCause.DRAFT_CHECK,
        str(old.id),
    )
    assert handoff.draft is not None
    assert handoff.draft.status is DraftStatus.FAILED
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]


def test_an_edit_that_changes_no_fact_a_queued_draft_used_withdraws_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    queue = list_queue(perfect_score)
    added = f"{FACT_SHEET}Opening hours,Weekdays from 9 to 5.\n"
    save_file_text(perfect_score, ClientPart.FACT_SHEET, added)

    again = run_day(perfect_score, DAY_2, model)

    assert again.nothing_new
    assert list_queue(perfect_score) == queue
    assert approve_all(perfect_score, APPROVED_LATER).refused == {}


# --- A missed date run late -------------------------------------------------------------------


def test_a_missed_earlier_date_run_after_a_later_one_writes_from_the_newest_facts_in_force(
    perfect_score: Path, model: FakeModel
) -> None:
    # Day 2's Fact change arrives on Day 3 instead, and Day 3 is run before Day 2.
    day_3 = perfect_score / "inbox" / DAY_3.isoformat()
    day_3.mkdir()
    shutil.move(perfect_score / "inbox" / DAY_2.isoformat() / "fact-changes.csv", day_3)
    day_1_approved(perfect_score, model)
    run_day(perfect_score, DAY_3, model)
    answer_day_2(model)
    model.requests.clear()

    day_2 = run_day(perfect_score, DAY_2, model)

    assert day_2.run_id is not None
    assert ItemKind.FACT_CHANGE not in [d.item_kind for d in day_2.decisions]
    shown = fact_sheet_shown(model, B01_REPLY)
    assert FIVE_DAYS in shown
    assert TWO_DAYS not in shown
    in_force = list_facts_in_force(perfect_score, day_2.run_id)
    [booking_time] = [fact for fact in in_force if fact.name == "Booking time"]
    assert booking_time == Fact("Booking time", FIVE_DAYS, changed_on=DAY_3, was=TWO_DAYS)
    b01 = queued(perfect_score, "B-01")
    assert "Booking time" in b01.facts_used
    assert approve(perfect_score, b01.id, APPROVED_LATER).draft_id == b01.id
    assert run_day(perfect_score, DAY_2, model).nothing_new
    assert run_day(perfect_score, DAY_3, model).nothing_new
    assert run_day(perfect_score, DAY_1, model).nothing_new


# --- Reading the Facts in force at approval ---------------------------------------------------


def test_approval_is_refused_while_the_facts_in_force_cannot_be_read(
    perfect_score: Path, model: FakeModel
) -> None:
    day_2_answered(perfect_score, model)
    b03 = queued(perfect_score, "B-03")
    (perfect_score / "fact-sheet.csv").write_text("fact,detail\n", encoding="utf-8")

    with pytest.raises(ClientFolderError) as refused:
        approve(perfect_score, b03.id, APPROVED_LATER)

    assert (refused.value.path, refused.value.cause) == (
        perfect_score / "fact-sheet.csv",
        "file has no Facts",
    )
    assert queued(perfect_score, "B-03") == b03
    assert b03.id not in [entry.draft_id for entry in list_outbox(perfect_score)]
