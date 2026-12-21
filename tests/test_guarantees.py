"""Guarantees hold for every Client, whatever its rules file says."""

from datetime import date
from pathlib import Path

import pytest

from outreach import Decision, Outcome, run_day
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)


def decisions(client_folder: Path, model: FakeModel) -> dict[str, Decision]:
    result = run_day(client_folder, DAY_1, model)
    return {decision.item_id: decision for decision in result.decisions}


def remove_every_field_rule(client_folder: Path) -> None:
    rules = client_folder / "rules.toml"
    text = rules.read_text(encoding="utf-8")
    rules.write_text(text[: text.index("[[field_rules]]")], encoding="utf-8")


def set_email(client_folder: Path, prospect: str, email: str) -> None:
    prospects = client_folder / "inbox" / "2026-12-21" / "prospects.csv"
    lines = prospects.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.startswith(f"{prospect},"):
            cells = line.split(",")
            cells[6] = email
            lines[index] = ",".join(cells)
    prospects.write_text("".join(lines), encoding="utf-8")


@pytest.mark.parametrize(
    ("prospect", "rule"),
    [("B-13", "Do-not-contact list"), ("B-10", "One contact per Business")],
)
def test_a_guarantee_holds_with_no_field_rules_at_all(
    perfect_score: Path, model: FakeModel, prospect: str, rule: str
) -> None:
    remove_every_field_rule(perfect_score)

    decision = decisions(perfect_score, model)[prospect]

    assert (decision.outcome, decision.rule) == (Outcome.SKIP, rule)


@pytest.mark.parametrize(
    "email", ["", "not-an-address", "someone@", "office@localhost", "brisbanemortgage.example"]
)
def test_a_prospect_without_an_email_domain_is_never_eligible(
    perfect_score: Path, model: FakeModel, email: str
) -> None:
    remove_every_field_rule(perfect_score)
    set_email(perfect_score, "B-12", email)

    decision = decisions(perfect_score, model)["B-12"]

    assert (decision.outcome, decision.rule, decision.reason) == (
        Outcome.SKIP,
        "No email address",
        "No email address to identify the Business by",
    )


def test_a_business_is_its_email_domain_whatever_the_case(
    perfect_score: Path, model: FakeModel
) -> None:
    set_email(perfect_score, "B-10", "Nerang@CoastalHomeLoans.EXAMPLE")
    set_email(perfect_score, "B-13", "Sales@RedcliffeCars.Example")

    result = decisions(perfect_score, model)

    assert result["B-10"].reason == "Same Business as B-03"
    assert result["B-13"].reason == "On the do-not-contact list"


def test_the_first_prospect_of_a_business_wins_even_when_it_is_skipped(
    perfect_score: Path,
    model: FakeModel,
) -> None:
    set_email(perfect_score, "B-09", "office@fixitcredit.example")

    result = decisions(perfect_score, model)

    assert result["B-05"].rule == "Not a competitor"
    assert (result["B-09"].outcome, result["B-09"].reason) == (
        Outcome.SKIP,
        "Same Business as B-05",
    )
