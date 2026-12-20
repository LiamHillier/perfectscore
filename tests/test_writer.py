"""The Writer drafts each first email from the Client's Skill, identity and Fact sheet."""

from datetime import date
from pathlib import Path

import pytest

from outreach import RunStatus, list_queue, run_day
from outreach.model import Role
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)

SKILL_FRONTMATTER = """---
name: perfect-score-outreach
description: How Perfect Score writes to businesses that could refer people to it.
---
"""


def write_skill(client_folder: Path, text: str) -> None:
    (client_folder / "SKILL.md").write_text(text, encoding="utf-8")


def test_the_writer_writes_under_the_clients_skill_on_every_draft(
    perfect_score: Path, model: FakeModel
) -> None:
    write_skill(perfect_score, SKILL_FRONTMATTER + "\nWrite every email in under fifty words.\n")

    run_day(perfect_score, DAY_1, model)

    written = model.requests_for(Role.WRITER)
    assert len(written) == 6
    for request in written:
        assert "Write every email in under fifty words." in request.instructions
        assert "name: perfect-score-outreach" not in request.instructions


@pytest.mark.parametrize(
    "skill",
    [
        "Write plainly.\n",
        "---\nname: perfect-score-outreach\n---\nWrite plainly.\n",
        "---\ndescription: How Perfect Score writes.\n---\nWrite plainly.\n",
        "---\nname: Perfect Score!\ndescription: How Perfect Score writes.\n---\nWrite plainly.\n",
        SKILL_FRONTMATTER,
    ],
    ids=["no frontmatter", "no description", "no name", "name not a skill name", "no body"],
)
def test_a_skill_without_proper_frontmatter_and_a_body_stops_the_run(
    perfect_score: Path, model: FakeModel, skill: str
) -> None:
    write_skill(perfect_score, skill)

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert result.alert.path == perfect_score / "SKILL.md"
    assert model.requests == []
    assert list_queue(perfect_score) == []


def test_a_missing_skill_stops_the_run(perfect_score: Path, model: FakeModel) -> None:
    (perfect_score / "SKILL.md").unlink()

    result = run_day(perfect_score, DAY_1, model)

    assert result.alert is not None
    assert (result.alert.path, result.alert.cause) == (
        perfect_score / "SKILL.md",
        "file is missing",
    )
