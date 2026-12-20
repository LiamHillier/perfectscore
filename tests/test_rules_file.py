"""What a Client's rules file controls, shown by editing a copy of the Perfect Score folder."""

import shutil
from datetime import date
from pathlib import Path

from outreach import Decision, Outcome, RuleFailure, run_day
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)


def decisions(client_folder: Path, model: FakeModel) -> dict[str, Decision]:
    result = run_day(client_folder, DAY_1, model)
    return {decision.item_id: decision for decision in result.decisions}


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


PUBLISHED_EMAIL_RULE = """[[field_rules]]
name = "Published email"
field = "email"
operator = "is not empty"
reason = "No published email address"
"""


def test_every_failed_rule_is_kept_and_the_first_field_rule_decides(
    perfect_score: Path, model: FakeModel
) -> None:
    b12 = decisions(perfect_score, model)["B-12"]

    assert b12.rule == "Published email"
    assert b12.failures == (
        RuleFailure("Published email", "No published email address"),
        RuleFailure(
            "Email from own website", "Email source is a contact form only, not the website"
        ),
        RuleFailure("No email address", "No email address to identify the Business by"),
    )


def test_field_rules_run_in_the_order_the_file_lists_them(
    perfect_score: Path, model: FakeModel
) -> None:
    rules = perfect_score / "rules.toml"
    still_trading = '[[field_rules]]\nname = "Still trading"'
    edit(rules, PUBLISHED_EMAIL_RULE, "")
    edit(rules, still_trading, PUBLISHED_EMAIL_RULE + "\n" + still_trading)

    b12 = decisions(perfect_score, model)["B-12"]

    assert b12.rule == "Email from own website"
    assert [failure.rule for failure in b12.failures][:2] == [
        "Email from own website",
        "Published email",
    ]


def test_a_field_rules_values_are_edited_in_the_rules_file(
    perfect_score: Path, model: FakeModel
) -> None:
    edit(perfect_score / "rules.toml", '"2485-2486"]', '"2485-2487"]')

    assert decisions(perfect_score, model)["B-08"].outcome is Outcome.DRAFT


def test_column_names_are_mapped_in_the_rules_file(perfect_score: Path, model: FakeModel) -> None:
    unchanged = perfect_score.with_name("unchanged")
    shutil.copytree(perfect_score, unchanged)
    prospects = perfect_score / "inbox" / "2026-12-21" / "prospects.csv"
    edit(prospects, "biz_id,business,type,suburb,postcode", "ref,trading_name,category,suburb,pc")
    rules = perfect_score / "rules.toml"
    edit(rules, 'id = "biz_id"', 'id = "ref"')
    edit(rules, 'business = "business"', 'business = "trading_name"')
    edit(rules, 'type = "type"', 'type = "category"')
    edit(rules, 'postcode = "postcode"', 'postcode = "pc"')

    assert decisions(perfect_score, model) == decisions(unchanged, model)
