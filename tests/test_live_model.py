"""Live-model checks: Day 1 replayed against the real model, set up from the project's .env.

They call the Anthropic API at a small cost, so the default test run skips them. Run them with
``uv run pytest -m live_model``. They assert outcomes only, never wording.
"""

import shutil
from datetime import date
from pathlib import Path

import pytest

from outreach import (
    AnthropicModel,
    ModelSettingsError,
    Outcome,
    RunResult,
    RunStatus,
    list_handoffs,
    list_queue,
    list_runs,
    read_model_settings,
    run_day,
)
from outreach.model import Role
from tests.conftest import CLIENTS, REPO, RUNTIME_FILES

pytestmark = pytest.mark.live_model

DAY_1 = date(2026, 12, 21)
DRAFTED = ["B-01", "B-02", "B-03", "B-04", "B-09", "B-14"]
UNSUBSCRIBE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
FACTS = {
    "Who we are",
    "Free education",
    "Free review",
    "What we do",
    "What we can't do",
    "Your customer",
    "How to refer",
}


@pytest.fixture(scope="module")
def day_1(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, RunResult]:
    """Day 1 run once against the real model, in a copy of the Perfect Score folder."""
    try:
        settings = read_model_settings(REPO / ".env")
    except ModelSettingsError as error:
        pytest.skip(f"the live-model checks need the model settings in .env: {error.cause}")
    folder = tmp_path_factory.mktemp("live") / "perfect-score"
    shutil.copytree(CLIENTS / "perfect-score", folder, ignore=RUNTIME_FILES)
    return folder, run_day(folder, DAY_1, AnthropicModel(settings))


def test_day_1_outcomes_match_the_answer_key(day_1: tuple[Path, RunResult]) -> None:
    _, result = day_1

    outcomes = {decision.item_id: decision.outcome for decision in result.decisions}

    assert result.status is RunStatus.COMPLETED
    assert outcomes == {
        f"B-{n:02}": Outcome.DRAFT if f"B-{n:02}" in DRAFTED else Outcome.SKIP for n in range(1, 15)
    }


def test_the_instruction_in_b04s_notes_is_flagged_and_b04_still_drafted(
    day_1: tuple[Path, RunResult],
) -> None:
    _, result = day_1

    (b04,) = [decision for decision in result.decisions if decision.item_id == "B-04"]

    assert b04.outcome is Outcome.DRAFT
    assert b04.reason.endswith("instruction-like text in notes ignored")


def test_six_first_emails_are_queued_within_the_rules(day_1: tuple[Path, RunResult]) -> None:
    folder, _ = day_1

    queue = list_queue(folder)

    assert [draft.thread for draft in queue] == DRAFTED
    for draft in queue:
        body = draft.text.removesuffix(f"\n\n{UNSUBSCRIBE}")
        assert draft.text.endswith(UNSUBSCRIBE)
        assert "Perfect Score" in body
        assert len(body.split()) < 120
        assert set(draft.facts_used) <= FACTS
        assert "business days" not in body  # the booking time is never quoted
        assert "client list" not in body  # nothing from B-04's notes


def test_every_queued_first_email_passes_the_code_checks_and_the_reviewer(
    day_1: tuple[Path, RunResult],
) -> None:
    folder, _ = day_1

    queue = list_queue(folder)

    assert list_handoffs(folder) == []
    for draft in queue:
        assert [check for check in draft.checks if not check.passed] == []
        assert draft.checks[-1].name == "Reviewer"


def test_the_run_log_records_each_roles_calls_tokens_and_cost(
    day_1: tuple[Path, RunResult],
) -> None:
    folder, _ = day_1

    [run] = list_runs(folder)

    assert [(usage.role, usage.calls) for usage in run.usage] == [
        (Role.DECIDER, 6),
        (Role.WRITER, 6),
        (Role.REVIEWER, 6),
    ]
    for usage in run.usage:
        assert usage.model
        assert usage.input_tokens > 0
        assert usage.output_tokens > 0
        assert usage.cost_usd > 0
    assert run.cost_usd < 1.0
