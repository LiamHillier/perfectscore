"""The pipeline opens its own Hand-offs through the MCP server when the environment file enables
it, and directly through the core, with the rest of the run, when it does not. Either way a run
opens the same Hand-offs."""

import logging
import shutil
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    HandOffCause,
    HandOffOpener,
    HandOffRequest,
    McpHandOffs,
    SettingsError,
    approve_all,
    list_handoffs,
    list_runs,
    open_handoff,
    read_settings,
    run_day,
)
from outreach.cli import ExitCode, main
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.conftest import ELIGIBLE, FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
B04_EMAIL = "rentals@surfcitypm.example"
B14_EMAIL = "partners@gcbizacc.example"


def with_every_kind_of_handoff(model: FakeModel) -> None:
    """Day 1: the Reviewer fails B-04's first email (a Hand-off carrying the failed Draft) and
    the Decider is unsure about B-14. Day 2, as the answer key reads it: B-01 asks about
    referral fees (a Hand-off carrying the question), and B-14's reply names a Thread that
    does not exist, since nothing was drafted for it."""
    same_day = f"{FIRST_EMAIL['body']}\n\nWe see people on the same day."
    model.script(Role.WRITER, {**FIRST_EMAIL, "body": same_day}, matching=B04_EMAIL)
    model.script(
        Role.REVIEWER,
        {"verdict": "fail", "reason": "Says people are seen on the same day; no Fact says so"},
        matching="on the same day",
    )
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching=B14_EMAIL,
    )
    answer_day_2(model)


def two_days(client_folder: Path, model: FakeModel, opener: HandOffOpener | None = None) -> None:
    run_day(client_folder, DAY_1, model, handoff_opener=opener)
    approve_all(client_folder, APPROVED_AT)
    run_day(client_folder, DAY_2, model, handoff_opener=opener)


@pytest.fixture
def direct(perfect_score: Path, model: FakeModel, tmp_path: Path) -> Path:
    """Another copy of the Client folder, run for both days with no opener: the run opens its
    Hand-offs itself."""
    with_every_kind_of_handoff(model)
    folder = shutil.copytree(perfect_score, tmp_path / "direct" / "perfect-score")
    two_days(folder, model)
    return folder


class ThroughTheCore:
    """Opens each Hand-off as the MCP server's create_hand_off tool does, through the core's
    public interface, and keeps what it was asked to open."""

    def __init__(self) -> None:
        self.asked: list[HandOffRequest] = []

    def open(self, client_folder: Path, requests: Sequence[HandOffRequest]) -> None:
        for request in requests:
            open_handoff(client_folder, request)
        self.asked += requests


def test_a_run_with_an_opener_opens_the_same_handoffs_through_it_as_a_run_without_one(
    perfect_score: Path, model: FakeModel, direct: Path
) -> None:
    opener = ThroughTheCore()

    two_days(perfect_score, model, opener)

    opened = list_handoffs(perfect_score)
    assert opened == list_handoffs(direct)
    assert [handoff.cause for handoff in opened] == [
        HandOffCause.REVIEWER,
        HandOffCause.DECIDER_UNSURE,
        HandOffCause.HANDOFF_TOPIC,
        HandOffCause.UNKNOWN_THREAD,
    ]
    assert [request.summary for request in opener.asked] == [h.summary for h in opened]


def test_a_handoff_with_no_thread_business_or_reason_opens_the_same_either_way(
    perfect_score: Path, model: FakeModel, tmp_path: Path
) -> None:
    """A reply naming no Thread, and a Decider unsure with no reason: what a run asks to open
    passes what the core asks of any Hand-off, so the server never refuses it."""
    replies = perfect_score / "inbox" / DAY_1.isoformat() / "replies.csv"
    replies.write_text(
        'thread,received_at,message\n,2026-12-21T10:00+10:00,"Who is this?"\n', encoding="utf-8"
    )
    model.script(
        Role.DECIDER, {**ELIGIBLE, "outcome": "hand_off", "reason": " "}, matching=B14_EMAIL
    )
    direct = shutil.copytree(perfect_score, tmp_path / "direct" / "perfect-score")

    run_day(direct, DAY_1, model)
    run_day(perfect_score, DAY_1, model, handoff_opener=ThroughTheCore())

    opened = list_handoffs(perfect_score)
    assert opened == list_handoffs(direct)
    assert [(h.thread, h.business, h.summary) for h in opened] == [
        ("", "Unknown", 'Reply on Thread , which does not exist: "Who is this?"'),
        ("B-14", "GC Business Accountants", "No reason given (decider unsure)"),
    ]


def test_a_run_opens_its_handoffs_through_the_mcp_server_as_it_would_directly(
    perfect_score: Path, model: FakeModel, direct: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="outreach.mcp_handoffs")

    two_days(perfect_score, model, McpHandOffs())

    assert list_handoffs(perfect_score) == list_handoffs(direct)
    assert [r.getMessage() for r in caplog.records] == [
        "Opened 2 Hand-offs through the MCP server",
        "Opened 2 Hand-offs through the MCP server",
    ]


@pytest.mark.parametrize(
    ("env", "through_the_server"),
    [
        (None, False),
        ("ANTHROPIC_API_KEY=x\n", False),
        ("HANDOFFS_THROUGH_MCP_SERVER=\n", False),
        ("HANDOFFS_THROUGH_MCP_SERVER=false\n", False),
        ("HANDOFFS_THROUGH_MCP_SERVER = False\n", False),
        ("HANDOFFS_THROUGH_MCP_SERVER=true\n", True),
        ("HANDOFFS_THROUGH_MCP_SERVER=TRUE  # through the server\n", True),
    ],
)
def test_the_environment_file_says_whether_a_run_opens_its_handoffs_through_the_server(
    tmp_path: Path, env: str | None, through_the_server: bool
) -> None:
    env_file = tmp_path / ".env"
    if env is not None:
        env_file.write_text(env, encoding="utf-8")

    assert isinstance(read_settings(env_file).handoff_opener(), McpHandOffs) is through_the_server


def test_a_setting_that_is_neither_true_nor_false_is_refused_by_name(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("HANDOFFS_THROUGH_MCP_SERVER=yes please\n", encoding="utf-8")

    with pytest.raises(SettingsError) as refused:
        read_settings(env_file).handoff_opener()

    assert refused.value.cause == (
        "HANDOFFS_THROUGH_MCP_SERVER must be true or false, not 'yes please'"
    )


def test_outreach_run_opens_the_runs_handoffs_through_the_server_when_the_file_says_so(
    clients_dir: Path, model: FakeModel, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="outreach.mcp_handoffs")
    env_file = tmp_path / ".env"
    env_file.write_text("HANDOFFS_THROUGH_MCP_SERVER=true\n", encoding="utf-8")
    model.script(
        Role.DECIDER,
        {**ELIGIBLE, "outcome": "hand_off", "reason": "Unclear whether it is a lender itself"},
        matching=B14_EMAIL,
    )

    status = main(
        ["run", "perfect-score", "2026-12-21", "--clients", str(clients_dir)],
        model=model,
        env_file=env_file,
    )

    assert status == ExitCode.COMPLETED
    [handoff] = list_handoffs(clients_dir / "perfect-score")
    assert (handoff.thread, handoff.cause) == ("B-14", HandOffCause.DECIDER_UNSURE)
    assert [r.getMessage() for r in caplog.records] == ["Opened 1 Hand-off through the MCP server"]


def test_outreach_run_with_a_setting_neither_true_nor_false_stops_before_the_run(
    clients_dir: Path, model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("HANDOFFS_THROUGH_MCP_SERVER=1\n", encoding="utf-8")

    status = main(
        ["run", "perfect-score", "2026-12-21", "--clients", str(clients_dir)],
        model=model,
        env_file=env_file,
    )

    assert status == ExitCode.ERROR
    assert capsys.readouterr().err == (
        f"error: {env_file}: HANDOFFS_THROUGH_MCP_SERVER must be true or false, not '1'\n"
    )
    assert list_runs(clients_dir / "perfect-score") == []


def test_when_the_server_cannot_be_started_the_run_opens_its_handoffs_directly_and_warns(
    perfect_score: Path, model: FakeModel, direct: Path, caplog: pytest.LogCaptureFixture
) -> None:
    no_server = McpHandOffs(command=[str(perfect_score / "no-such-python")])

    two_days(perfect_score, model, no_server)

    assert list_handoffs(perfect_score) == list_handoffs(direct)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert warnings[0].startswith(
        "Could not open 2 Hand-offs through the MCP server, so opened them directly: "
    )
