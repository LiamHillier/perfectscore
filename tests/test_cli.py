"""The command line: `outreach run <client> <run date>` and `outreach queue <client>`."""

from datetime import date, datetime
from pathlib import Path

import pytest

from outreach import approve_all, list_handoffs, list_queue, list_runs
from outreach.cli import ExitCode, main
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.conftest import ELIGIBLE, FIRST_EMAIL, day_1_model
from tests.fakes.model import FakeModel
from tests.test_simulation_api import CLIENT, SIMULATION, serve

B01 = "sales@gcprestige.example"
B02 = "hello@northsidefinance.example"


def run(clients_dir: Path, *args: str, model: FakeModel | None = None) -> int:
    """Run the command with the fake model; without one there are no model settings, so a
    test can never reach the real model."""
    no_env_file = clients_dir / "no-such-folder" / ".env"
    return main(["run", *args, "--clients", str(clients_dir)], model=model, env_file=no_env_file)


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
    assert "Read: 2 Prospects, 5 replies" in report
    [outcomes] = [line for line in report.splitlines() if line.startswith("Outcomes: ")]
    for tally in ("draft 1", "skip 1", "hand off 4", "stop 1"):
        assert tally in outcomes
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


def test_run_prints_fact_changes_and_withdrawn_drafts_beside_the_prospects(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    with (clients_dir / "perfect-score" / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("banoraaccounting.example,2026-12-21\n")
    b09 = next(d for d in list_queue(clients_dir / "perfect-score") if d.thread == "B-09")
    capsys.readouterr()

    run(clients_dir, "perfect-score", "2026-12-22", model=model)

    lines = capsys.readouterr().out.splitlines()
    [outcomes] = [line for line in lines if line.startswith("Outcomes: ")]
    assert "fact changed 1" in outcomes
    # B-09's Draft, and B-02's: its reply that day is a Stop.
    assert "withdrawn 2" in outcomes
    [change] = [line for line in lines if line.startswith("2026-12-22 Booking time")]
    assert "fact changed" in change
    assert "no queued Draft used it; no approved email quoted it" in change
    [withdrawal] = [line for line in lines if line.startswith(f"Draft {b09.id} ")]
    assert "Banora Accounting" in withdrawal
    assert "withdrawn" in withdrawal
    assert "Banora Accounting is on the do-not-contact list" in withdrawal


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


def test_run_without_the_model_settings_names_them_and_remembers_nothing(
    clients_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=sk-test-not-a-real-key\n", encoding="utf-8")

    status = main(
        ["run", "perfect-score", "2026-12-21", "--clients", str(clients_dir)], env_file=env_file
    )

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert f"{env_file}: no value for DECIDER_MODEL" in err
    assert "sk-test-not-a-real-key" not in err
    assert list_runs(clients_dir / "perfect-score") == []
    assert list_queue(clients_dir / "perfect-score") == []


def test_run_without_an_environment_file_says_so(
    clients_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(
        ["run", "perfect-score", "2026-12-21", "--clients", str(clients_dir)],
        env_file=tmp_path / ".env",
    )

    assert status == ExitCode.ERROR
    assert f"{tmp_path / '.env'}: file is missing" in capsys.readouterr().err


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


def test_a_run_with_deferred_items_exits_with_the_warning_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached", matching=B02)

    status = run(clients_dir, "perfect-score", "2026-12-21", model=model)

    report = capsys.readouterr().out
    rows = {line.split()[0]: line for line in report.splitlines() if line.startswith("B-")}
    assert status == ExitCode.WARNING
    assert status not in (ExitCode.COMPLETED, ExitCode.ERROR)
    assert "(completed with deferred items)" in report
    assert "deferred" in rows["B-02"]
    assert "the Writer could not be reached" in rows["B-02"]


def test_the_run_report_ends_with_what_was_read_decided_and_spent(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)

    # The report, without the line after it that says where it is saved.
    report, saved_to = capsys.readouterr().out.rsplit("\nReport saved to ", 1)
    lines = report.splitlines()

    assert saved_to.endswith("run-1-2026-12-21.txt\n")
    figures = lines[[n for n, line in enumerate(lines) if line.startswith("B-")][-1] + 1 :]
    assert "Read: 14 Prospects, 0 replies" in figures
    assert "Outcomes: draft 6, skip 8" in figures
    assert [row.split() for row in figures[-4:]] == [
        ["Decider", "fake-decider", "6", "600", "120", "$1.5000"],
        ["Writer", "fake-writer", "6", "600", "120", "$1.5000"],
        ["Reviewer", "fake-reviewer", "6", "600", "120", "$1.5000"],
        ["Total", "18", "1,800", "360", "$4.5000"],
    ]


def test_runs_lists_every_run_with_its_status_and_figures(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    model.fail(Role.WRITER, "the Writer could not be reached", matching=B02)
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    (clients_dir / "perfect-score" / "fact-sheet.csv").unlink()
    run(clients_dir, "perfect-score", "2026-12-22", model=model)
    capsys.readouterr()

    status = main(["runs", "perfect-score", "--clients", str(clients_dir)])

    listing = capsys.readouterr().out
    first, second = listing.split("\n\n")[1:]
    assert status == ExitCode.COMPLETED
    assert first.splitlines()[0].split() == [
        "Run",
        "1",
        "2026-12-21",
        "completed",
        "with",
        "deferred",
        "items",
    ]
    assert "Read: 14 Prospects, 0 replies" in first
    assert "Outcomes: draft 5, skip 8, deferred 1" in first
    assert first.splitlines()[-2].split() == [
        "Reviewer",
        "fake-reviewer",
        "5",
        "500",
        "100",
        "$1.2500",
    ]
    assert first.splitlines()[-1].split() == ["Total", "17", "1,600", "320", "$4.0000"]
    assert second.splitlines()[0].split() == ["Run", "2", "2026-12-22", "stopped"]
    assert "file is missing" in second
    assert "Read: 0 Prospects, 0 replies" in second
    assert "$" not in second


def test_runs_says_so_when_there_are_none(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["runs", "perfect-score", "--clients", str(clients_dir)])

    assert status == ExitCode.COMPLETED
    assert "no runs" in capsys.readouterr().out.lower()


def decisions(clients_dir: Path, *args: str) -> int:
    return main(["decisions", "perfect-score", *args, "--clients", str(clients_dir)])


def test_decisions_lists_the_latest_runs_decisions_with_outcome_rule_and_reason(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    approve_all(clients_dir / "perfect-score", datetime(2026, 12, 21, 16, 30).astimezone())
    run(clients_dir, "perfect-score", "2026-12-22", model=model)
    capsys.readouterr()

    status = decisions(clients_dir)

    lines = capsys.readouterr().out.splitlines()
    assert status == ExitCode.COMPLETED
    assert lines[0] == "Run 2 of 2026-12-22 (completed): 8 decisions"
    rows = [line for line in lines if line.startswith(("B-", "2026-12-22", "Draft "))]
    assert [row.split()[0] for row in rows] == [
        "2026-12-22",
        "B-01",
        "B-02",
        "B-03",
        "B-09",
        "B-14",
        "B-15",
        "B-16",
    ]
    [b02] = [row for row in rows if row.startswith("B-02")]
    assert 'Matched the Stop keyword "remove me"' in b02


def test_decisions_of_an_earlier_run_by_its_number(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    approve_all(clients_dir / "perfect-score", datetime(2026, 12, 21, 16, 30).astimezone())
    run(clients_dir, "perfect-score", "2026-12-22", model=model)
    capsys.readouterr()

    status = decisions(clients_dir, "--run", "1")

    out = capsys.readouterr().out
    rows = [line for line in out.splitlines() if line.startswith("B-")]
    assert status == ExitCode.COMPLETED
    assert out.startswith("Run 1 of 2026-12-21 (completed): 14 decisions\n")
    assert [row.split()[0] for row in rows] == [f"B-{n:02}" for n in range(1, 15)]
    [b08] = [row for row in rows if row.startswith("B-08")]
    assert "Postcode 2487 is outside the area" in b08


def test_decisions_names_a_run_there_is_not(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    capsys.readouterr()

    status = decisions(clients_dir, "--run", "7")

    assert status == ExitCode.ERROR
    assert "there is no run 7" in capsys.readouterr().err


def test_decisions_says_so_when_there_are_no_runs(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = decisions(clients_dir)

    assert status == ExitCode.COMPLETED
    assert "no runs" in capsys.readouterr().out.lower()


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
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    fact_sheet = clients_dir / "perfect-score" / "fact-sheet.csv"
    fact_sheet.unlink()

    status = run(clients_dir, "perfect-score", "2026-12-22", model=model)

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert status not in (ExitCode.COMPLETED, ExitCode.WARNING)
    assert f"{fact_sheet}: file is missing" in err
    [alert] = (clients_dir / "perfect-score" / "alerts").iterdir()
    assert str(alert) in err


def test_handoffs_and_queue_show_what_a_reply_asked_and_what_its_draft_answers(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run(clients_dir, "perfect-score", "2026-12-21", model=model)
    approve_all(clients_dir / "perfect-score", datetime(2026, 12, 21, 16, 30).astimezone())
    answer_day_2(model)
    run(clients_dir, "perfect-score", "2026-12-22", model=model)
    capsys.readouterr()

    handoffs(clients_dir, "perfect-score")
    listing = capsys.readouterr().out
    queue(clients_dir, "perfect-score")
    waiting = capsys.readouterr().out

    assert "Cause: hand-off topic (referral fees)" in listing
    assert "Summary: Whether Perfect Score pays referral fees" in listing
    assert 'Asked as: "do you pay referral fees?"' in listing
    assert "Cause: hand-off topic (call-backs)" in listing
    assert (
        "Answers: What Perfect Score does for declined customers; How quickly they can be seen"
        in waiting
    )


# --- While a run from the command line is going ----------------------------------------------


def test_while_a_command_line_run_is_going_the_dashboard_shows_it_and_refuses_a_save_or_a_run(
    clients_dir: Path, model: FakeModel
) -> None:
    folder = clients_dir / "perfect-score"
    fact_sheet = (folder / "fact-sheet.csv").read_text(encoding="utf-8")
    seen: list[object] = []
    with serve(folder, day_1_model()) as dashboard:

        def from_the_dashboard() -> None:
            seen.append(dashboard.get(SIMULATION).json()["running"])
            for path, body in (
                (f"{CLIENT}/setup/text", {"part": "fact sheet", "text": fact_sheet}),
                (f"{SIMULATION}/run-next", None),
            ):
                response = dashboard.post(path, json=body)
                seen.append((response.status_code, response.json() if response.content else None))

        model.script(Role.DECIDER, ELIGIBLE, matching=B01, doing=from_the_dashboard)
        status = run(clients_dir, "perfect-score", "2026-12-21", model=model)

    going = {"detail": "The run of 2026-12-21 is still going; wait until it ends"}
    assert seen == ["2026-12-21", (409, going), (409, going)]
    assert status == ExitCode.COMPLETED
    assert [logged.run_date for logged in list_runs(folder)] == [date(2026, 12, 21)]
