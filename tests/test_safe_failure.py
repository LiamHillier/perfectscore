"""Safe failure: without a usable Fact sheet the run stops before doing anything else."""

from datetime import date
from pathlib import Path

import pytest

from outreach import RunStatus, list_decisions, list_prospects, list_runs, run_day
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)

#: Fact sheet contents a run must refuse (None: no file at all), and the cause it gives.
BROKEN_FACT_SHEETS = {
    "missing": (None, "file is missing"),
    "empty": (b"", "file is empty"),
    "blank": (b"\r\n  \r\n", "file is empty"),
    "only a header": (b"fact,detail\r\n", "file has no Facts"),
    "an unclosed quote": (b'fact,detail\r\n"Who we are,Perfect Score\r\n', "not valid CSV"),
    "other columns": (b"name,value\r\nWho we are,Perfect Score\r\n", "no column 'fact'"),
    "not text": (b"\xff\xfe\x00f\x00a\x00c\x00t", "not UTF-8 text"),
    "an unquoted comma": (
        b"fact,detail\r\nBooking time,Booked within 2 days, usually\r\n",
        "line 2 has more fields than the header",
    ),
    "a blank detail": (b"fact,detail\r\nBooking time,\r\n", "line 2 has no detail"),
    "a blank Fact name": (b"fact,detail\r\n,Booked within 2 days\r\n", "line 2 has no fact"),
    "a Fact twice": (
        b"fact,detail\r\nBooking time,Within 2 days\r\nBooking time,Within 5 days\r\n",
        "line 3 repeats the Fact 'Booking time'",
    ),
}


def alerts(client_folder: Path) -> list[str]:
    """The text of every alert file in the Client's alerts folder."""
    folder = client_folder / "alerts"
    if not folder.is_dir():
        return []
    return [path.read_text(encoding="utf-8") for path in sorted(folder.iterdir())]


def break_fact_sheet(client_folder: Path, case: str) -> Path:
    fact_sheet = client_folder / "fact-sheet.csv"
    content, _ = BROKEN_FACT_SHEETS[case]
    if content is None:
        fact_sheet.unlink()
    else:
        fact_sheet.write_bytes(content)
    return fact_sheet


@pytest.mark.parametrize("case", BROKEN_FACT_SHEETS)
def test_a_fact_sheet_that_cannot_be_used_stops_the_run_and_writes_an_alert(
    perfect_score: Path, model: FakeModel, case: str
) -> None:
    fact_sheet = break_fact_sheet(perfect_score, case)

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.STOPPED
    assert result.decisions == ()
    [alert] = alerts(perfect_score)
    assert "2026-12-21" in alert
    assert str(fact_sheet) in alert
    assert BROKEN_FACT_SHEETS[case][1] in alert
    assert model.requests == []


def test_a_stopped_run_is_logged_as_stopped_with_its_alert(
    perfect_score: Path, model: FakeModel
) -> None:
    break_fact_sheet(perfect_score, "missing")

    result = run_day(perfect_score, DAY_1, model)

    [run] = list_runs(perfect_score)
    assert run.run_id == result.run_id
    assert run.run_date == DAY_1
    assert run.status is RunStatus.STOPPED
    assert run.alert == result.alert
    assert result.alert is not None
    assert result.alert.path == perfect_score / "fact-sheet.csv"
    assert result.alert.cause == "file is missing"
    assert result.alert.file.parent == perfect_score / "alerts"


def test_a_stopped_run_adds_no_prospect_or_decision(perfect_score: Path, model: FakeModel) -> None:
    break_fact_sheet(perfect_score, "empty")

    result = run_day(perfect_score, DAY_1, model)

    assert list_prospects(perfect_score, DAY_1) == []
    assert result.run_id is not None
    assert list_decisions(perfect_score, result.run_id) == []
    assert not (perfect_score / "outbox.jsonl").exists()


def test_facts_remembered_from_an_earlier_run_are_never_a_fallback(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1 = run_day(perfect_score, DAY_1, model)
    prospects = list_prospects(perfect_score, DAY_1)
    break_fact_sheet(perfect_score, "missing")

    # The same, finished date again: the Fact sheet check comes before any "already run" check.
    again = run_day(perfect_score, DAY_1, model)

    assert again.status is RunStatus.STOPPED
    assert [(run.run_id, run.status) for run in list_runs(perfect_score)] == [
        (day_1.run_id, RunStatus.COMPLETED),
        (again.run_id, RunStatus.STOPPED),
    ]
    assert day_1.run_id is not None
    assert again.run_id is not None
    assert list_decisions(perfect_score, day_1.run_id) == list(day_1.decisions)
    assert list_decisions(perfect_score, again.run_id) == []
    assert list_prospects(perfect_score, DAY_1) == prospects
    assert not (perfect_score / "outbox.jsonl").exists()


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


#: Edits that leave a rules or identity file invalid, and words the cause must contain.
BROKEN_CLIENT_FILES = {
    "rules that do not parse": ("rules.toml", "[columns]", "[columns", "not valid TOML"),
    "an unknown operator": (
        "rules.toml",
        'operator = "in ranges"',
        'operator = "within"',
        "field rule 'Service area': unknown operator 'within'",
    ),
    "an identity without a name": (
        "identity.toml",
        '\nname = "Perfect Score"',
        '\nname = ""',
        "name: String should have at least 1 character",
    ),
}


@pytest.mark.parametrize("case", BROKEN_CLIENT_FILES)
def test_an_invalid_rules_or_identity_file_stops_the_run_naming_the_problem(
    perfect_score: Path, model: FakeModel, case: str
) -> None:
    file, old, new, cause = BROKEN_CLIENT_FILES[case]
    edit(perfect_score / file, old, new)

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert result.alert.path == perfect_score / file
    assert cause in result.alert.cause
    [alert] = alerts(perfect_score)
    assert str(perfect_score / file) in alert
    assert cause in alert
    assert list_prospects(perfect_score, DAY_1) == []


def test_the_fact_sheet_is_checked_first(perfect_score: Path, model: FakeModel) -> None:
    edit(perfect_score / "rules.toml", "[columns]", "[columns")
    break_fact_sheet(perfect_score, "missing")

    result = run_day(perfect_score, DAY_1, model)

    assert result.alert is not None
    assert result.alert.path == perfect_score / "fact-sheet.csv"
