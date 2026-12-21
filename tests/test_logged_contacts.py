"""Logging a contact: someone outside the pipeline, such as another agent through the MCP server,
records that it contacted a Business, so the pipeline never contacts that Business again. The
Guarantees hold: nothing is drafted, approved or written to the Outbox."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    HandOffCause,
    HandOffRequest,
    ItemKind,
    NotFoundError,
    Outcome,
    RefusedError,
    RunStatus,
    approve_all,
    draft_from_handoff,
    list_handoffs,
    list_outbox,
    list_queue,
    list_threads,
    log_contact,
    open_handoff,
    read_thread,
    run_day,
)
from outreach.model import Role
from tests.answer_key import HOW_QUICKLY, answer_day_2, asked
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
DAY_3 = date(2026, 12, 23)
CONTACTED_AT = datetime(2026, 12, 20, 9, 15, tzinfo=timezone(timedelta(hours=10)))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
DRAFTED_AT = datetime(2026, 12, 23, 11, 0, tzinfo=timezone(timedelta(hours=10)))
B02 = "hello@northsidefinance.example"
NERANG = "dp@nerangmotors.example"
HOW_SOON = "Thanks for the call. How quickly can my customers be seen?"
MET_AT_BREAKFAST = "Met the sales manager at a dealer breakfast and left a flyer"


def test_a_logged_contact_makes_its_business_contacted_so_no_run_drafts_for_it(
    perfect_score: Path, model: FakeModel
) -> None:
    logged = log_contact(
        perfect_score,
        "sales@gcprestige.example",
        "Gold Coast Prestige Cars",
        MET_AT_BREAKFAST,
        CONTACTED_AT,
    )

    result = run_day(perfect_score, DAY_1, model)

    assert (logged.business.domain, logged.business.state) == (
        "gcprestige.example",
        BusinessState.CONTACTED,
    )
    [b01] = [d for d in result.decisions if d.item_id == "B-01"]
    assert (b01.outcome, b01.rule, b01.reason) == (
        Outcome.SKIP,
        "One contact per Business",
        "Same Business as gcprestige.example, already Contacted",
    )
    assert "gcprestige.example" not in {
        d.recipient.partition("@")[2] for d in list_queue(perfect_score)
    }


def test_a_logged_contact_drafts_nothing_and_writes_nothing_to_the_outbox(
    perfect_score: Path,
) -> None:
    logged = log_contact(
        perfect_score, " Sales@GCPrestige.example ", "Gold Coast Prestige Cars", "Met", CONTACTED_AT
    )

    assert list_outbox(perfect_score) == []
    assert not (perfect_score / "outbox.jsonl").exists()
    assert list_queue(perfect_score) == []
    thread = read_thread(perfect_score, "gcprestige.example")
    assert (thread.business, thread.messages, thread.drafts) == (logged.business, (), ())
    assert (logged.summary, logged.contacted_at) == ("Met", CONTACTED_AT)


@pytest.mark.parametrize(
    ("email", "business", "summary", "reason"),
    [
        (
            "  ",
            "Gold Coast Prestige Cars",
            "Met",
            "A logged contact needs an email address or domain",
        ),
        (
            "sales@",
            "Gold Coast Prestige Cars",
            "Met",
            "A logged contact needs an email address or domain",
        ),
        (
            "sales@gc prestige",
            "Gold Coast Prestige Cars",
            "Met",
            'No email domain in "sales@gc prestige"',
        ),
        ("gcprestige.example", " ", "Met", "A logged contact needs the Business's name"),
        ("gcprestige.example", "Gold Coast Prestige Cars", " ", "A logged contact needs a summary"),
    ],
)
def test_a_contact_with_something_missing_is_refused_and_changes_nothing(
    perfect_score: Path, email: str, business: str, summary: str, reason: str
) -> None:
    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, email, business, summary, CONTACTED_AT)

    assert refused.value.reason == reason
    assert list_threads(perfect_score) == []
    with pytest.raises(NotFoundError):
        read_thread(perfect_score, "gcprestige.example")


def add_reply(client_folder: Path, day: date, thread: str, message: str) -> None:
    """A replies file for the day holding one reply on the Thread."""
    replies = client_folder / "inbox" / day.isoformat() / "replies.csv"
    replies.parent.mkdir(parents=True)
    replies.write_text(
        f'thread,received_at,message\n{thread},{day.isoformat()}T10:00+10:00,"{message}"\n',
        encoding="utf-8",
    )


def test_a_reply_on_a_logged_contacts_thread_goes_to_a_person_as_there_is_no_email_to_answer(
    perfect_score: Path, model: FakeModel
) -> None:
    log_contact(perfect_score, NERANG, "Nerang Motors", "Called the dealer principal", CONTACTED_AT)
    add_reply(perfect_score, DAY_3, "nerangmotors.example", HOW_SOON)
    model.script(Role.DECIDER, asked(HOW_QUICKLY), matching=HOW_SOON)

    result = run_day(perfect_score, DAY_3, model)

    [decision] = [d for d in result.decisions if d.item_kind is ItemKind.REPLY]
    assert (decision.outcome, decision.rule, decision.reason) == (
        Outcome.HAND_OFF,
        "Unknown Thread",
        "No email from the pipeline in Thread nerangmotors.example to answer in, so passed to "
        "a person",
    )
    [handoff] = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.business, handoff.cause, handoff.summary) == (
        "nerangmotors.example",
        "Nerang Motors",
        HandOffCause.UNKNOWN_THREAD,
        "Reply on Thread nerangmotors.example, a contact logged from outside the pipeline with "
        f'no email to answer in: "{HOW_SOON}"',
    )
    assert list_queue(perfect_score) == []
    assert result.status is RunStatus.COMPLETED


@pytest.mark.parametrize("opened_by", ["a run", "an agent"])
def test_guidance_on_a_logged_contacts_thread_is_refused_before_any_model_call(
    perfect_score: Path, model: FakeModel, opened_by: str
) -> None:
    log_contact(perfect_score, NERANG, "Nerang Motors", "Called the dealer principal", CONTACTED_AT)
    if opened_by == "a run":
        add_reply(perfect_score, DAY_3, "nerangmotors.example", HOW_SOON)
        model.script(Role.DECIDER, asked(HOW_QUICKLY), matching=HOW_SOON)
        run_day(perfect_score, DAY_3, model)
        [handoff] = list_handoffs(perfect_score)
    else:
        handoff = open_handoff(
            perfect_score,
            HandOffRequest(
                thread="nerangmotors.example",
                business=None,
                cause=HandOffCause.AGENT,
                summary="Wants a call back about bulk bookings",
                run_id=None,
                item_kind=ItemKind.THREAD,
                item_id="nerangmotors.example",
            ),
        )
    model.requests.clear()

    with pytest.raises(RefusedError) as refused:
        draft_from_handoff(perfect_score, handoff.id, "Offer a call on Monday", DRAFTED_AT, model)

    assert refused.value.reason == (
        "Nerang Motors was contacted outside the pipeline, so Thread nerangmotors.example has "
        f"no email to draft in; resolve Hand-off {handoff.id} with a note instead"
    )
    assert model.requests == []
    assert list_handoffs(perfect_score) == [handoff]
    assert list_queue(perfect_score) == []


def test_a_stop_on_a_logged_contacts_thread_suppresses_its_business(
    perfect_score: Path, model: FakeModel
) -> None:
    log_contact(perfect_score, NERANG, "Nerang Motors", "Called the dealer principal", CONTACTED_AT)
    add_reply(perfect_score, DAY_3, "nerangmotors.example", "Remove me from your list.")

    result = run_day(perfect_score, DAY_3, model)

    [decision] = [d for d in result.decisions if d.item_kind is ItemKind.REPLY]
    assert decision.outcome is Outcome.STOP
    assert read_thread(perfect_score, "nerangmotors.example").business.state is (
        BusinessState.SUPPRESSED
    )


def test_logging_a_contact_for_a_suppressed_business_is_refused_with_the_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)  # B-02 asks to be removed: a Stop

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, B02, "Northside Finance Brokers", "Called them", CONTACTED_AT)

    assert (
        refused.value.reason
        == "Northside Finance Brokers is Suppressed: it asked not to be contacted"
    )
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED


def test_logging_a_contact_for_a_business_already_contacted_is_refused_with_the_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, "gcprestige.example", "GC Prestige", "Called", CONTACTED_AT)

    assert refused.value.reason == (
        "Gold Coast Prestige Cars is already Contacted (Thread B-01): "
        "a Business is never Claimed or Contacted twice"
    )


def test_a_contact_logged_twice_is_refused_the_second_time(perfect_score: Path) -> None:
    log_contact(perfect_score, B02, "Northside Finance Brokers", "Called", CONTACTED_AT)

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, B02, "Northside Finance Brokers", "Called again", CONTACTED_AT)

    assert refused.value.reason == (
        "Northside Finance Brokers is already Contacted (Thread northsidefinance.example): "
        "a Business is never Claimed or Contacted twice"
    )


def test_logging_a_contact_for_a_business_with_a_draft_waiting_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, B02, "Northside Finance Brokers", "Called", CONTACTED_AT)

    assert refused.value.reason == (
        "Northside Finance Brokers is already Claimed (Thread B-02): "
        "a Business is never Claimed or Contacted twice"
    )
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.CLAIMED


def test_logging_a_contact_for_a_business_on_the_do_not_contact_list_is_refused(
    perfect_score: Path,
) -> None:
    with pytest.raises(RefusedError) as refused:
        log_contact(
            perfect_score, "Sales@RedcliffeCars.example", "Redcliffe Car Sales", "Hi", CONTACTED_AT
        )

    assert refused.value.reason == "Redcliffe Car Sales is on the do-not-contact list"
    with pytest.raises(NotFoundError):
        read_thread(perfect_score, "redcliffecars.example")


@pytest.mark.parametrize(
    "email",
    [
        "Sales <Sales@GCPrestige.example>",
        "mailto:sales@gcprestige.example?subject=Hi",
        "sales@gcprestige.example.",
        "@GCPrestige.example",
        "gcprestige.example",
    ],
)
def test_a_logged_contact_is_identified_by_its_domain_however_the_address_is_written(
    perfect_score: Path, email: str
) -> None:
    logged = log_contact(perfect_score, email, "Gold Coast Prestige Cars", "Met", CONTACTED_AT)

    assert (logged.business.domain, logged.business.thread) == (
        "gcprestige.example",
        "gcprestige.example",
    )


def test_a_contact_naming_two_addresses_is_refused_and_changes_nothing(perfect_score: Path) -> None:
    with pytest.raises(RefusedError) as refused:
        log_contact(
            perfect_score,
            "sales@gcprestige.example; hello@northsidefinance.example",
            "Gold Coast Prestige Cars",
            "Met",
            CONTACTED_AT,
        )

    assert refused.value.reason == (
        'More than one email address in "sales@gcprestige.example; '
        'hello@northsidefinance.example": log each alone'
    )
    assert list_threads(perfect_score) == []


@pytest.mark.parametrize(
    ("drafted", "email"),
    [
        ("sales@gcprestige.example", "sales@mail.gcprestige.example"),
        ("sales@finance.gcprestige.example", "gcprestige.example"),
    ],
)
def test_a_contact_at_a_business_already_contacted_at_its_domain_or_a_subdomain_is_refused(
    perfect_score: Path, model: FakeModel, drafted: str, email: str
) -> None:
    prospects = perfect_score / "inbox" / "2026-12-21" / "prospects.csv"
    text = prospects.read_text(encoding="utf-8")
    prospects.write_text(text.replace("sales@gcprestige.example", drafted), encoding="utf-8")
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, email, "GC Prestige", "Called", CONTACTED_AT)

    assert refused.value.reason == (
        "Gold Coast Prestige Cars is already Contacted (Thread B-01): "
        "a Business is never Claimed or Contacted twice"
    )


def test_a_contact_at_a_subdomain_of_a_domain_on_the_do_not_contact_list_is_refused(
    perfect_score: Path,
) -> None:
    with pytest.raises(RefusedError) as refused:
        log_contact(
            perfect_score, "sales@mail.redcliffecars.example", "Redcliffe", "Hi", CONTACTED_AT
        )

    assert refused.value.reason == "Redcliffe is on the do-not-contact list"
    assert list_threads(perfect_score) == []


def test_a_contact_whose_domain_names_another_businesss_thread_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    prospects = perfect_score / "inbox" / "2026-12-21" / "prospects.csv"
    text = prospects.read_text(encoding="utf-8")
    prospects.write_text(text.replace("B-14,", "nerangmotors.example,", 1), encoding="utf-8")
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(RefusedError) as refused:
        log_contact(perfect_score, NERANG, "Nerang Motors", "Called", CONTACTED_AT)

    assert refused.value.reason == (
        "Thread nerangmotors.example is already GC Business Accountants's, so "
        "nerangmotors.example cannot name the Thread of a logged contact"
    )
