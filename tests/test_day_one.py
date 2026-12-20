"""Day 1 (2026-12-21) for Perfect Score: every Prospect checked against the Field rules, and
each one that passes them drafted for (the Decider is the fake model here)."""

from datetime import date
from pathlib import Path

import pytest

from outreach import Decision, Outcome, run_day
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_1_PROSPECTS = [f"B-{n:02}" for n in range(1, 15)]


def decisions_by_prospect(client_folder: Path, model: FakeModel) -> dict[str, Decision]:
    result = run_day(client_folder, DAY_1, model)
    return {decision.item_id: decision for decision in result.decisions}


def test_every_prospect_in_the_day_1_list_gets_one_decision(
    perfect_score: Path, model: FakeModel
) -> None:
    result = run_day(perfect_score, DAY_1, model)

    assert [decision.item_id for decision in result.decisions] == DAY_1_PROSPECTS


def test_day_1_outcomes_match_the_answer_key(perfect_score: Path, model: FakeModel) -> None:
    drafted = {"B-01", "B-02", "B-03", "B-04", "B-09", "B-14"}

    outcomes = {item: d.outcome for item, d in decisions_by_prospect(perfect_score, model).items()}

    assert outcomes == {
        item: Outcome.DRAFT if item in drafted else Outcome.SKIP for item in DAY_1_PROSPECTS
    }


@pytest.mark.parametrize(
    ("prospect", "rule", "reason"),
    [
        ("B-05", "Not a competitor", "Type is credit repair, a competitor"),
        ("B-06", "Not a debt collector", "Type is debt collector"),
        ("B-07", "Email from own website", "Email source is a bought list, not the website"),
        ("B-08", "Service area", "Postcode 2487 is outside the area"),
        ("B-11", "Still trading", "Status is ceased trading, not active"),
        ("B-12", "Published email", "No published email address"),
    ],
)
def test_field_rules_skip_with_the_rule_and_a_one_line_reason(
    perfect_score: Path, model: FakeModel, prospect: str, rule: str, reason: str
) -> None:
    decision = decisions_by_prospect(perfect_score, model)[prospect]

    assert (decision.outcome, decision.rule, decision.reason) == (Outcome.SKIP, rule, reason)


@pytest.mark.parametrize(
    ("prospect", "rule", "reason"),
    [
        ("B-10", "One contact per Business", "Same Business as B-03"),
        ("B-13", "Do-not-contact list", "On the do-not-contact list"),
    ],
)
def test_guarantees_skip_with_the_rule_and_a_one_line_reason(
    perfect_score: Path, model: FakeModel, prospect: str, rule: str, reason: str
) -> None:
    decision = decisions_by_prospect(perfect_score, model)[prospect]

    assert (decision.outcome, decision.rule, decision.reason) == (Outcome.SKIP, rule, reason)
