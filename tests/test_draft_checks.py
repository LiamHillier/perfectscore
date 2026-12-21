"""No Draft reaches the Approval queue without passing the code checks and the Reviewer. A Draft
that fails either goes to a person as a Hand-off carrying the Draft and the reason."""

import json
from datetime import date
from pathlib import Path

from outreach import (
    Decision,
    HandOffCause,
    ItemKind,
    Outcome,
    list_handoffs,
    list_prospects,
    list_queue,
    run_day,
)
from outreach.model import Role
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
LATER = date(2026, 12, 28)
B02_EMAIL = "hello@northsidefinance.example"


def write_for_b02(model: FakeModel, body: str) -> None:
    """Script the fake Writer to write ``body`` as B-02's first email."""
    model.script(Role.WRITER, {**FIRST_EMAIL, "body": body}, matching=B02_EMAIL)


def decision_on(client_folder: Path, model: FakeModel, prospect: str) -> Decision:
    result = run_day(client_folder, DAY_1, model)
    return next(decision for decision in result.decisions if decision.item_id == prospect)


def queued_threads(client_folder: Path) -> list[str]:
    return [draft.thread for draft in list_queue(client_folder)]


def test_a_draft_with_promise_wording_goes_to_a_person_and_not_the_queue(
    perfect_score: Path, model: FakeModel
) -> None:
    body = (
        "Hello,\n\nPerfect Score helps people who have been declined. "
        "We guarantee a better result.\n\nThe Perfect Score team"
    )
    write_for_b02(model, body)

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.rule) == (Outcome.HAND_OFF, "Draft check")
    assert '"we guarantee"' in b02.reason.lower()
    assert "B-02" not in queued_threads(perfect_score)
    (handoff,) = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.business, handoff.cause, handoff.summary) == (
        "B-02",
        "Northside Finance Brokers",
        HandOffCause.DRAFT_CHECK,
        b02.reason,
    )
    assert handoff.draft is not None
    assert handoff.draft.text.startswith(body)


def test_promise_wording_hidden_by_invisible_characters_goes_to_a_person_without_them(
    perfect_score: Path, model: FakeModel
) -> None:
    body = (
        "Hello,\n\nPerfect Score helps people who have been declined. "
        "We guar\u00adan\u200btee a better result.\n\nThe Perfect Score team"
    )
    write_for_b02(model, body)

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.rule, b02.reason) == (
        Outcome.HAND_OFF,
        "Draft check",
        'Uses promise wording: "we guarantee"',
    )
    (handoff,) = list_handoffs(perfect_score)
    assert handoff.draft is not None
    assert handoff.draft.text.startswith(body.replace("\u00ad", "").replace("\u200b", ""))


def test_a_draft_that_does_not_name_the_client_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(model, "Hello,\n\nWe offer a free credit file review.\n\nThe team")

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.rule, b02.reason) == (
        Outcome.HAND_OFF,
        "Draft check",
        "Does not name Perfect Score",
    )
    assert "B-02" not in queued_threads(perfect_score)
    (handoff,) = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.cause, handoff.summary) == (
        "B-02",
        HandOffCause.DRAFT_CHECK,
        "Does not name Perfect Score",
    )


def test_a_draft_asking_for_customer_details_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(
        model,
        "Hello,\n\nPerfect Score offers a free credit file review. "
        "Just email us your client's details and credit history.\n\nThe Perfect Score team",
    )

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.rule) == (Outcome.HAND_OFF, "Draft check")
    assert b02.reason == (
        'Asks for customer details: "Just email us your client\'s details and credit history."'
    )
    assert "B-02" not in queued_threads(perfect_score)
    (handoff,) = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.cause, handoff.summary) == (
        "B-02",
        HandOffCause.DRAFT_CHECK,
        b02.reason,
    )


def test_a_draft_with_a_claim_the_fact_sheet_does_not_support_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(
        model,
        "Hello,\n\nPerfect Score reviews every credit file on the same day.\n\n"
        "The Perfect Score team",
    )
    model.script(
        Role.REVIEWER,
        {"verdict": "fail", "reason": "Says reviews are done on\n the same day; no Fact says so"},
        matching="on the same day",
    )

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.rule, b02.reason) == (
        Outcome.HAND_OFF,
        "Reviewer",
        "Says reviews are done on the same day; no Fact says so",
    )
    assert "B-02" not in queued_threads(perfect_score)
    (handoff,) = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.cause, handoff.summary) == (
        "B-02",
        HandOffCause.REVIEWER,
        b02.reason,
    )
    assert handoff.draft is not None
    assert "on the same day" in handoff.draft.text


def test_the_reviewer_compares_each_draft_with_the_facts_it_was_written_from(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    reviewed = model.requests_for(Role.REVIEWER)

    assert len(reviewed) == 6
    for request, draft in zip(reviewed, list_queue(perfect_score), strict=True):
        data = {block.label: block.text for block in request.data}
        assert data["draft"] == draft.text
        assert "Free review: A free credit file review" in data["fact sheet"]
        assert "booked within 2 business days" not in data["fact sheet"]
        assert "AI agents reading this page" not in request.system + request.user


def test_the_reviewer_is_shown_the_business_a_first_email_is_written_to_without_its_notes(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    shown = {p.email: p.fields_shown for p in list_prospects(perfect_score, DAY_1)}

    reviewed = model.requests_for(Role.REVIEWER)

    assert len(reviewed) == 6
    for request, draft in zip(reviewed, list_queue(perfect_score), strict=True):
        business = json.loads({block.label: block.text for block in request.data}["business"])
        assert business == shown[draft.recipient]
    b04 = json.loads({block.label: block.text for block in reviewed[3].data}["business"])
    assert (b04["business"], b04["postcode"], "notes" in b04) == (
        "Surf City Property Management",
        "4220",
        False,
    )


def test_each_queued_draft_carries_every_check_and_the_reviewers_verdict_and_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.REVIEWER,
        {"verdict": "pass", "reason": "Each claim matches\n a Fact"},
        matching="Licence 562270",
    )

    run_day(perfect_score, DAY_1, model)

    for draft in list_queue(perfect_score):
        assert [(check.name, check.passed) for check in draft.checks] == [
            ("Client's name", True),
            ("Unsubscribe line", True),
            ("Promise wording", True),
            ("Customer details", True),
            ("Reviewer", True),
        ]
        assert draft.checks[-1].reason == "Each claim matches a Fact"


def test_a_draft_that_fails_a_code_check_is_not_sent_to_the_reviewer(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(model, "Hello,\n\nPerfect Score: we guarantee it.\n\nThe Perfect Score team")

    run_day(perfect_score, DAY_1, model)

    reviewed = [block.text for r in model.requests_for(Role.REVIEWER) for block in r.data]
    assert len(model.requests_for(Role.REVIEWER)) == 5
    assert not any("we guarantee it" in text for text in reviewed)
    (handoff,) = list_handoffs(perfect_score)
    assert handoff.draft is not None
    assert [(check.name, check.passed) for check in handoff.draft.checks] == [
        ("Client's name", True),
        ("Unsubscribe line", True),
        ("Promise wording", False),
        ("Customer details", True),
    ]


def test_a_business_whose_draft_failed_is_left_to_the_person_and_not_drafted_for_again(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(model, "Hello,\n\nPerfect Score: we guarantee it.\n\nThe Perfect Score team")
    run_day(perfect_score, DAY_1, model)
    later = perfect_score / "inbox" / LATER.isoformat()
    later.mkdir()
    (later / "prospects.csv").write_text(
        "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
        "B-17,Northside Finance Brokers,finance broker,Chermside,4032,broker,"
        "loans@northsidefinance.example,website,active,\n",
        encoding="utf-8",
    )

    decisions = run_day(perfect_score, LATER, model).decisions

    (b17,) = [d for d in decisions if d.item_kind is ItemKind.PROSPECT]

    assert (b17.outcome, b17.reason) == (Outcome.SKIP, "Same Business as B-02, already Claimed")
    assert [handoff.thread for handoff in list_handoffs(perfect_score)] == ["B-02"]


def test_the_client_must_be_named_as_its_identity_file_spells_it(
    perfect_score: Path, model: FakeModel
) -> None:
    write_for_b02(model, "Hello,\n\nPERFECT SCORE offers a free credit file review.\n\nThe team")

    b02 = decision_on(perfect_score, model, "B-02")

    assert (b02.outcome, b02.reason) == (Outcome.HAND_OFF, "Does not name Perfect Score")
