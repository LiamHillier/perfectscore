"""The command line: `outreach run <client> <run date>` and `outreach queue <client>`."""

from datetime import datetime
from pathlib import Path

import pytest

from outreach import approve_all, list_queue, list_runs
from outreach.cli import ExitCode, main
from tests.fakes.model import FakeModel


def run(clients_dir: Path, *args: str, model: FakeModel | None = None) -> int:
    return main(["run", *args, "--clients", str(clients_dir)], model=model)


def queue(clients_dir: Path, client: str) -> int:
    return main(["queue", client, "--clients", str(clients_dir)])


def test_run_prints_every_prospect_with_its_outcome_and_reason(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "perfect-score", "2026-12-21", model=model)

    report = capsys.readouterr().out
    rows = {line.split()[0]: line for line in report.splitlines() if line.startswith("B-")}
    assert status == 0
    assert "Perfect Score" in report
    assert "2026-12-21" in report
    assert list(rows) == [f"B-{n:02}" for n in range(1, 15)]
    assert "draft" in rows["B-01"]
    assert "skip" in rows["B-08"]
    assert "Postcode 2487 is outside the area" in rows["B-08"]
    assert "Same Business as B-03" in rows["B-10"]
    assert "instruction-like text in notes ignored" in rows["B-04"]


def test_run_prints_each_reply_before_the_prospects_with_its_outcome_and_reason(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    approve_all(clients_dir / "perfect-score", datetime(2026, 12, 21, 16, 30).astimezone())
    capsys.readouterr()

    status = run(clients_dir, "perfect-score", "2026-12-22", model=model)

    report = capsys.readouterr().out
    rows = [line for line in report.splitlines() if line.startswith("B-")]
    assert status == ExitCode.COMPLETED
    assert "Replies read: 5 (stop 1, not a stop 4)" in report
    assert "Prospects read: 2 (draft 1, skip 1)" in report
    assert report.index("Replies read") < report.index("Prospects read")
    replies, prospects = ["B-01", "B-02", "B-03", "B-09", "B-14"], ["B-15", "B-16"]
    assert [row.split()[0] for row in rows] == [*replies, *prospects]
    b02 = rows[1]
    assert "2026-12-21T15:45+10:00" in b02
    assert "stop" in b02
    assert "Stop keyword" in b02
    assert 'Matched the Stop keyword "remove me"' in b02


def test_thread_shows_a_reply_after_the_first_email_and_a_suppressed_business(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    approve_all(folder, datetime(2026, 12, 21, 16, 30).astimezone())
    run(clients_dir, "perfect-score", "2026-12-22", model=model)
    capsys.readouterr()

    status = main(["thread", "perfect-score", "B-02", "--clients", str(clients_dir)])

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert "suppressed" in out.lower()
    assert out.index("Introducing Perfect Score") < out.index("Remove me from your list.")
    assert "2026-12-21T15:45:00+10:00  Reply received" in out


def test_run_needs_a_run_date(clients_dir: Path) -> None:
    with pytest.raises(SystemExit) as exit_:
        run(clients_dir, "perfect-score")

    assert exit_.value.code != 0


def test_run_refuses_a_date_that_is_not_a_date(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        run(clients_dir, "perfect-score", "21/12/2026")

    assert "YYYY-MM-DD" in capsys.readouterr().err


def test_run_names_a_client_that_has_no_folder(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "nobody", "2026-12-21", model=model)

    assert status != 0
    assert "nobody" in capsys.readouterr().err


def test_run_without_a_model_stops_at_the_first_decision_and_remembers_nothing(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "perfect-score", "2026-12-21")

    assert status == ExitCode.ERROR
    assert "no model is configured" in capsys.readouterr().err
    assert list_runs(clients_dir / "perfect-score") == []
    assert list_queue(clients_dir / "perfect-score") == []


def test_queue_lists_each_draft_with_its_recipient_subject_text_and_facts_used(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    capsys.readouterr()

    status = queue(clients_dir, "perfect-score")

    listing = capsys.readouterr().out
    assert status == 0
    for recipient in [
        "sales@gcprestige.example",
        "hello@northsidefinance.example",
        "info@coastalhomeloans.example",
        "rentals@surfcitypm.example",
        "office@banoraaccounting.example",
        "partners@gcbizacc.example",
    ]:
        assert recipient in listing
    assert listing.count("Introducing Perfect Score") == 6
    assert listing.count("Licence 562270. When someone you deal with") == 6
    assert listing.count("Who we are, Free education, Free review, Your customer") == 6


def test_queue_names_a_client_that_has_no_folder(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = queue(clients_dir, "nobody")

    assert status != 0
    assert "nobody" in capsys.readouterr().err


def test_queue_says_so_when_nothing_is_waiting(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = queue(clients_dir, "perfect-score")

    assert status == 0
    assert "empty" in capsys.readouterr().out.lower()


def test_a_stopped_run_exits_with_the_error_code_and_says_why(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fact_sheet = clients_dir / "perfect-score" / "fact-sheet.csv"
    fact_sheet.unlink()

    status = run(clients_dir, "perfect-score", "2026-12-22")

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert status not in (ExitCode.COMPLETED, ExitCode.WARNING)
    assert f"{fact_sheet}: file is missing" in err
    [alert] = (clients_dir / "perfect-score" / "alerts").iterdir()
    assert str(alert) in err
