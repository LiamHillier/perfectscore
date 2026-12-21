"""The Client's setup, read from its folder: what the pipeline works from, read-only."""

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from outreach import (
    Fact,
    NeverContact,
    NeverContactSource,
    SetupIdentity,
    SetupPart,
    SetupProblem,
    read_setup,
    run_day,
)
from tests.fakes.model import FakeModel
from tests.made_up_client import make_tidewater

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)


def test_setup_shows_how_the_client_appears_from_its_identity_file(perfect_score: Path) -> None:
    setup = read_setup(perfect_score)

    assert setup.identity == SetupIdentity(
        name="Perfect Score",
        sender_name="Perfect Score",
        sign_off="The Perfect Score team",
        unsubscribe_line=(
            'If you would rather not hear from us, reply "remove me" and we will not contact '
            "you again."
        ),
        first_email_subject="Introducing Perfect Score",
        tagline="ACL 562270",
    )


def test_setup_shows_the_skill_the_writer_loads_as_its_file_gives_it(perfect_score: Path) -> None:
    setup = read_setup(perfect_score)

    assert setup.skill is not None
    assert setup.skill.name == "perfect-score-outreach"
    assert setup.skill.description.startswith(
        "Business rules and tone for Perfect Score's emails to referral partners."
    )
    assert setup.skill.body.startswith("# Writing to Perfect Score's referral partners\n\n")
    assert "- Never promise approval, a score, a removal or a timeframe.\n" in setup.skill.body
    assert setup.skill.body.endswith("and the business never sends their details.")


def test_setup_lists_the_field_rules_in_file_order_as_the_rules_file_writes_them(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)

    assert setup.rules is not None
    assert [
        (rule.name, rule.field, rule.operator, rule.value, rule.withdraws_queued_draft)
        for rule in setup.rules.field_rules
    ] == [
        ("Not a competitor", "type", "is not one of", ["credit repair"], True),
        ("Not a debt collector", "type", "is not one of", ["debt collector"], True),
        (
            "Target business type",
            "type",
            "is one of",
            ["car dealer", "finance broker", "mortgage broker", "property manager", "accountant"],
            True,
        ),
        ("Service area", "postcode", "in ranges", ["4000-4299", "2485-2486"], True),
        ("Published email", "email", "is not empty", None, False),
        ("Email from own website", "email_source", "equals", "website", False),
        ("Still trading", "status", "equals", "active", True),
    ]


def test_setup_gives_the_judgement_rules_as_their_sentences_and_the_fixed_guarantees(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)

    assert setup.rules is not None
    assert setup.rules.judgement_rules == (
        "Skip a business that is a credit repair business (a competitor) or a debt collector, "
        "even when its type field says otherwise.",
    )
    assert setup.guarantees == (
        "A Business is never Claimed or Contacted twice.",
        "A Stop is permanent.",
        "The do-not-contact list is honoured.",
        "Only a person's approval writes to the Outbox.",
        "No Fact sheet means no Drafts.",
    )


def test_setup_gives_the_handoff_topics_stop_keywords_and_promise_wording_from_the_rules_file(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)

    assert setup.rules is not None
    assert setup.rules.handoff_topics == (
        "referral fees",
        "commissions",
        "partnership terms",
        "meetings",
        "call-backs",
    )
    assert setup.rules.stop_keywords[:3] == ("remove me", "remove us", "unsubscribe")
    assert len(setup.rules.stop_keywords) == 14
    assert setup.rules.promise_wording[:2] == ("we guarantee", "we can guarantee")
    assert setup.rules.promise_wording[-1] == "100%"


def test_before_any_run_the_fact_sheet_in_force_is_the_file_as_it_stands(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)

    assert setup.fact_sheet is not None
    assert setup.fact_sheet.as_at is None
    assert [fact.name for fact in setup.fact_sheet.facts] == [
        "Who we are",
        "Free education",
        "Free review",
        "What we do",
        "What we can't do",
        "Booking time",
        "Your customer",
        "How to refer",
    ]
    assert setup.fact_sheet.facts[5] == Fact(
        "Booking time", "Free reviews are currently booked within 2 business days."
    )


def test_the_fact_sheet_in_force_for_the_latest_run_shows_a_changed_fact_with_its_date_and_was(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)

    setup = read_setup(perfect_score)

    assert setup.fact_sheet is not None
    assert setup.fact_sheet.as_at == DAY_2
    assert setup.fact_sheet.facts[5] == Fact(
        "Booking time",
        "Free reviews are currently booked within 5 business days (was 2).",
        changed_on=DAY_2,
        was="Free reviews are currently booked within 2 business days.",
    )
    assert setup.fact_sheet.facts[0] == Fact(
        "Who we are",
        "Perfect Score, a credit repair business holding Australian Credit Licence 562270.",
    )


def test_the_never_contact_list_holds_the_do_not_contact_list_and_the_suppressions(
    perfect_score: Path, model: FakeModel
) -> None:
    assert read_setup(perfect_score).never_contact == (
        NeverContact(
            domain="redcliffecars.example",
            source=NeverContactSource.DO_NOT_CONTACT_LIST,
            since=date(2026, 10, 14),
        ),
    )
    run_day(perfect_score, DAY_1, model)
    run_day(perfect_score, DAY_2, model)

    assert read_setup(perfect_score).never_contact == (
        NeverContact(
            domain="redcliffecars.example",
            source=NeverContactSource.DO_NOT_CONTACT_LIST,
            since=date(2026, 10, 14),
        ),
        NeverContact(
            domain="northsidefinance.example",
            source=NeverContactSource.STOP,
            since=DAY_2,
            business="Northside Finance Brokers",
            thread="B-02",
            reply="B-02 2026-12-21T15:45+10:00",
        ),
    )


# --- Files a run would stop on --------------------------------------------------------------


def test_a_rules_file_that_fails_validation_is_reported_with_the_message_a_run_stops_with(
    perfect_score: Path, model: FakeModel
) -> None:
    rules = perfect_score / "rules.toml"
    rules.write_text(
        rules.read_text(encoding="utf-8").replace('operator = "in ranges"', 'operator = "near"'),
        encoding="utf-8",
    )

    setup = read_setup(perfect_score)
    stopped = run_day(perfect_score, DAY_1, model)

    assert setup.rules is None
    [problem] = setup.problems
    assert problem.part is SetupPart.RULES
    assert problem.path == rules
    assert problem.cause.startswith("field rule 'Service area': unknown operator 'near'")
    assert stopped.alert is not None
    assert (problem.path, problem.cause) == (stopped.alert.path, stopped.alert.cause)
    assert setup.identity is not None
    assert setup.fact_sheet is not None


def test_an_identity_file_that_fails_validation_is_reported_and_the_rest_still_shows(
    perfect_score: Path, model: FakeModel
) -> None:
    identity = perfect_score / "identity.toml"
    identity.write_text(
        identity.read_text(encoding="utf-8").replace("sign_off =", "signoff ="), encoding="utf-8"
    )

    setup = read_setup(perfect_score)
    stopped = run_day(perfect_score, DAY_1, model)

    assert setup.identity is None
    [problem] = setup.problems
    assert problem.part is SetupPart.IDENTITY
    assert "sign_off: Field required" in problem.cause
    assert stopped.alert is not None
    assert (problem.path, problem.cause) == (stopped.alert.path, stopped.alert.cause)
    assert setup.rules is not None
    assert setup.skill is not None


def test_a_missing_fact_sheet_shows_that_it_is_missing(perfect_score: Path) -> None:
    (perfect_score / "fact-sheet.csv").unlink()

    setup = read_setup(perfect_score)

    assert setup.fact_sheet is None
    assert setup.problems == (
        SetupProblem(SetupPart.FACT_SHEET, perfect_score / "fact-sheet.csv", "file is missing"),
    )
    assert setup.rules is not None
    assert len(setup.never_contact) == 1


# --- Another Client ---------------------------------------------------------------------------


def test_another_client_shows_its_own_setup_and_nothing_of_perfect_score(tmp_path: Path) -> None:
    tidewater = make_tidewater(tmp_path)

    setup = read_setup(tidewater)

    assert setup.problems == ()
    assert setup.identity is not None
    assert (setup.identity.name, setup.identity.tagline) == ("Tidewater Home Loans", None)
    assert setup.skill is not None
    assert setup.skill.name == "tidewater-referrals"
    assert setup.skill.body == "# Writing for Tidewater\n\nKeep it short. Never quote a rate."
    assert setup.rules is not None
    assert [
        (rule.name, rule.field, rule.operator, rule.value, rule.withdraws_queued_draft)
        for rule in setup.rules.field_rules
    ] == [
        ("Agents only", "category", "is one of", ["real estate agent", "conveyancer"], True),
        ("Melbourne", "pcode", "in ranges", ["3000-3207"], True),
    ]
    assert setup.rules.judgement_rules == ("Skip an agency that sells only commercial property.",)
    assert setup.rules.handoff_topics == ("rates", "exclusivity")
    assert setup.rules.stop_keywords == ("no thanks",)
    assert setup.rules.promise_wording == ("lowest rate",)
    assert setup.fact_sheet is not None
    assert [fact.name for fact in setup.fact_sheet.facts] == [
        "Who we are",
        "What we do",
        "Cost to the buyer",
        "Response time",
    ]
    assert setup.never_contact == (
        NeverContact("rivalhomes.example", NeverContactSource.DO_NOT_CONTACT_LIST, since=None),
    )
    assert "Perfect Score" not in json.dumps(asdict(setup), default=str)
