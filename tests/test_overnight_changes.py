"""Changes overnight: a Fact change takes effect on that day's run, and anything queued that
no longer holds is withdrawn (and, for a changed Fact, redrafted)."""

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    Decision,
    Draft,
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
    read_simulation,
    reject,
    run_day,
)
from outreach.model import Role
from tests.fakes.model import FakeModel
from tests.made_up_client import DAY_1 as TIDEWATER_DAY_1
from tests.made_up_client import make_tidewater, tidewater_model

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
LATER = date(2026, 12, 28)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
TWO_DAYS = "Free reviews are currently booked within 2 business days."
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."


def booking_time(facts: list[Fact]) -> Fact:
    return next(fact for fact in facts if fact.name == "Booking time")


def test_day_2s_fact_change_is_in_force_from_day_2_and_the_facts_of_each_run_are_kept(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1 = run_day(perfect_score, DAY_1, model)
    day_2 = run_day(perfect_score, DAY_2, model)

    assert day_1.run_id is not None
    assert day_2.run_id is not None
    assert booking_time(list_facts_in_force(perfect_score, day_1.run_id)) == Fact(
        name="Booking time", detail=TWO_DAYS
    )
    assert booking_time(list_facts_in_force(perfect_score, day_2.run_id)) == Fact(
        name="Booking time", detail=FIVE_DAYS, changed_on=DAY_2, was=TWO_DAYS
    )
    assert [fact.name for fact in list_facts_in_force(perfect_score, day_2.run_id)] == [
        "Who we are",
        "Free education",
        "Free review",
        "What we do",
        "What we can't do",
        "Booking time",
        "Your customer",
        "How to refer",
    ]


def test_day_2s_change_is_a_decision_saying_no_queued_draft_used_it_and_no_approved_email_quoted_it(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)

    day_2 = run_day(perfect_score, DAY_2, model)

    change = day_2.decisions[0]
    assert (change.item_kind, change.subject, change.outcome, change.rule) == (
        ItemKind.FACT_CHANGE,
        "Booking time",
        Outcome.FACT_CHANGED,
        "Fact change",
    )
    assert change.reason == (
        f'Now "{FIVE_DAYS}"; no queued Draft used it; no approved email quoted it'
    )
    assert [d.item_id for d in day_2.decisions[1:] if d.item_kind is not ItemKind.REPLY] == [
        "B-15",
        "B-16",
    ]
    assert day_2.run_id is not None
    assert list_decisions(perfect_score, day_2.run_id) == list(day_2.decisions)


def let_first_emails_quote_the_booking_time(client_folder: Path) -> None:
    """Perfect Score's first emails never quote the booking time; these tests' ones may."""
    rules = client_folder / "rules.toml"
    text = rules.read_text(encoding="utf-8")
    assert 'leave_out_facts = ["Booking time"]' in text
    rules.write_text(text.replace('["Booking time"]', "[]"), encoding="utf-8")


def quoting(days: int) -> dict[str, object]:
    """A first email that quotes the booking time, as the Writer would write it."""
    return {
        "body": (
            "Hello,\n\nPerfect Score offers your declined customers a free credit file review, "
            f"currently booked within {days} business days.\n\nThe Perfect Score team"
        ),
        "facts_used": ["Who we are", "Free review", "Booking time"],
    }


def queued(client_folder: Path, thread: str) -> Draft:
    return next(draft for draft in list_queue(client_folder) if draft.thread == thread)


def withdrawal_of(decisions: tuple[Decision, ...], draft: Draft) -> Decision:
    """The run's decision withdrawing the Draft."""
    [decision] = [
        d for d in decisions if d.item_kind is ItemKind.DRAFT and d.item_id == str(draft.id)
    ]
    return decision


def test_a_draft_quoting_the_booking_time_left_unapproved_overnight_is_withdrawn_and_redrafted(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    model.script(Role.WRITER, quoting(5), matching="sales@gcprestige.example")
    model.requests.clear()

    day_2 = run_day(perfect_score, DAY_2, model)

    new = queued(perfect_score, "B-01")
    assert "within 2 business days" in old.text
    assert new.id != old.id
    assert "within 5 business days" in new.text
    assert (new.recipient, new.subject) == (old.recipient, old.subject)
    [redraft_request] = [
        request
        for request in model.requests_for(Role.WRITER)
        if "sales@gcprestige.example" in request.user
    ]
    assert FIVE_DAYS in redraft_request.user
    assert TWO_DAYS not in redraft_request.user
    withdrawn = read_draft(perfect_score, old.id)
    assert withdrawn.status is DraftStatus.WITHDRAWN
    assert withdrawn.withdrawn_reason == (
        "Used Booking time, which changed on 2026-12-22; redrafted from the current Facts"
    )
    change, withdrawal = day_2.decisions[0], withdrawal_of(day_2.decisions, old)
    assert change.reason == (
        f'Now "{FIVE_DAYS}"; queued Drafts that used it, withdrawn: '
        f"Draft {old.id} (B-01); no approved email quoted it"
    )
    assert (
        withdrawal.item_kind,
        withdrawal.item_id,
        withdrawal.subject,
        withdrawal.outcome,
        withdrawal.rule,
        withdrawal.reason,
    ) == (
        ItemKind.DRAFT,
        str(old.id),
        "Gold Coast Prestige Cars",
        Outcome.WITHDRAWN,
        "Withdrawn",
        withdrawn.withdrawn_reason,
    )


def test_the_decision_names_every_approved_email_that_quoted_the_old_value(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.by_default(Role.WRITER, quoting(2))
    run_day(perfect_score, DAY_1, model)
    b02, b03 = queued(perfect_score, "B-02"), queued(perfect_score, "B-03")
    approve(perfect_score, b02.id, APPROVED_AT)
    approve(perfect_score, b03.id, APPROVED_AT + timedelta(minutes=2))
    still_queued = list_queue(perfect_score)
    model.by_default(Role.WRITER, quoting(5))

    change = run_day(perfect_score, DAY_2, model).decisions[0]

    assert change.reason == (
        f'Now "{FIVE_DAYS}"; queued Drafts that used it, withdrawn: '
        + ", ".join(f"Draft {draft.id} ({draft.thread})" for draft in still_queued)
        + f"; approved emails that quoted it: Draft {b02.id} to Northside Finance Brokers "
        f"(B-02), approved 2026-12-21T16:30:00+10:00, Draft {b03.id} to Coastal Home Loans "
        "(B-03), approved 2026-12-21T16:32:00+10:00"
    )
    assert [draft.thread for draft in still_queued] == ["B-01", "B-04", "B-09", "B-14"]
    assert all("within 5 business days" in draft.text for draft in list_queue(perfect_score))


def test_a_withdrawn_draft_can_be_neither_approved_nor_rejected(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    run_day(perfect_score, DAY_2, model)

    with pytest.raises(RefusedError) as approving:
        approve(perfect_score, old.id, APPROVED_AT)
    with pytest.raises(RefusedError) as rejecting:
        reject(perfect_score, old.id)

    refusal = f"Draft {old.id} is withdrawn; only a queued Draft can be"
    assert approving.value.reason == f"{refusal} approved"
    assert rejecting.value.reason == f"{refusal} rejected"
    assert list_outbox(perfect_score) == []
    assert read_draft(perfect_score, old.id).status is DraftStatus.WITHDRAWN


def test_a_redraft_that_fails_its_checks_goes_to_a_person_and_the_old_draft_stays_withdrawn(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    promise = {**quoting(5), "body": "Hello,\n\nPerfect Score: we guarantee approval.\n\nThe team"}
    model.script(Role.WRITER, promise, matching="sales@gcprestige.example")

    day_2 = run_day(perfect_score, DAY_2, model)

    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]
    withdrawn = read_draft(perfect_score, old.id)
    assert withdrawn.status is DraftStatus.WITHDRAWN
    assert withdrawn.withdrawn_reason is not None
    assert withdrawn.withdrawn_reason.startswith(
        "Used Booking time, which changed on 2026-12-22; "
        "the redraft failed its checks and went to a person: "
    )
    [handoff] = [
        h
        for h in list_handoffs(perfect_score)
        if h.thread == "B-01" and h.cause is not HandOffCause.NOTHING_ASKED
    ]
    assert (handoff.cause, handoff.item_kind, handoff.item_id) == (
        HandOffCause.DRAFT_CHECK,
        ItemKind.DRAFT,
        str(old.id),
    )
    assert handoff.draft is not None
    assert (handoff.draft.status, "we guarantee approval" in handoff.draft.text) == (
        DraftStatus.FAILED,
        True,
    )
    assert withdrawal_of(day_2.decisions, old).reason == withdrawn.withdrawn_reason


def test_the_redraft_is_reviewed_against_the_current_facts(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    model.script(Role.WRITER, quoting(5), matching="sales@gcprestige.example")
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    [review] = [
        request
        for request in model.requests_for(Role.REVIEWER)
        if "currently booked within 5 business days.\n\nThe Perfect Score team" in request.user
    ]
    assert FIVE_DAYS in review.user
    assert TWO_DAYS not in review.user


def test_a_redraft_the_model_gives_no_answer_for_is_deferred_unapprovable_and_taken_up_again(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    model.fail(
        Role.WRITER,
        "the Writer could not be reached: overloaded",
        matching="sales@gcprestige.example",
    )

    day_2 = run_day(perfect_score, DAY_2, model)

    change = day_2.decisions[0]
    assert day_2.status is RunStatus.COMPLETED_WITH_DEFERRED
    assert (change.item_kind, change.outcome, change.rule) == (
        ItemKind.FACT_CHANGE,
        Outcome.DEFERRED,
        "Model error",
    )
    assert change.reason == (
        f'Now "{FIVE_DAYS}"; queued Drafts that used it, not yet redrafted, so not approvable: '
        f"Draft {old.id} (B-01): the Writer could not be reached: overloaded; "
        "no approved email quoted it"
    )
    assert queued(perfect_score, "B-01") == old
    with pytest.raises(RefusedError) as approving:
        approve(perfect_score, old.id, APPROVED_AT)
    assert approving.value.reason == (
        f"Draft {old.id} used Booking time, which has changed since it was written; "
        "a run of the date of the change redrafts it"
    )

    model.script(Role.WRITER, quoting(5), matching="sales@gcprestige.example")
    again = run_day(perfect_score, DAY_2, model)

    assert [(d.item_kind, d.outcome) for d in again.decisions] == [
        (ItemKind.FACT_CHANGE, Outcome.FACT_CHANGED),
        (ItemKind.DRAFT, Outcome.WITHDRAWN),
    ]
    assert again.status is RunStatus.COMPLETED
    assert "within 5 business days" in queued(perfect_score, "B-01").text
    assert read_draft(perfect_score, old.id).status is DraftStatus.WITHDRAWN


def add_to_list(client_folder: Path, run_date: date, *rows: str) -> None:
    """Add Prospects to a run date's list, in the brief's columns."""
    path = client_folder / "inbox" / run_date.isoformat() / "prospects.csv"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n",
            encoding="utf-8",
        )
    with path.open("a", encoding="utf-8") as file:
        file.writelines(f"{row}\n" for row in rows)


def test_a_queued_draft_is_withdrawn_when_a_later_list_says_its_business_has_closed(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b03 = queued(perfect_score, "B-03")
    add_to_list(
        perfect_score,
        LATER,
        "B-17,Coastal Home Loans,mortgage broker,Robina,4226,office,"
        "info@coastalhomeloans.example,website,ceased trading,",
    )

    later = run_day(perfect_score, LATER, model)

    reason = (
        "B-17 in the list of 2026-12-28 fails Still trading: Status is ceased trading, not active"
    )
    withdrawn = read_draft(perfect_score, b03.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    assert "B-03" not in [draft.thread for draft in list_queue(perfect_score)]
    assert [(d.item_id, d.outcome, d.rule, d.reason) for d in later.decisions[1:]] == [
        ("B-17", Outcome.SKIP, "Still trading", "Status is ceased trading, not active"),
        (str(b03.id), Outcome.WITHDRAWN, "Withdrawn", reason),
    ]


def test_another_contact_failing_a_rule_about_the_contact_withdraws_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    queue = list_queue(perfect_score)
    add_to_list(
        perfect_score,
        LATER,
        "B-17,Coastal Home Loans,mortgage broker,Robina,4226,broker,"
        "broker@coastalhomeloans.example,bought list,active,",
    )

    run_day(perfect_score, LATER, model)

    assert list_queue(perfect_score) == queue


def test_a_field_rule_that_says_nothing_about_withdrawal_withdraws_a_waiting_draft(
    tmp_path: Path,
) -> None:
    tidewater = make_tidewater(tmp_path)
    model = tidewater_model()
    run_day(tidewater, TIDEWATER_DAY_1, model)
    t101 = queued(tidewater, "T-101")
    shutil.rmtree(tidewater / "inbox" / "2027-02-02")
    later = tidewater / "inbox" / "2027-02-08" / "prospects.csv"
    later.parent.mkdir(parents=True)
    later.write_text(
        "ref,company,category,suburb,pcode,mail,remarks\n"
        "T-111,Bayside Realty,real estate agent,Geelong,3220,office@baysiderealty.example,\n",
        encoding="utf-8",
    )

    run_day(tidewater, date(2027, 2, 8), model)

    withdrawn = read_draft(tidewater, t101.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (
        DraftStatus.WITHDRAWN,
        "T-111 in the list of 2027-02-08 fails Melbourne: Postcode 3220 is outside Melbourne",
    )


def test_a_queued_draft_is_withdrawn_when_its_domain_is_added_to_the_do_not_contact_list(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b09 = queued(perfect_score, "B-09")
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("BanoraAccounting.example,2026-12-21\n")

    day_2 = run_day(perfect_score, DAY_2, model)

    reason = "Banora Accounting is on the do-not-contact list"
    withdrawn = read_draft(perfect_score, b09.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    assert "B-09" not in [draft.thread for draft in list_queue(perfect_score)]
    assert (str(b09.id), Outcome.WITHDRAWN, "Withdrawn", reason) in [
        (d.item_id, d.outcome, d.rule, d.reason) for d in day_2.decisions
    ]


def test_a_fact_change_is_recorded_once_and_running_its_date_again_reports_nothing_new(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    day_2 = run_day(perfect_score, DAY_2, model)

    again = run_day(perfect_score, DAY_2, model)
    later = run_day(perfect_score, LATER, model)

    assert [d.item_kind for d in day_2.decisions].count(ItemKind.FACT_CHANGE) == 1
    assert again.nothing_new
    assert later.nothing_new


def test_a_change_whose_own_date_was_never_run_is_recorded_by_the_next_run(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    add_to_list(perfect_score, LATER)

    later = run_day(perfect_score, LATER, model)

    assert later.run_id is not None
    assert [(d.item_kind, d.item_id) for d in later.decisions] == [
        (ItemKind.FACT_CHANGE, "2026-12-22 Booking time"),
        (ItemKind.DRAFT, str(old.id)),
    ]
    assert booking_time(list_facts_in_force(perfect_score, later.run_id)).detail == FIVE_DAYS
    assert read_draft(perfect_score, old.id).status is DraftStatus.WITHDRAWN


def write_fact_changes(client_folder: Path, run_date: date, content: str) -> Path:
    path = client_folder / "inbox" / run_date.isoformat() / "fact-changes.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_a_folder_not_named_as_an_inbox_date_is_none_and_its_fact_changes_are_never_applied(
    perfect_score: Path, model: FakeModel
) -> None:
    # 20261220 reads as a date, but an inbox folder is named as one is written: 2026-12-20.
    not_an_inbox = perfect_score / "inbox" / "20261220" / "fact-changes.csv"
    not_an_inbox.parent.mkdir()
    not_an_inbox.write_text("fact,new detail\nBooking time,Within 9 days.\n", encoding="utf-8")

    day_1 = run_day(perfect_score, DAY_1, model)

    assert day_1.run_id is not None
    assert ItemKind.FACT_CHANGE not in [d.item_kind for d in day_1.decisions]
    assert booking_time(list_facts_in_force(perfect_score, day_1.run_id)) == Fact(
        name="Booking time", detail=TWO_DAYS
    )
    assert read_simulation(perfect_score).dates == (DAY_1, DAY_2)


def test_changes_apply_in_date_order_and_only_once_their_date_has_come(
    perfect_score: Path, model: FakeModel
) -> None:
    seven_days = "Free reviews are currently booked within 7 business days."
    write_fact_changes(perfect_score, LATER, f"fact,new detail\nBooking time,{seven_days}\n")
    run_day(perfect_score, DAY_1, model)
    day_2 = run_day(perfect_score, DAY_2, model)
    add_to_list(perfect_score, LATER)

    later = run_day(perfect_score, LATER, model)

    assert day_2.run_id is not None
    assert later.run_id is not None
    assert booking_time(list_facts_in_force(perfect_score, day_2.run_id)).detail == FIVE_DAYS
    assert booking_time(list_facts_in_force(perfect_score, later.run_id)) == Fact(
        name="Booking time", detail=seven_days, changed_on=LATER, was=FIVE_DAYS
    )
    [change] = later.decisions
    assert (change.item_id, change.reason) == (
        "2026-12-28 Booking time",
        f'Now "{seven_days}"; no queued Draft used it; no approved email quoted it',
    )


def test_a_change_to_the_detail_already_in_force_says_so_and_withdraws_nothing(
    perfect_score: Path, model: FakeModel
) -> None:
    let_first_emails_quote_the_booking_time(perfect_score)
    model.by_default(Role.WRITER, quoting(5))
    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)
    queue = list_queue(perfect_score)
    write_fact_changes(perfect_score, LATER, f"fact,new detail\nBooking time,{FIVE_DAYS}\n")

    [change] = run_day(perfect_score, LATER, model).decisions

    assert change.reason == f'Unchanged: "{FIVE_DAYS}" was already in force'
    assert list_queue(perfect_score) == queue


#: Fact changes files a run must refuse, and words the cause must contain.
BROKEN_FACT_CHANGES = {
    "an unknown Fact": (
        "fact,new detail\nBooking times,Within 5 business days.\n",
        "changes the Fact 'Booking times', which the Fact sheet does not have",
    ),
    "other columns": (
        "fact,detail\nBooking time,Within 5 business days.\n",
        "no column 'new detail'",
    ),
    "a blank detail": ("fact,new detail\nBooking time,\n", "line 2 has no new detail"),
    "an unquoted comma": (
        "fact,new detail\nBooking time,Within 5 days, usually\n",
        "line 2 has more fields than the header",
    ),
}


@pytest.mark.parametrize("case", BROKEN_FACT_CHANGES)
def test_a_fact_changes_file_that_cannot_be_used_stops_the_run_before_any_model_call(
    perfect_score: Path, model: FakeModel, case: str
) -> None:
    content, cause = BROKEN_FACT_CHANGES[case]
    path = write_fact_changes(perfect_score, DAY_2, content)
    run_day(perfect_score, DAY_1, model)
    queue = list_queue(perfect_score)
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert (result.alert.path, cause in result.alert.cause) == (path, True)
    assert result.decisions == ()
    assert model.requests == []
    assert list_queue(perfect_score) == queue


def test_the_fact_sheet_file_is_never_rewritten(perfect_score: Path, model: FakeModel) -> None:
    before = (perfect_score / "fact-sheet.csv").read_bytes()

    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)

    assert (perfect_score / "fact-sheet.csv").read_bytes() == before
