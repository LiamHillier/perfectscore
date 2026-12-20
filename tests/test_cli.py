"""The command line: `outreach run <client> <run date>`."""

from pathlib import Path

import pytest

from outreach.cli import ExitCode, main


def run(clients_dir: Path, *args: str) -> int:
    return main(["run", *args, "--clients", str(clients_dir)])


def test_run_prints_every_prospect_with_its_outcome_and_reason(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "perfect-score", "2026-12-21")

    report = capsys.readouterr().out
    rows = {line.split()[0]: line for line in report.splitlines() if line.startswith("B-")}
    assert status == 0
    assert "Perfect Score" in report
    assert "2026-12-21" in report
    assert list(rows) == [f"B-{n:02}" for n in range(1, 15)]
    assert "eligible" in rows["B-01"]
    assert "skip" in rows["B-08"]
    assert "Postcode 2487 is outside the area" in rows["B-08"]
    assert "Same Business as B-03" in rows["B-10"]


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
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run(clients_dir, "nobody", "2026-12-21")

    assert status != 0
    assert "nobody" in capsys.readouterr().err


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
