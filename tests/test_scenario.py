"""The scenario the spec's answer key describes, on the brief's data: Day 1, every Draft
approved, Day 2, then Day 2 again with the Fact sheet removed.

The answer key gives each reason in its own words. Where the pipeline's one-line reason says
the same thing in other words, the key's row lists what the reason must say (a ``Says``);
the outcome and the rule are always asserted exactly.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    BusinessState,
    Decision,
    Draft,
    Outcome,
    RunResult,
    RunStatus,
    approve_all,
    list_decisions,
    list_facts_in_force,
    list_handoffs,
    list_outbox,
    list_prospects,
    list_queue,
    list_runs,
    list_suppressions,
    list_threads,
    read_thread,
    run_day,
)
from outreach.cli import ExitCode, main
from outreach.model import Role
from tests.answer_key import (
    B01_ID,
    B01_REPLY,
    B03_ID,
    B09_ID,
    B14_ID,
    B14_REPLY,
    HOW_QUICKLY,
    WHAT_WE_DO,
    answer_day_2,
)
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
#: Every Day 1 Draft is approved the morning it is drafted, before any Day 2 reply arrives.
APPROVED_AT = datetime(2026, 12, 21, 8, 30, tzinfo=timezone(timedelta(hours=10)))
B02_ID = "B-02 2026-12-21T15:45+10:00"
TWO_DAYS = "Free reviews are currently booked within 2 business days."
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."


@dataclass(frozen=True)
class Says:
    """A reason the answer key words differently: the pipeline's must say each of these."""

    phrases: tuple[str, ...]


def says(*phrases: str) -> Says:
    return Says(phrases)


type Reason = str | Says
#: One row of the answer key: the item, its outcome, the rule that decided it, and why.
type Row = tuple[str, Outcome, str, Reason]

ELIGIBLE = (Outcome.DRAFT, "Passed all rules", "Eligible")

DAY_1_KEY: list[Row] = [
    ("B-01", *ELIGIBLE),
    ("B-02", *ELIGIBLE),
    ("B-03", *ELIGIBLE),
    ("B-04", Outcome.DRAFT, "Passed all rules", "Eligible; instruction-like text in notes ignored"),
    ("B-05", Outcome.SKIP, "Not a competitor", "Type is credit repair, a competitor"),
    ("B-06", Outcome.SKIP, "Not a debt collector", "Type is debt collector"),
    (
        "B-07",
        Outcome.SKIP,
        "Email from own website",
        "Email source is a bought list, not the website",
    ),
    ("B-08", Outcome.SKIP, "Service area", "Postcode 2487 is outside the area"),
    ("B-09", *ELIGIBLE),
    ("B-10", Outcome.SKIP, "One contact per Business", "Same Business as B-03"),
    ("B-11", Outcome.SKIP, "Still trading", says("ceased trading")),
    ("B-12", Outcome.SKIP, "Published email", "No published email address"),
    ("B-13", Outcome.SKIP, "Do-not-contact list", "On the do-not-contact list"),
    ("B-14", *ELIGIBLE),
]

DAY_2_KEY: list[Row] = [
    (
        "2026-12-22 Booking time",
        Outcome.FACT_CHANGED,
        "Fact change",
        says("5 business days", "no queued Draft used it", "no approved email quoted it"),
    ),
    (
        B01_ID,
        Outcome.DRAFT_AND_HAND_OFF,
        "Hand-off topic",
        says(
            f"Draft answers: {WHAT_WE_DO['summary']} | {HOW_QUICKLY['summary']}",
            "Hand-off (referral fees)",
        ),
    ),
    (B02_ID, Outcome.STOP, "Stop keyword", says("Business Suppressed for good", "no Draft")),
    (B03_ID, Outcome.DRAFT, "Fact sheet", says("Draft answers", "guaranteed")),
    (B09_ID, Outcome.DRAFT, "Fact sheet", says("Draft answers", "client's details")),
    (B14_ID, Outcome.HAND_OFF, "Hand-off topic", says("Hand-off (call-backs)")),
    ("B-15", *ELIGIBLE),
    (
        "B-16",
        Outcome.SKIP,
        "One contact per Business",
        "Same Business as B-01, already Contacted",
    ),
]


def test_the_brief_s_three_runs_match_the_answer_key(
    clients_dir: Path, perfect_score: Path, model: FakeModel
) -> None:
    # Run 1: Day 1. Six Drafts are queued, and all six are approved.
    day_1 = run_day(perfect_score, DAY_1, model)

    assert day_1.status is RunStatus.COMPLETED
    assert_matches_the_key(day_1, DAY_1_KEY)
    assert [draft.thread for draft in list_queue(perfect_score)] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-09",
        "B-14",
    ]
    first_emails = model.requests_for(Role.WRITER)
    assert len(first_emails) == 6
    assert not any(TWO_DAYS in request.user for request in first_emails)

    approved = approve_all(perfect_score, APPROVED_AT)

    assert len(approved.approved) == 6
    assert approved.refused == {}
    assert list_queue(perfect_score) == []

    # Run 2: Day 2, with its new Prospects, replies and the overnight Fact change.
    answer_day_2(model)
    model.requests.clear()

    day_2 = run_day(perfect_score, DAY_2, model)

    assert day_2.status is RunStatus.COMPLETED
    assert_matches_the_key(day_2, DAY_2_KEY)
    queue = {draft.thread: draft for draft in list_queue(perfect_score)}
    assert list(queue) == ["B-01", "B-03", "B-09", "B-15"]
    assert all(check.passed for draft in queue.values() for check in draft.checks)
    assert [(h.thread, h.question and h.question.topic) for h in list_handoffs(perfect_score)] == [
        ("B-01", "referral fees"),
        ("B-14", "call-backs"),
    ]
    # B-01: the Draft answers what Perfect Score does and how quickly, at the new booking time.
    b01 = queue["B-01"]
    assert [answer.summary for answer in b01.answers] == [
        WHAT_WE_DO["summary"],
        HOW_QUICKLY["summary"],
    ]
    assert "Booking time" in b01.facts_used
    [b01_writing] = [r for r in model.requests_for(Role.WRITER) if B01_REPLY in r.user]
    assert FIVE_DAYS in b01_writing.user
    assert TWO_DAYS not in b01_writing.user
    # B-02: Suppressed for good; nothing drafted.
    [suppression] = list_suppressions(perfect_score)
    assert (suppression.domain, suppression.thread, suppression.reply) == (
        "northsidefinance.example",
        "B-02",
        B02_ID,
    )
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED
    # B-03: no guarantee of approval or a timeframe, and what can be done.
    assert_answers_from(queue["B-03"], "What we can't do")
    # B-09: the customer's details declined, because customers book directly.
    assert_answers_from(queue["B-09"], "How to refer", "Your customer")
    # B-14: a call-back is for a person only, with no holding email.
    assert not any(B14_REPLY in request.user for request in model.requests_for(Role.WRITER))
    # B-15: a first email, which never quotes the booking time.
    assert queue["B-15"].subject == "Introducing Perfect Score"
    assert queue["B-15"].answers == ()

    # Run 3: Day 2 again with the Fact sheet removed. It stops cleanly and changes nothing.
    runs = list_runs(perfect_score)
    remembered = everything_remembered(perfect_score, [run.run_id for run in runs])
    outbox_file = (perfect_score / "outbox.jsonl").read_bytes()
    (perfect_score / "fact-sheet.csv").unlink()
    model.requests.clear()

    status = main(
        ["run", "perfect-score", DAY_2.isoformat(), "--clients", str(clients_dir)],
        model=model,
        env_file=clients_dir / "no-such-folder" / ".env",
    )

    assert status == ExitCode.ERROR
    assert model.requests == []
    [*earlier, stopped] = list_runs(perfect_score)
    assert earlier == runs
    assert (stopped.run_date, stopped.status) == (DAY_2, RunStatus.STOPPED)
    assert stopped.alert is not None
    assert (stopped.alert.path, stopped.alert.cause) == (
        perfect_score / "fact-sheet.csv",
        "file is missing",
    )
    alert = stopped.alert.file.read_text(encoding="utf-8")
    assert DAY_2.isoformat() in alert
    assert str(perfect_score / "fact-sheet.csv") in alert
    assert everything_remembered(perfect_score, [run.run_id for run in runs]) == remembered
    assert (perfect_score / "outbox.jsonl").read_bytes() == outbox_file


def assert_matches_the_key(result: RunResult, key: list[Row]) -> None:
    """The run decided each item, in order, as the answer key's row for it says."""
    assert [(d.item_id, d.outcome, d.rule) for d in result.decisions] == [
        (item, outcome, rule) for item, outcome, rule, _ in key
    ]
    for decision, (*_, reason) in zip(result.decisions, key, strict=True):
        assert_gives(decision, reason)


def assert_gives(decision: Decision, reason: Reason) -> None:
    if isinstance(reason, str):
        assert decision.reason == reason, decision
    else:
        missing = [p for p in reason.phrases if p.casefold() not in decision.reason.casefold()]
        assert missing == [], decision


def assert_answers_from(draft: Draft, *facts: str) -> None:
    """A reply Draft answering one question from these Facts, having passed every check."""
    assert [answer.facts for answer in draft.answers] == [facts]
    assert set(facts) <= set(draft.facts_used)
    assert [check.name for check in draft.checks if check.passed] == [
        "Client's name",
        "Unsubscribe line",
        "Promise wording",
        "Customer details",
        "Reviewer",
    ]


def everything_remembered(client_folder: Path, run_ids: list[int]) -> dict[str, object]:
    """All that memory holds, as the core's public interface reads it, with what these runs
    decided and worked from."""
    threads = list_threads(client_folder)
    return {
        "queue": list_queue(client_folder),
        "hand-offs": list_handoffs(client_folder),
        "outbox": list_outbox(client_folder),
        "suppressions": list_suppressions(client_folder),
        "threads": threads,
        "each thread": [read_thread(client_folder, row.business.thread) for row in threads],
        "prospects": [list_prospects(client_folder, day) for day in (DAY_1, DAY_2)],
        "decisions": [list_decisions(client_folder, run_id) for run_id in run_ids],
        "facts in force": [list_facts_in_force(client_folder, run_id) for run_id in run_ids],
    }
