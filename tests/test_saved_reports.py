"""Every run's report is saved as a file in the Client's reports folder, as well as printed."""

import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from outreach import approve_all
from outreach.cli import ExitCode, main
from tests.answer_key import answer_day_2
from tests.conftest import CLIENTS, REPO, RUNTIME_FILES
from tests.fakes.model import FakeModel


def run(clients_dir: Path, run_date: str, model: FakeModel) -> int:
    """`outreach run perfect-score <run date>` with the fake model and no model settings."""
    return main(
        ["run", "perfect-score", run_date, "--clients", str(clients_dir)],
        model=model,
        env_file=clients_dir / "no-such-folder" / ".env",
    )


def test_a_run_saves_the_report_it_prints(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "2026-12-21", model)

    out = capsys.readouterr().out
    saved = clients_dir / "perfect-score" / "reports" / "run-1-2026-12-21.txt"
    report = saved.read_text(encoding="utf-8")
    assert status == ExitCode.COMPLETED
    assert out == f"{report}\nReport saved to {saved}\n"
    assert "Postcode 2487 is outside the area" in report
    assert "Outcomes: draft 6, skip 8" in report


def test_the_report_holds_the_queue_and_the_hand_offs_the_run_leaves(
    clients_dir: Path, model: FakeModel
) -> None:
    folder = clients_dir / "perfect-score"
    run(clients_dir, "2026-12-21", model)
    approve_all(folder, datetime(2026, 12, 21, 8, 30).astimezone())
    answer_day_2(model)

    run(clients_dir, "2026-12-22", model)

    report = (folder / "reports" / "run-2-2026-12-22.txt").read_text(encoding="utf-8")
    decisions, after = report.split("\nApproval queue: 4 Drafts\n")
    queue, handoffs = after.split("\n2 open Hand-offs\n")
    assert "B-09 2026-12-22T09:30+10:00" in decisions
    for recipient in [
        "sales@gcprestige.example",
        "info@coastalhomeloans.example",
        "office@banoraaccounting.example",
        "dp@nerangmotors.example",
    ]:
        assert f"To: {recipient}" in queue
    assert "please don't send us your client's details" in queue
    assert 'Asked as: "do you pay referral fees?"' in handoffs
    assert 'Asked as: "Can someone call me Tuesday?"' in handoffs
    assert "Read: 2 Prospects, 5 replies" in handoffs


def test_a_stopped_run_saves_a_report_naming_its_alert(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run(clients_dir, "2026-12-21", model)
    (folder / "fact-sheet.csv").unlink()
    capsys.readouterr()

    status = run(clients_dir, "2026-12-22", model)

    err = capsys.readouterr().err
    saved = folder / "reports" / "run-2-2026-12-22.txt"
    report = saved.read_text(encoding="utf-8")
    [alert] = (folder / "alerts").iterdir()
    assert status == ExitCode.ERROR
    assert f"Report saved to {saved}" in err
    assert "run of 2026-12-22 (stopped)" in report
    assert f"{folder / 'fact-sheet.csv'}: file is missing" in report
    assert str(alert) in report
    assert "nothing else was read or changed" in report
    assert "To: " not in report  # it lists no Draft: it read and changed nothing


def test_a_date_with_nothing_new_saves_no_report(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "2026-12-21", model)

    run(clients_dir, "2026-12-21", model)

    assert "nothing new" in capsys.readouterr().out
    assert [file.name for file in (clients_dir / "perfect-score" / "reports").iterdir()] == [
        "run-1-2026-12-21.txt"
    ]


def test_a_client_folder_inside_the_project_is_shown_by_its_path_from_the_project(
    model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    with tempfile.TemporaryDirectory(dir=REPO) as inside:
        clients_dir = Path(inside)
        shutil.copytree(
            CLIENTS / "perfect-score", clients_dir / "perfect-score", ignore=RUNTIME_FILES
        )
        (clients_dir / "perfect-score" / "fact-sheet.csv").unlink()

        status = run(clients_dir, "2026-12-22", model)

        err = capsys.readouterr().err
        folder = f"{clients_dir.name}/perfect-score"
        alert = (clients_dir / "perfect-score" / "alerts" / "2026-12-22-run-1.txt").read_text(
            encoding="utf-8"
        )
        report = (clients_dir / "perfect-score" / "reports" / "run-1-2026-12-22.txt").read_text(
            encoding="utf-8"
        )
        main(["runs", "perfect-score", "--clients", str(clients_dir)])
        runs = capsys.readouterr().out
    assert status == ExitCode.ERROR
    assert f"Path: {folder}/fact-sheet.csv\n" in alert
    assert f"Stopped before drafting anything: {folder}/fact-sheet.csv: file is missing" in report
    assert f"Alert written to {folder}/alerts/2026-12-22-run-1.txt" in report
    assert f"Alert: {folder}/fact-sheet.csv: file is missing" in runs
    assert f"{folder}/fact-sheet.csv: file is missing" in err
    assert f"Report saved to {folder}/reports/run-1-2026-12-22.txt" in err
    for shown in (alert, report, runs, err):
        assert str(REPO) not in shown
