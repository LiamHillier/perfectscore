"""The run date is an argument. It picks the inbox; the clock is never read."""

import shutil
from datetime import date
from pathlib import Path

from outreach import list_prospects, run_day
from tests.fakes.model import FakeModel


def test_a_date_with_no_inbox_has_nothing_to_decide(perfect_score: Path, model: FakeModel) -> None:
    result = run_day(perfect_score, date(2027, 3, 1), model)

    assert result.decisions == ()
    assert list_prospects(perfect_score, date(2027, 3, 1)) == []


def test_any_date_can_be_run_from_its_own_inbox(perfect_score: Path, model: FakeModel) -> None:
    inbox = perfect_score / "inbox"
    shutil.copytree(inbox / "2026-12-21", inbox / "2031-07-04")

    result = run_day(perfect_score, date(2031, 7, 4), model)

    assert len(result.decisions) == 14
    assert list_prospects(perfect_score, date(2026, 12, 21)) == []
    assert len(list_prospects(perfect_score, date(2031, 7, 4))) == 14
