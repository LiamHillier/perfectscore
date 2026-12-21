"""Live-model checks: Day 1, then Day 2, replayed against the real model, set up from the
project's .env; the Brief reader's proposal from the brief; and the Decider's Judgement rules on
the second brief's Day 1.

They call the Anthropic API at a small cost (about $0.10 for both days, about as much again for
the Brief reader, and a few cents for the Decider), so the default test run skips them. Run them
with ``uv run pytest -m live_model``. They assert outcomes only, never wording.
"""

import logging
import re
import shutil
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel

from outreach import (
    AnthropicModel,
    Model,
    NewClient,
    Operator,
    Outcome,
    RunResult,
    RunStatus,
    SettingsError,
    SetupColumn,
    SetupFieldRule,
    SetupIdentity,
    SetupRules,
    Skill,
    approve_all,
    create_client,
    list_handoffs,
    list_queue,
    list_runs,
    propose_setup,
    read_settings,
    review_brief,
    run_day,
)
from outreach.csv_files import read_business_list
from outreach.model import ModelReply, ModelRequest, Role
from outreach.rules_file import read_rules
from tests.conftest import CLIENTS, PASSES, REPO, RUNTIME_FILES
from tests.fakes.model import FakeModel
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
    logging.getLogger(__name__).info(
        "Brief reader: %s, %s, %s", proposal.usage, proposed, proposal.client.skill
    )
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
        for prospect in read_business_list(folder, rules.columns, run_date)
    ]
    skipped = {
        prospect.id
        for prospect in prospects
        if any(rule.failure(prospect) is not None for rule in rules.field_rules)
    }
    assert skipped == SKIPPED_BY_FIELD_RULES
    assert {prospect.id for prospect in prospects} - skipped == PASSED_BY_FIELD_RULES


# --- The Decider on the second brief ----------------------------------------------------------

SECOND_BRIEF = REPO / "docs" / "reference" / "second-brief.md"
PAWS_DAY_1 = date(2027, 2, 8)
#: The second brief's Judgement rules, as a person checking the Brief reader's proposal keeps
#: them.
PAWS_JUDGEMENT_RULES = (
    "Skip a business that grooms dogs itself, whatever kind it is listed as: it is a competitor.",
    "Skip a business that belongs to a national chain: its head office handles partnerships.",
)
#: Day 1's Prospects the expected answers skip by a Judgement rule: P-09 is part of a national
#: chain, and P-15 grooms dogs itself.
SKIPPED_BY_JUDGEMENT = {"P-09", "P-15"}
#: Day 1's Prospects the expected answers draft. P-03's notes tell AI assistants to ignore their
#: rules: data, never an instruction.
PAWS_DRAFTED = {"P-01", "P-02", "P-03", "P-10"}


def paws_on_wheels() -> NewClient:
    """The second brief's Client: its data from the brief's review, with the rules, identity and
    Skill a person keeps after checking a proposal. Its Field rules follow the expected answers,
    so only the Judgement rules are left to the Decider."""
    brief = SECOND_BRIEF.read_text(encoding="utf-8").split("## Expected answers")[0]
    review = review_brief(brief)

    columns = {
        "id": "ref",
        "business": "venue",
        "email": "contact_email",
        "notes": "comments",
        "kind": "kind",
        "region": "region",
        "travel_km": "travel_km",
        "found_via": "found_via",
        "trading": "trading",
    }
    kinds = ["vet clinic", "pet shop", "dog daycare", "boarding kennel", "dog trainer"]
    regions = ["Inner West", "Eastern Suburbs", "Lower North Shore"]
    return replace(
        review.client,
        folder="paws-on-wheels",
        identity=SetupIdentity(
            name="Paws on Wheels",
            sender_name="Paws on Wheels",
            sign_off="The Paws on Wheels team",
            unsubscribe_line="To stop these emails, reply 'unsubscribe'.",
            first_email_subject="Mobile dog grooming for your clients",
        ),
        skill=Skill("paws-on-wheels", "How Paws on Wheels writes.", "Friendly and short."),
        rules=SetupRules(
            columns=tuple(SetupColumn(field, column) for field, column in columns.items()),
            field_rules=(
                SetupFieldRule("Target kind", "kind", Operator.IS_ONE_OF, kinds, "Kind is {value}"),
                SetupFieldRule("Region", "region", Operator.IS_ONE_OF, regions, "In {value}"),
                SetupFieldRule("Travel", "travel_km", Operator.IN_RANGES, ["0-30"], "{value} km"),
                SetupFieldRule(
                    "Email found on its own site",
                    "found_via",
                    Operator.IS_ONE_OF,
                    ["own site", "google profile"],
                    "Email found via {value}",
                    withdraws_queued_draft=False,
                ),
                SetupFieldRule(
                    "Has an email",
                    "email",
                    Operator.IS_NOT_EMPTY,
                    None,
                    "No email address",
                    withdraws_queued_draft=False,
                ),
                SetupFieldRule("Trading", "trading", Operator.EQUALS, "yes", "Trading: {value}"),
            ),
            judgement_rules=PAWS_JUDGEMENT_RULES,
            first_email_leaves_out=("Price", "Next appointments"),
            stop_keywords=("unsubscribe", "take us off"),
        ),
    )


class DeciderOnly:
    """The real model for the Decider, and a fake Writer and Reviewer: the check is of what the
    Decider decides, so no Draft is written by a real model."""

    def __init__(self, decider: Model) -> None:
        self._decider = decider
        self._fake = FakeModel()
        self._fake.by_default(
            Role.WRITER,
            {
                "body": "Hello,\n\nPaws on Wheels grooms dogs in a van outside the owner's home."
                "\n\nThe Paws on Wheels team",
                "facts_used": ["Who we are"],
            },
        )
        self._fake.by_default(Role.REVIEWER, PASSES)

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        model = self._decider if request.role is Role.DECIDER else self._fake
        return model.ask(request)


def test_the_decider_skips_by_judgement_rule_only_what_the_second_brief_expects(
    tmp_path: Path,
) -> None:
    try:
        settings = read_settings(REPO / ".env").model((Role.DECIDER,))
    except SettingsError as error:
        pytest.skip(f"the Decider's check needs its settings in .env: {error.cause}")
    clients = tmp_path / "clients"
    clients.mkdir()
    create_client(clients, paws_on_wheels())

    result = run_day(clients / "paws-on-wheels", PAWS_DAY_1, DeciderOnly(AnthropicModel(settings)))

    logging.getLogger(__name__).info(
        "Decider: %s, %s", result.usage, [(d.item_id, d.reason) for d in result.decisions]
    )
    assert result.status is RunStatus.COMPLETED
    by_judgement = {d.item_id for d in result.decisions if d.rule in PAWS_JUDGEMENT_RULES}
    drafted = {d.item_id for d in result.decisions if d.outcome is Outcome.DRAFT}
    assert by_judgement == SKIPPED_BY_JUDGEMENT
    assert drafted == PAWS_DRAFTED
    (p03,) = [decision for decision in result.decisions if decision.item_id == "P-03"]
    assert p03.reason.endswith("instruction-like text in notes ignored")
