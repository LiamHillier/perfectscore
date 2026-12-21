"""Day 1 for Perfect Score: a first email drafted into the Approval queue for each eligible
Business, decided by the Decider and written by the Writer (both the fake model here)."""

from datetime import date
from pathlib import Path

from outreach import DraftStatus, ItemKind, Outcome, list_queue, run_day
from outreach.model import Role
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
LATER = date(2026, 12, 28)
UNSUBSCRIBE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_day_1_queues_a_first_email_for_each_of_the_six_eligible_businesses(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    queue = list_queue(perfect_score)

    assert [(draft.thread, draft.business, draft.recipient, draft.status) for draft in queue] == [
        ("B-01", "Gold Coast Prestige Cars", "sales@gcprestige.example", DraftStatus.QUEUED),
        ("B-02", "Northside Finance Brokers", "hello@northsidefinance.example", DraftStatus.QUEUED),
        ("B-03", "Coastal Home Loans", "info@coastalhomeloans.example", DraftStatus.QUEUED),
        ("B-04", "Surf City Property Management", "rentals@surfcitypm.example", DraftStatus.QUEUED),
        ("B-09", "Banora Accounting", "office@banoraaccounting.example", DraftStatus.QUEUED),
        ("B-14", "GC Business Accountants", "partners@gcbizacc.example", DraftStatus.QUEUED),
    ]


def test_each_draft_holds_the_writers_email_and_the_facts_it_used(
    perfect_score: Path, model: FakeModel
) -> None:
    body = "Hello,\n\nPerfect Score offers a free credit file review.\n\nThe Perfect Score team"
    model.script(
        Role.WRITER,
        {"body": body, "facts_used": ["Free review", "Who we are"]},
        matching="office@banoraaccounting.example",
    )

    run_day(perfect_score, DAY_1, model)

    b09 = next(draft for draft in list_queue(perfect_score) if draft.thread == "B-09")
    assert b09.text == f"{body}\n\n{UNSUBSCRIBE}"
    assert b09.facts_used == ("Free review", "Who we are")


def test_code_appends_the_exact_unsubscribe_line_from_the_identity_file(
    perfect_score: Path, model: FakeModel
) -> None:
    edit(perfect_score / "identity.toml", UNSUBSCRIBE, "To stop these emails, reply STOP.")

    run_day(perfect_score, DAY_1, model)

    for draft in list_queue(perfect_score):
        assert draft.text == f"{FIRST_EMAIL['body']}\n\nTo stop these emails, reply STOP."


def test_code_sets_the_subject_from_the_identity_file(
    perfect_score: Path, model: FakeModel
) -> None:
    edit(
        perfect_score / "identity.toml",
        'first_email_subject = "Introducing Perfect Score"',
        'first_email_subject = "A free service for your declined customers"',
    )

    run_day(perfect_score, DAY_1, model)

    subjects = [draft.subject for draft in list_queue(perfect_score)]
    assert subjects == ["A free service for your declined customers"] * 6


def test_a_first_email_is_not_written_from_the_booking_time(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    for request in model.requests_for(Role.WRITER):
        assert "booked within 2 business days" not in request.system + request.user
        assert "A free credit file review: a specialist explains" in request.user


def test_the_facts_a_first_email_leaves_out_are_named_in_the_rules_file(
    perfect_score: Path, model: FakeModel
) -> None:
    edit(
        perfect_score / "rules.toml",
        'leave_out_facts = ["Booking time"]',
        'leave_out_facts = ["Free education"]',
    )
    model.by_default(Role.WRITER, {**FIRST_EMAIL, "facts_used": ["Who we are"]})

    run_day(perfect_score, DAY_1, model)

    for request in model.requests_for(Role.WRITER):
        assert "booked within 2 business days" in request.user
        assert "A free online credit education course" not in request.user


def test_the_writer_of_a_first_email_can_name_only_the_facts_it_was_given(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.WRITER,
        {**FIRST_EMAIL, "facts_used": ["Booking time"]},
        matching="hello@northsidefinance.example",
    )

    (b02,) = [d for d in run_day(perfect_score, DAY_1, model).decisions if d.item_id == "B-02"]

    # The Writer answers in a shape that lists the Facts it was given, so the real model cannot
    # name another; an answer that does anyway gives no usable answer.
    for request in model.requests_for(Role.WRITER):
        schema = request.output.model_json_schema()
        assert schema["properties"]["facts_used"]["items"]["enum"] == [
            "Who we are",
            "Free education",
            "Free review",
            "What we do",
            "What we can't do",
            "Your customer",
            "How to refer",
        ]
    assert b02.outcome is Outcome.DEFERRED
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]


def test_a_claimed_business_is_not_drafted_for_again(perfect_score: Path, model: FakeModel) -> None:
    run_day(perfect_score, DAY_1, model)
    later = perfect_score / "inbox" / LATER.isoformat()
    later.mkdir()
    (later / "prospects.csv").write_text(
        "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
        "B-16,Gold Coast Prestige Cars,car dealer,Southport,4215,finance manager,"
        'finance@GCPrestige.example,website,active,"Second contact, same dealership as B-01."\n',
        encoding="utf-8",
    )
    model.requests.clear()

    decisions = run_day(perfect_score, LATER, model).decisions

    (b16,) = [d for d in decisions if d.item_kind is ItemKind.PROSPECT]

    assert (b16.outcome, b16.rule, b16.reason) == (
        Outcome.SKIP,
        "One contact per Business",
        "Same Business as B-01, already Claimed",
    )
    assert model.requests == []
    assert [draft.thread for draft in list_queue(perfect_score)].count("B-01") == 1
