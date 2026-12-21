"""The command line for editing a Draft: `edit`, and how `queue` and `thread` show an edit."""

import io
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import approve, edit_draft, now, run_day
from outreach.cli import ExitCode, main
from tests.fakes.model import FakeModel
from tests.threads import queued

DAY_1 = date(2026, 12, 21)
BRISBANE = timezone(timedelta(hours=10))
EDITED_AT = datetime(2026, 12, 21, 16, 10, tzinfo=BRISBANE)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
UNSUBSCRIBE_LINE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
EDITED_BODY = (
    "Hi there,\n\n"
    "I'm writing from Perfect Score. If a customer of yours has been declined for finance, "
    "they can book a free credit file review with one of our specialists.\n\n"
    "The Perfect Score team"
)


def outreach(clients_dir: Path, *args: str, clock: Callable[[], datetime] = now) -> int:
    command, *rest = args
    return main([command, "perfect-score", *rest, "--clients", str(clients_dir)], clock=clock)


def test_edit_takes_the_new_body_from_a_file_and_saves_it_at_the_time_on_the_clock(
    clients_dir: Path, model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    body_file = tmp_path / "body.txt"
    body_file.write_text(EDITED_BODY, encoding="utf-8")

    status = outreach(
        clients_dir, "edit", str(b01.id), "--file", str(body_file), clock=lambda: EDITED_AT
    )

    edited = queued(folder, "B-01")
    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert edited.text == f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"
    assert edited.edited_at == EDITED_AT
    assert f"Edited Draft {b01.id}" in out


def test_edit_takes_the_new_body_from_standard_input(
    clients_dir: Path, model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    monkeypatch.setattr("sys.stdin", io.StringIO(EDITED_BODY))

    status = outreach(clients_dir, "edit", str(b01.id))

    assert status == ExitCode.COMPLETED
    assert queued(folder, "B-01").text == f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"


def test_a_refused_edit_says_why_and_exits_with_the_error_code(
    clients_dir: Path,
    model: FakeModel,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    monkeypatch.setattr("sys.stdin", io.StringIO(EDITED_BODY.replace("they can", "we promise")))

    status = outreach(clients_dir, "edit", str(b01.id))

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert 'refused: Failed the Promise wording check: Uses promise wording: "we promise"' in err
    assert queued(folder, "B-01") == b01


def test_an_edit_too_long_to_be_a_drafts_body_says_so_and_exits_with_the_error_code(
    clients_dir: Path, model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    body_file = tmp_path / "body.txt"
    body_file.write_text(f"{EDITED_BODY}\n\n{'x' * 5_000_000}", encoding="utf-8")

    status = outreach(clients_dir, "edit", str(b01.id), "--file", str(body_file))

    assert status == ExitCode.ERROR
    assert capsys.readouterr().err == (
        f"refused: The new body is {len(EDITED_BODY) + 5_000_002:,} characters long; "
        "a Draft's body can be at most 10,000\n"
    )
    assert queued(folder, "B-01") == b01


def test_queue_shows_a_draft_edited_by_a_person_with_the_writers_version(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    edit_draft(folder, b01.id, EDITED_BODY, EDITED_AT)

    outreach(clients_dir, "queue")

    out = capsys.readouterr().out
    b01_entry = out.split(f"Draft {b01.id}  ")[1].split("-" * 72)[0]
    assert "Edited by a person at 2026-12-21T16:10:00+10:00" in b01_entry
    assert "the Reviewer passed the Writer's version" in b01_entry
    assert EDITED_BODY in b01_entry
    assert b01.text in b01_entry
    assert out.count("Edited by a person") == 1


def test_thread_shows_an_email_that_a_person_edited_before_approving_it(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    edit_draft(folder, b01.id, EDITED_BODY, EDITED_AT)
    approve(folder, b01.id, APPROVED_AT)

    outreach(clients_dir, "thread", "B-01")

    out = capsys.readouterr().out
    assert "Edited by a person at 2026-12-21T16:10:00+10:00" in out
    assert EDITED_BODY in out
