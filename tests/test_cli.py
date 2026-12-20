"""The command line: `outreach run <client> <run date>` and `outreach queue <client>`."""

from pathlib import Path

import pytest

from outreach import list_handoffs, list_queue, list_runs
from outreach.cli import ExitCode, main
from outreach.model import Role
from tests.conftest import ELIGIBLE, FIRST_EMAIL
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


def handoffs(clients_dir: Path, client: str) -> int:
    return main(["handoffs", client, "--clients", str(clients_dir)])


def resolve(clients_dir: Path, client: str, handoff: str, note: str) -> int:
    return main(["resolve", client, handoff, "--note", note, "--clients", str(clients_dir)])


def hand_off_two(clients_dir: Path, model: FakeModel) -> None:
    """Run Day 1 with B-02's Draft failing a check and the Decider unsure about B-14."""
    model.script(
        Role.WRITER,
        {**FIRST_EMAIL, "body": "Hello,\n\nPerfect Score: we guarantee it.\n\nThe team"},
        matching="hello@northsidefinance.example",
    )
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching="partners@gcbizacc.example",
    )
    run(clients_dir, "perfect-score", "2026-12-21", model=model)


def test_handoffs_lists_each_open_handoff_with_its_summary_and_any_failed_draft(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_off_two(clients_dir, model)
    capsys.readouterr()

    status = handoffs(clients_dir, "perfect-score")

    listing = capsys.readouterr().out
    assert status == 0
    assert "2 open" in listing
    assert "Northside Finance Brokers" in listing
    assert 'Uses promise wording: "we guarantee"' in listing
    assert "Perfect Score: we guarantee it." in listing
    assert "GC Business Accountants" in listing
    assert "Unclear whether it is a lender itself" in listing


def test_handoffs_says_so_when_none_is_open(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = handoffs(clients_dir, "perfect-score")

    assert status == 0
    assert "no open hand-offs" in capsys.readouterr().out.lower()


def test_resolve_closes_a_handoff_with_a_note(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_off_two(clients_dir, model)
    b14 = next(h for h in list_handoffs(clients_dir / "perfect-score") if h.thread == "B-14")
    capsys.readouterr()

    status = resolve(clients_dir, "perfect-score", str(b14.id), "Rang them. Not a fit.")

    assert status == 0
    assert f"Hand-off {b14.id} resolved" in capsys.readouterr().out
    assert [h.thread for h in list_handoffs(clients_dir / "perfect-score")] == ["B-02"]


def test_resolve_says_why_it_is_refused(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_off_two(clients_dir, model)
    capsys.readouterr()

    status = resolve(clients_dir, "perfect-score", "99", "Not a fit.")

    assert status == ExitCode.ERROR
    assert "There is no Hand-off 99" in capsys.readouterr().err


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
