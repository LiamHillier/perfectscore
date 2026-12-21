"""Safe failure: a Client file a run cannot use stops the run before it does anything else, with
an alert naming the file and the cause; and Setup shows the same file and cause."""

from datetime import date
from pathlib import Path

import pytest

from outreach import RunStatus, list_decisions, list_prospects, list_runs, read_setup, run_day
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)

#: Bytes that are not UTF-8 text.
NOT_TEXT = b"\xff\xfe\x00f\x00a\x00c\x00t"
#: Day 1's business list without the column the rules map the email to.
NO_EMAIL_COLUMN = (
    b"biz_id,business,type,suburb,postcode,contact_role,mail,email_source,status,notes\r\n"
    b"B-01,Gold Coast Prestige Cars,car dealer,Southport,4215,sales manager,"
    b"sales@gcprestige.example,website,active,\r\n"
)

#: A Client file of every kind that a run must refuse: the file, by its path within the Client's
#: folder; what it holds (None: no file at all); and words of the cause the run gives. A file in
#: an inbox date's folder is read by the run of that date; the rest by every run.
BROKEN_FILES: dict[str, tuple[str, bytes | None, str]] = {
    "a missing Fact sheet": ("fact-sheet.csv", None, "file is missing"),
    "an empty Fact sheet": ("fact-sheet.csv", b"", "file is empty"),
    "a blank Fact sheet": ("fact-sheet.csv", b"\r\n  \r\n", "file is empty"),
    "a Fact sheet with only a header": ("fact-sheet.csv", b"fact,detail\r\n", "file has no Facts"),
    "a Fact sheet with an unclosed quote": (
        "fact-sheet.csv",
        b'fact,detail\r\n"Who we are,Perfect Score\r\n',
        "not valid CSV",
    ),
    "a Fact sheet with other columns": (
        "fact-sheet.csv",
        b"name,value\r\nWho we are,Perfect Score\r\n",
        "no column 'fact'",
    ),
    "a Fact sheet that is not text": ("fact-sheet.csv", NOT_TEXT, "not UTF-8 text"),
    "a Fact sheet with an unquoted comma": (
        "fact-sheet.csv",
        b"fact,detail\r\nBooking time,Booked within 2 days, usually\r\n",
        "line 2 has more fields than the header",
    ),
    "a Fact sheet with a blank detail": (
        "fact-sheet.csv",
        b"fact,detail\r\nBooking time,\r\n",
        "line 2 has no detail",
    ),
    "a Fact sheet with a blank Fact name": (
        "fact-sheet.csv",
        b"fact,detail\r\n,Booked within 2 days\r\n",
        "line 2 has no fact",
    ),
    "a Fact sheet giving a Fact twice": (
        "fact-sheet.csv",
        b"fact,detail\r\nBooking time,Within 2 days\r\nBooking time,Within 5 days\r\n",
        "line 3 repeats the Fact 'Booking time'",
    ),
    "a missing identity": ("identity.toml", None, "file is missing"),
    "an identity that is not text": ("identity.toml", NOT_TEXT, "not UTF-8 text"),
    "an identity that does not parse": ("identity.toml", b'name = "Perfect', "not valid TOML"),
    "an identity without a name": (
        "identity.toml",
        b'name = ""\nsender_name = "Us"\nsign_off = "Us"\nunsubscribe_line = "Stop."\n'
        b'first_email_subject = "Hello"\n',
        "name: String should have at least 1 character",
    ),
    "missing rules": ("rules.toml", None, "file is missing"),
    "rules that are not text": ("rules.toml", NOT_TEXT, "not UTF-8 text"),
    "rules that do not parse": ("rules.toml", b"[columns\n", "not valid TOML"),
    "rules with an unknown operator": (
        "rules.toml",
        b'[columns]\nid = "biz_id"\nbusiness = "business"\nemail = "email"\n\n'
        b'[[field_rules]]\nname = "Area"\nfield = "email"\noperator = "within"\n'
        b'reason = "Out"\n',
        "field rule 'Area': unknown operator 'within'",
    ),
    "a missing Skill": ("SKILL.md", None, "file is missing"),
    "a Skill that is not text": ("SKILL.md", NOT_TEXT, "not UTF-8 text"),
    "a Skill without frontmatter": (
        "SKILL.md",
        b"# Tone\n\nPlain.\n",
        "must start with frontmatter between '---' lines",
    ),
    "a missing do-not-contact list": ("do-not-contact.csv", None, "file is missing"),
    "a do-not-contact list that is not text": ("do-not-contact.csv", NOT_TEXT, "not UTF-8 text"),
    "a do-not-contact list with no domain column": (
        "do-not-contact.csv",
        b"domain\r\nredcliffecars.example\r\n",
        "no column 'email_domain'",
    ),
    "a business list that is not text": (
        "inbox/2026-12-21/prospects.csv",
        NOT_TEXT,
        "not UTF-8 text",
    ),
    "a business list without a mapped column": (
        "inbox/2026-12-21/prospects.csv",
        NO_EMAIL_COLUMN,
        "no column 'email'",
    ),
    "replies that are not text": ("inbox/2026-12-22/replies.csv", NOT_TEXT, "not UTF-8 text"),
    "replies with no received_at column": (
        "inbox/2026-12-22/replies.csv",
        b"thread,message\r\nB-01,Hello\r\n",
        "no column 'received_at'",
    ),
    "a reply with no UTC offset": (
        "inbox/2026-12-22/replies.csv",
        b"thread,received_at,message\r\nB-01,2026-12-22T09:30,Hello\r\n",
        "reply 1: received_at '2026-12-22T09:30' is not a date and time with its UTC offset",
    ),
    "Fact changes that are not text": (
        "inbox/2026-12-22/fact-changes.csv",
        NOT_TEXT,
        "not UTF-8 text",
    ),
    "Fact changes to an unknown Fact": (
        "inbox/2026-12-22/fact-changes.csv",
        b"fact,new detail\r\nBooking times,Within 5 business days.\r\n",
        "changes the Fact 'Booking times', which the Fact sheet does not have",
    ),
    "Fact changes with other columns": (
        "inbox/2026-12-22/fact-changes.csv",
        b"fact,detail\r\nBooking time,Within 5 business days.\r\n",
        "no column 'new detail'",
    ),
    "Fact changes with a blank detail": (
        "inbox/2026-12-22/fact-changes.csv",
        b"fact,new detail\r\nBooking time,\r\n",
        "line 2 has no new detail",
    ),
    "Fact changes with an unquoted comma": (
        "inbox/2026-12-22/fact-changes.csv",
        b"fact,new detail\r\nBooking time,Within 5 days, usually\r\n",
        "line 2 has more fields than the header",
    ),
}
#: The cases of the files outside the inbox, which every run reads.
UNDATED = [case for case, (file, _, _) in BROKEN_FILES.items() if not file.startswith("inbox/")]


def alerts(client_folder: Path) -> list[str]:
    """The text of every alert file in the Client's alerts folder."""
    folder = client_folder / "alerts"
    if not folder.is_dir():
        return []
    return [path.read_text(encoding="utf-8") for path in sorted(folder.iterdir())]


def break_file(client_folder: Path, case: str) -> tuple[Path, date]:
    """Break the file of ``case`` in the Client's folder: the file, and the first run date that
    reads it."""
    file, content, _ = BROKEN_FILES[case]
    path = client_folder / file
    if content is None:
        path.unlink()
    else:
        path.write_bytes(content)
    dated = file.split("/")[1] if file.startswith("inbox/") else None
    return path, DAY_1 if dated is None else date.fromisoformat(dated)


def break_fact_sheet(client_folder: Path, how: str) -> Path:
    path, _ = break_file(client_folder, f"{how} Fact sheet")
    return path


@pytest.mark.parametrize("case", BROKEN_FILES)
def test_a_file_that_cannot_be_used_stops_the_run_and_writes_an_alert(
    perfect_score: Path, model: FakeModel, case: str
) -> None:
    path, run_date = break_file(perfect_score, case)

    result = run_day(perfect_score, run_date, model)

    assert result.status is RunStatus.STOPPED
    assert result.decisions == ()
    assert result.alert is not None
    assert result.alert.path == path
    assert BROKEN_FILES[case][2] in result.alert.cause
    [alert] = alerts(perfect_score)
    assert run_date.isoformat() in alert
    assert str(path) in alert
    assert BROKEN_FILES[case][2] in alert
    assert model.requests == []
    assert list_prospects(perfect_score, run_date) == []


@pytest.mark.parametrize("case", UNDATED)
def test_setup_shows_a_file_a_run_would_stop_on_with_the_runs_path_and_cause(
    perfect_score: Path, model: FakeModel, case: str
) -> None:
    path, run_date = break_file(perfect_score, case)

    setup = read_setup(perfect_score)
    stopped = run_day(perfect_score, run_date, model)

    assert stopped.alert is not None
    assert stopped.alert.path == path
    assert (stopped.alert.path, stopped.alert.cause) in [
        (problem.path, problem.cause) for problem in setup.problems
    ]


def test_a_stopped_run_is_logged_as_stopped_with_its_alert(
    perfect_score: Path, model: FakeModel
) -> None:
    break_fact_sheet(perfect_score, "a missing")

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
    break_fact_sheet(perfect_score, "an empty")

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
    break_fact_sheet(perfect_score, "a missing")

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


def test_the_fact_sheet_is_checked_first(perfect_score: Path, model: FakeModel) -> None:
    break_file(perfect_score, "rules that do not parse")
    break_fact_sheet(perfect_score, "a missing")

    result = run_day(perfect_score, DAY_1, model)

    assert result.alert is not None
    assert result.alert.path == perfect_score / "fact-sheet.csv"
