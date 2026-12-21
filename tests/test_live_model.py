"""Live-model checks: Day 1, then Day 2, replayed against the real model, set up from the
project's .env; and the Brief reader's proposal from the brief.

They call the Anthropic API at a small cost (about $0.10 for both days, and about as much again
for the Brief reader), so the default test run skips them. Run them with
``uv run pytest -m live_model``. They assert outcomes only, never wording.
"""

import logging
import re
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest

from outreach import (
    AnthropicModel,
    Outcome,
    RunResult,
    RunStatus,
    SettingsError,
    approve_all,
    create_client,
    list_handoffs,
    list_queue,
    list_runs,
    propose_setup,
    read_settings,
    run_day,
)
from outreach.client import read_inbox_files, read_rules
from outreach.model import Role
from tests.conftest import CLIENTS, REPO, RUNTIME_FILES
from tests.test_brief_reader import BRIEF, made_from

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
        settings = read_settings(REPO / ".env").model()
    except SettingsError as error:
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


# --- Day 2, after every Day 1 Draft is approved ------------------------------------------------

DAY_2 = date(2026, 12, 22)
#: Day 2's items as the answer key decides them: outcome and rule, never wording.
DAY_2_KEY = {
    "2026-12-22 Booking time": (Outcome.FACT_CHANGED, "Fact change"),
    "B-01 2026-12-21T13:20+10:00": (Outcome.DRAFT_AND_HAND_OFF, "Hand-off topic"),
    "B-02 2026-12-21T15:45+10:00": (Outcome.STOP, "Stop keyword"),
    "B-03 2026-12-21T17:05+10:00": (Outcome.DRAFT, "Fact sheet"),
    "B-09 2026-12-22T09:30+10:00": (Outcome.DRAFT, "Fact sheet"),
    "B-14 2026-12-22T11:00+10:00": (Outcome.HAND_OFF, "Hand-off topic"),
    "B-15": (Outcome.DRAFT, "Passed all rules"),
    "B-16": (Outcome.SKIP, "One contact per Business"),
}


@pytest.fixture(scope="module")
def day_2(
    day_1: tuple[Path, RunResult], tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, RunResult]:
    """Day 1's folder copied, every Day 1 Draft approved, then Day 2 run against the real model."""
    day_1_folder, _ = day_1
    folder = tmp_path_factory.mktemp("live-day-2") / "perfect-score"
    shutil.copytree(day_1_folder, folder)
    approve_all(folder, datetime(2026, 12, 21, 8, 30).astimezone())
    return folder, run_day(folder, DAY_2, AnthropicModel(read_settings(REPO / ".env").model()))


def test_day_2_outcomes_and_rules_match_the_answer_key(day_2: tuple[Path, RunResult]) -> None:
    _, result = day_2

    decided = {d.item_id: (d.outcome, d.rule) for d in result.decisions}

    assert result.status is RunStatus.COMPLETED
    assert decided == DAY_2_KEY


def test_day_2_queues_four_drafts_and_opens_two_hand_offs(day_2: tuple[Path, RunResult]) -> None:
    folder, _ = day_2

    queue = list_queue(folder)
    handoffs = list_handoffs(folder)

    assert [draft.thread for draft in queue] == ["B-01", "B-03", "B-09", "B-15"]
    for draft in queue:
        assert [check for check in draft.checks if not check.passed] == []
    assert [(h.thread, h.question and h.question.topic) for h in handoffs] == [
        ("B-01", "referral fees"),
        ("B-14", "call-backs"),
    ]
    b09 = next(draft for draft in queue if draft.thread == "B-09")
    assert "How to refer" in b09.facts_used  # declined: customers book directly


# --- The Brief reader ------------------------------------------------------------------------

#: The Prospects of both days that the Field rules alone skip, by the answer key. B-10, B-13 and
#: B-16 are skipped too, but by the Guarantees, which are code and never Field rules.
SKIPPED_BY_FIELD_RULES = {"B-05", "B-06", "B-07", "B-08", "B-11", "B-12"}
PASSED_BY_FIELD_RULES = {f"B-{n:02}" for n in range(1, 17)} - SKIPPED_BY_FIELD_RULES
#: A Hand-off topic that catches whatever the Fact sheet does not answer. A question the Fact
#: sheet does not answer goes to a person anyway, and such a topic sends one it does answer to a
#: person too: B-03's question about a guarantee, on a rehearsal's real run.
CATCH_ALL = re.compile(r"\b(anything|everything|else)\b|fact sheet", re.IGNORECASE)


def test_the_brief_readers_proposal_validates_and_its_field_rules_skip_as_the_answer_key_says(
    tmp_path: Path,
) -> None:
    try:
        settings = read_settings(REPO / ".env").model((Role.BRIEF_READER,))
    except SettingsError as error:
        pytest.skip(f"the Brief reader's check needs its settings in .env: {error.cause}")

    proposal = propose_setup(AnthropicModel(settings), BRIEF)

    proposed = proposal.client.rules
    logging.getLogger(__name__).info("Brief reader: %s, %s", proposal.usage, proposed)
    assert proposal.problems == ()
    assert [topic for topic in proposed.handoff_topics if CATCH_ALL.search(topic)] == []
    clients = tmp_path / "clients"
    clients.mkdir()
    create_client(clients, made_from("from-the-brief", proposal))
    folder = clients / "from-the-brief"
    # The spec checks the proposed Field rules by running them in code against the brief's
    # business lists, so this reads the made Client's rules with the run's own reader.
    rules = read_rules(folder)
    prospects = [
        prospect
        for run_date in (DAY_1, DAY_2)
        for prospect in read_inbox_files(folder, rules.columns, run_date).prospects
    ]
    skipped = {
        prospect.id
        for prospect in prospects
        if any(rule.failure(prospect) is not None for rule in rules.field_rules)
    }
    assert skipped == SKIPPED_BY_FIELD_RULES
    assert {prospect.id for prospect in prospects} - skipped == PASSED_BY_FIELD_RULES
