"""The command line for answering a Hand-off with Guidance: `draft`, and how `queue`, `handoffs`
and `runs` show it."""

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    DraftStatus,
    HandOff,
    approve_all,
    draft_from_handoff,
    list_handoffs,
    list_queue,
    now,
    run_day,
)
from outreach.cli import ExitCode, main
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
GUIDANCE = "We don't pay referral fees. We keep the review free for the customer instead."
ANSWER: dict[str, object] = {
    "body": (
        "Hello,\n\nPerfect Score offers a free credit file review. We don't pay referral fees; "
        "we keep the review free for your customer instead.\n\nThe Perfect Score team"
    ),
    "facts_used": ["Free review"],
}
PROMISING = "Say we guarantee approval."
PROMISE: dict[str, object] = {
    "body": "Hello,\n\nWe guarantee approval.\n\nThe Perfect Score team",
    "facts_used": [],
}


def outreach(
    clients_dir: Path,
    *args: str,
    model: FakeModel | None = None,
    clock: Callable[[], datetime] = now,
) -> int:
    """Run a command for the Perfect Score copy. Without a model there are no model settings, so
    a test can never reach the real model."""
    command, *rest = args
    no_env_file = clients_dir / "no-such-folder" / ".env"
    return main(
        [command, "perfect-score", *rest, "--clients", str(clients_dir)],
        model=model,
        env_file=no_env_file,
        clock=clock,
    )


def day_2_answered(folder: Path, model: FakeModel) -> HandOff:
    """Day 1 approved and Day 2 run as the answer key says; B-01's referral-fees Hand-off."""
    run_day(folder, DAY_1, model)
    approve_all(folder, APPROVED_AT)
    answer_day_2(model)
    run_day(folder, DAY_2, model)
    [fees] = [h for h in list_handoffs(folder) if h.thread == "B-01"]
    return fees


def test_draft_writes_a_draft_from_the_guidance_at_the_time_on_the_clock(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    [waiting] = [draft for draft in list_queue(folder) if draft.thread == "B-01"]
    model.script(Role.WRITER, ANSWER, matching=GUIDANCE)
    capsys.readouterr()

    status = outreach(
        clients_dir,
        "draft",
        str(fees.id),
        "--guidance",
        GUIDANCE,
        model=model,
        clock=lambda: DRAFTED_AT,
    )

    out = capsys.readouterr().out
    [new] = [draft for draft in list_queue(folder) if draft.thread == "B-01"]
    assert status == ExitCode.COMPLETED
    assert new.written_at == DRAFTED_AT
    assert f"Draft {new.id}" in out
    assert f"Hand-off {fees.id}" in out
    assert f"Draft {waiting.id}" in out
    assert "withdrawn" in out


def test_a_draft_that_fails_its_checks_says_why_and_exits_with_the_warning_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    model.script(Role.WRITER, PROMISE, matching=PROMISING)
    capsys.readouterr()

    status = outreach(clients_dir, "draft", str(fees.id), "--guidance", PROMISING, model=model)

    captured = capsys.readouterr()
    assert status == ExitCode.WARNING
    assert 'Uses promise wording: "we guarantee"' in captured.out
    assert f"Hand-off {fees.id} stays open" in captured.out


def test_a_refused_draft_says_why_and_exits_with_the_error_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    (folder / "fact-sheet.csv").unlink()
    capsys.readouterr()

    status = outreach(clients_dir, "draft", str(fees.id), "--guidance", GUIDANCE, model=model)

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert "refused: " in err
    assert "fact-sheet.csv: file is missing" in err
    assert str(folder / "alerts") in err


def test_a_model_error_is_reported_and_exits_with_the_error_code(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    model.fail(Role.WRITER, "overloaded", matching=GUIDANCE)
    capsys.readouterr()

    status = outreach(clients_dir, "draft", str(fees.id), "--guidance", GUIDANCE, model=model)

    err = capsys.readouterr().err
    assert status == ExitCode.ERROR
    assert "overloaded" in err
    assert "nothing was changed" in err.lower()


def test_queue_shows_the_guidance_beside_the_draft_written_from_it(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    model.script(Role.WRITER, ANSWER, matching=GUIDANCE)
    drafted = draft_from_handoff(folder, fees.id, GUIDANCE, DRAFTED_AT, model).draft
    capsys.readouterr()

    outreach(clients_dir, "queue")

    out = capsys.readouterr().out
    entry = out.split(f"Draft {drafted.id}  ")[1].split("-" * 72)[0]
    assert f"Guidance on Hand-off {fees.id}, from a person: {GUIDANCE}" in entry
    assert out.count("Guidance on Hand-off") == 1


def test_handoffs_shows_the_guidance_given_and_why_its_draft_failed(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    model.script(Role.WRITER, PROMISE, matching=PROMISING)
    failed = draft_from_handoff(folder, fees.id, PROMISING, DRAFTED_AT, model).draft
    assert failed.status is DraftStatus.FAILED
    capsys.readouterr()

    outreach(clients_dir, "handoffs")

    out = capsys.readouterr().out
    entry = out.split(f"Hand-off {fees.id}  ")[1].split("-" * 72)[0]
    assert f"Guidance: {PROMISING}" in entry
    assert f'Draft {failed.id} from it failed: Uses promise wording: "we guarantee"' in entry


def test_runs_reports_what_drafting_outside_runs_cost_on_its_own_line(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = clients_dir / "perfect-score"
    fees = day_2_answered(folder, model)
    model.script(Role.WRITER, ANSWER, matching=GUIDANCE)
    draft_from_handoff(folder, fees.id, GUIDANCE, DRAFTED_AT, model)
    capsys.readouterr()

    outreach(clients_dir, "runs")

    lines = capsys.readouterr().out.splitlines()
    [outside] = [line for line in lines if line.startswith("Outside runs")]
    # One Writer call and one Reviewer call, each 100 tokens in, 20 out and $0.25.
    assert outside == (
        "Outside runs (Drafts from Guidance): 2 calls, 200 tokens in, 40 tokens out, $0.5000"
    )


def test_runs_says_nothing_of_drafting_outside_runs_when_there_was_none(
    clients_dir: Path, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    run_day(clients_dir / "perfect-score", DAY_1, model)
    capsys.readouterr()

    outreach(clients_dir, "runs")

    assert "Outside runs" not in capsys.readouterr().out
