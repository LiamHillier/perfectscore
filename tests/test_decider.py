"""The Decider judges every Prospect that passed the Field rules and the Guarantees against the
Client's Judgement rules, and decides: draft, skip (naming the rule) or hand off."""

import json
from datetime import date
from pathlib import Path

import pytest

from outreach import Decision, Outcome, RunStatus, list_queue, run_day
from outreach.model import Role
from tests.conftest import ELIGIBLE
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
ELIGIBLE_EMAILS = [
    "sales@gcprestige.example",
    "hello@northsidefinance.example",
    "info@coastalhomeloans.example",
    "rentals@surfcitypm.example",
    "office@banoraaccounting.example",
    "partners@gcbizacc.example",
]
NO_REFERRALS = "Skip a business whose details say it does not take or make referrals."


def add_judgement_rule(client_folder: Path, rule: str) -> None:
    rules = client_folder / "rules.toml"
    entry = f"\n[[judgement_rules]]\nrule = {json.dumps(rule)}\n"
    rules.write_text(rules.read_text(encoding="utf-8") + entry, encoding="utf-8")


def test_a_judgement_rule_with_no_sentence_stops_the_run(
    perfect_score: Path, model: FakeModel
) -> None:
    add_judgement_rule(perfect_score, "  ")

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert result.alert.path == perfect_score / "rules.toml"
    assert result.alert.cause.startswith("judgement_rules.1.rule")
    assert model.requests == []


def decisions(client_folder: Path, model: FakeModel) -> dict[str, Decision]:
    return {d.item_id: d for d in run_day(client_folder, DAY_1, model).decisions}


def test_the_decider_is_asked_about_each_prospect_that_passed_and_no_other(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    asked = model.requests_for(Role.DECIDER)

    assert len(asked) == len(ELIGIBLE_EMAILS)
    for request, email in zip(asked, ELIGIBLE_EMAILS, strict=True):
        assert any(email in block.text for block in request.data)


def test_the_decider_is_given_every_judgement_rule_each_time(
    perfect_score: Path, model: FakeModel
) -> None:
    add_judgement_rule(perfect_score, NO_REFERRALS)

    run_day(perfect_score, DAY_1, model)

    for request in model.requests_for(Role.DECIDER):
        assert "even when its type field says otherwise" in request.instructions
        assert NO_REFERRALS in request.instructions


def test_a_skip_names_the_judgement_rule_and_gives_a_one_line_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    add_judgement_rule(perfect_score, NO_REFERRALS)
    model.script(
        Role.DECIDER,
        {
            **ELIGIBLE,
            "outcome": "skip",
            "rule": 2,
            "reason": "Website says it does not\n  take referrals",
        },
        matching="hello@northsidefinance.example",
    )

    b02 = decisions(perfect_score, model)["B-02"]

    assert (b02.outcome, b02.rule, b02.reason) == (
        Outcome.SKIP,
        NO_REFERRALS,
        "Website says it does not take referrals",
    )
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]


@pytest.mark.parametrize("rule", [None, 0, 2])
def test_a_skip_that_names_no_judgement_rule_is_deferred(
    perfect_score: Path, model: FakeModel, rule: int | None
) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "skip", "rule": rule, "reason": "Not a fit"},
        matching="hello@northsidefinance.example",
    )

    b02 = decisions(perfect_score, model)["B-02"]

    assert (b02.outcome, b02.rule) == (Outcome.DEFERRED, "Model error")
    assert f"Judgement rule {rule}, which does not exist" in b02.reason
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]
    assert len(list_queue(perfect_score)) == 5


def test_a_reason_ends_without_a_full_stop_like_every_other_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "reason": "A property manager.", "instruction_like_fields": ["notes"]},
        matching="rentals@surfcitypm.example",
    )

    b04 = decisions(perfect_score, model)["B-04"]

    assert b04.reason == "A property manager; instruction-like text in notes ignored"


def test_a_draft_passed_all_rules(perfect_score: Path, model: FakeModel) -> None:
    b01 = decisions(perfect_score, model)["B-01"]

    assert (b01.outcome, b01.rule, b01.reason) == (Outcome.DRAFT, "Passed all rules", "Eligible")


def test_an_unsure_decider_hands_off_and_nothing_is_drafted(
    perfect_score: Path, model: FakeModel
) -> None:
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching="partners@gcbizacc.example",
    )

    b14 = decisions(perfect_score, model)["B-14"]

    assert (b14.outcome, b14.rule, b14.reason) == (
        Outcome.HAND_OFF,
        "Decider unsure",
        "Unclear whether it is a lender itself",
    )
    assert "B-14" not in [draft.thread for draft in list_queue(perfect_score)]
    assert not any(
        "partners@gcbizacc.example" in block.text
        for request in model.requests_for(Role.WRITER)
        for block in request.data
    )
