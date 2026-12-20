"""The Perfect Score Client folder holds the brief's data exactly as supplied."""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BRIEF = REPO / "docs" / "reference" / "brief.md"
FOLDER = REPO / "clients" / "perfect-score"


def brief_csv(heading: str) -> str:
    """The csv block that follows a heading in the brief."""
    text = BRIEF.read_text(encoding="utf-8")
    match = re.search(rf"### {re.escape(heading)}\n+```csv\n(.*?)```", text, re.DOTALL)
    assert match, f"no csv block under {heading!r} in the brief"
    return match.group(1)


@pytest.mark.parametrize(
    ("heading", "path"),
    [
        ("Day 1 business list", "inbox/2026-12-21/prospects.csv"),
        ("Fact sheet (the only source of answers)", "fact-sheet.csv"),
        ("Do-not-contact list", "do-not-contact.csv"),
        ("Day 2 replies", "inbox/2026-12-22/replies.csv"),
    ],
)
def test_client_file_is_the_briefs_data_unchanged(heading: str, path: str) -> None:
    on_disk = (FOLDER / path).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == brief_csv(heading)


def test_the_skill_holds_every_business_rule_in_the_brief_word_for_word() -> None:
    brief = BRIEF.read_text(encoding="utf-8")
    section = brief.split("### Business rules (put these in your Skill)\n", 1)[1].split("\n#")[0]
    rules = [line for line in section.splitlines() if line.startswith("- ")]
    skill = (FOLDER / "SKILL.md").read_text(encoding="utf-8").replace("\r\n", "\n")

    assert len(rules) == 9
    for rule in rules:
        assert rule in skill.splitlines()
