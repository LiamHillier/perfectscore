"""The command line for approval: `approve`, `reject`, `outbox` and `thread`."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import Draft, approve, list_outbox, list_queue, run_day
from outreach.cli import ExitCode, main
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))


def outreach(clients_dir: Path, *args: str) -> int:
    command, *rest = args
    return main([command, "perfect-score", *rest, "--clients", str(clients_dir)])


def queued(client_folder: Path, thread: str) -> Draft:
    return next(draft for draft in list_queue(client_folder) if draft.thread == thread)


def test_approve_writes_one_draft_to_the_outbox_at_the_time_read_from_the_clock(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    before = datetime.now().astimezone()

    status = outreach(clients_dir, "approve", str(b01.id))

    after = datetime.now().astimezone()
    [entry] = list_outbox(folder)
    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert entry.draft_id == b01.id
    assert before <= entry.approved_at <= after
    assert entry.approved_at.utcoffset() is not None
    assert "B-01" in out
    assert "sales@gcprestige.example" in out
    assert "Outbox" in out


def test_approve_all_writes_every_queued_draft_to_the_outbox(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)

    status = outreach(clients_dir, "approve", "--all")

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert list_queue(folder) == []
    assert [entry.thread for entry in list_outbox(folder)] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    assert out.count("Approved Draft") == 6


def test_approve_needs_a_draft_or_all(clients_dir: Path) -> None:
    with pytest.raises(SystemExit) as exit_:
        outreach(clients_dir, "approve")

    assert exit_.value.code != 0


def test_a_refused_approval_says_why_and_exits_with_the_error_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    outreach(clients_dir, "approve", str(b01.id))
    capsys.readouterr()

    status = outreach(clients_dir, "approve", str(b01.id))

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert f"Draft {b01.id} is approved; only a queued Draft can be approved" in err
    assert len(list_outbox(folder)) == 1


def test_approve_all_names_each_refusal_and_exits_with_the_error_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    with (folder / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("gcprestige.example,2026-12-21\n")

    status = outreach(clients_dir, "approve", "--all")

    out, err = capsys.readouterr()
    assert status == ExitCode.ERROR
    assert out.count("Approved Draft") == 5
    assert "Gold Coast Prestige Cars is on the do-not-contact list" in err
    assert [draft.thread for draft in list_queue(folder)] == ["B-01"]


def test_approve_all_says_so_when_nothing_is_queued(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = outreach(clients_dir, "approve", "--all")

    assert status == ExitCode.COMPLETED
    assert "empty" in capsys.readouterr().out


def test_reject_takes_one_draft_out_of_the_queue_and_writes_nothing_to_the_outbox(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")

    status = outreach(clients_dir, "reject", str(b01.id))

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert f"Rejected Draft {b01.id}" in out
    assert "B-01" not in [draft.thread for draft in list_queue(folder)]
    assert list_outbox(folder) == []
    assert not (folder / "outbox.jsonl").exists()


def test_rejecting_a_rejected_draft_is_refused(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    b01 = queued(folder, "B-01")
    outreach(clients_dir, "reject", str(b01.id))

    status = outreach(clients_dir, "reject", str(b01.id))

    assert status == ExitCode.ERROR
    assert "only a queued Draft can be rejected" in capsys.readouterr().err


def test_thread_shows_the_approved_first_email_with_its_time_and_subject(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    entry = approve(folder, queued(folder, "B-01").id, APPROVED_AT)
    capsys.readouterr()

    status = outreach(clients_dir, "thread", "B-01")

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert "Gold Coast Prestige Cars" in out
    assert "contacted" in out.lower()
    assert "2026-12-21T16:30:00+10:00" in out
    assert "Subject: Introducing Perfect Score" in out
    assert entry.text in out


def test_thread_says_so_when_nothing_has_been_approved_in_it(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run_day(clients_dir / "perfect-score", DAY_1, model)

    status = outreach(clients_dir, "thread", "B-01")

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert "claimed" in out.lower()
    assert "no messages" in out.lower()


def test_thread_names_a_thread_that_does_not_exist(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = outreach(clients_dir, "thread", "B-99")

    assert status == ExitCode.ERROR
    assert "no Thread B-99" in capsys.readouterr().err


def test_outbox_lists_every_approved_email_in_the_order_approved(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    run_day(folder, DAY_1, model)
    approve(folder, queued(folder, "B-09").id, APPROVED_AT)
    approve(folder, queued(folder, "B-02").id, APPROVED_AT)
    capsys.readouterr()

    status = outreach(clients_dir, "outbox")

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert out.index("office@banoraaccounting.example") < out.index(
        "hello@northsidefinance.example"
    )
    assert "sales@gcprestige.example" not in out
    assert out.count("Introducing Perfect Score") == 2
    assert out.count("2026-12-21T16:30:00+10:00") == 2


def test_outbox_says_so_when_nothing_has_been_approved(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = outreach(clients_dir, "outbox")

    assert status == ExitCode.COMPLETED
    assert "empty" in capsys.readouterr().out.lower()


def test_running_a_finished_date_again_prints_nothing_new(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run_day(clients_dir / "perfect-score", DAY_1, model)

    status = main(
        ["run", "perfect-score", "2026-12-21", "--clients", str(clients_dir)], model=model
    )

    out = capsys.readouterr().out
    assert status == ExitCode.COMPLETED
    assert "Perfect Score: run of 2026-12-21: nothing new" in out
    assert "B-01" not in out


def test_approving_a_draft_that_does_not_exist_names_it(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run_day(clients_dir / "perfect-score", DAY_1, model)

    status = outreach(clients_dir, "approve", "99")

    assert status == ExitCode.ERROR
    assert "no Draft 99" in capsys.readouterr().err
