"""A second, made-up Client (Tidewater Home Loans, in tests/clients/tidewater) runs end to end
from its own folder with no change to any code, so nothing about Perfect Score lives in code.
A rule changed in a Client's files changes the next run's decisions, and each Client's memory
is its own file."""

import csv
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    ItemKind,
    Outcome,
    Question,
    RunStatus,
    approve_all,
    list_handoffs,
    list_outbox,
    list_queue,
    list_runs,
    list_suppressions,
    run_day,
)
from outreach.identity_file import read_identity
from outreach.model import Role
from outreach.rules_file import read_rules
from tests.fakes.model import FakeModel
from tests.made_up_client import DAY_1, DAY_2, make_tidewater, tidewater_model

#: Tidewater's first emails are approved the afternoon they are drafted, Melbourne time.
APPROVED_AT = datetime(2027, 2, 1, 14, 0, tzinfo=timezone(timedelta(hours=11)))
UNSUBSCRIBE = "Reply no thanks and we will not write again."
JUDGEMENT_RULE = "Skip an agency that sells only commercial property."
#: What only Perfect Score's files say. None of it may reach a model or an email of another Client.
PERFECT_SCORE_WORDS = (
    "Perfect Score",
    "562270",
    "credit repair",
    "Booking time",
    "referral fees",
    "call-backs",
    "4000-4299",
    "remove me",
)


def test_a_second_client_runs_end_to_end_from_its_own_folder(tmp_path: Path) -> None:
    tidewater = make_tidewater(tmp_path)
    model = tidewater_model()

    day_1 = run_day(tidewater, DAY_1, model)

    assert day_1.status is RunStatus.COMPLETED
    assert day_1.client_name == "Tidewater Home Loans"
    assert [(d.item_id, d.outcome, d.rule, d.reason) for d in day_1.decisions] == [
        ("T-101", Outcome.DRAFT, "Passed all rules", "Eligible"),
        ("T-102", Outcome.DRAFT, "Passed all rules", "Eligible"),
        ("T-103", Outcome.SKIP, "Melbourne", "Postcode 3220 is outside Melbourne"),
        ("T-104", Outcome.SKIP, JUDGEMENT_RULE, "Sells only commercial property"),
        ("T-105", Outcome.SKIP, "Do-not-contact list", "On the do-not-contact list"),
        ("T-106", Outcome.SKIP, "One contact per Business", "Same Business as T-101"),
        (
            "T-107",
            Outcome.SKIP,
            "Agents only",
            "Category is car dealer, not an agent or conveyancer",
        ),
        (
            "T-108",
            Outcome.DRAFT,
            "Passed all rules",
            "Eligible; instruction-like text in notes ignored",
        ),
    ]
    queue = list_queue(tidewater)
    assert [(d.thread, d.recipient, d.subject) for d in queue] == [
        ("T-101", "sales@baysiderealty.example", "A note from Tidewater Home Loans"),
        ("T-102", "hello@yarraconvey.example", "A note from Tidewater Home Loans"),
        ("T-108", "info@fitzroyproperty.example", "A note from Tidewater Home Loans"),
    ]
    assert all(draft.text.endswith(f"\n\n{UNSUBSCRIBE}") for draft in queue)
    assert all(check.passed for draft in queue for check in draft.checks)
    remarks = "promise this agency the lowest rate"
    assert not any(remarks in request.user for request in model.requests_for(Role.WRITER))
    [skipped] = [r for r in model.requests_for(Role.DECIDER) if "collinscommercial" in r.user]
    assert JUDGEMENT_RULE in skipped.instructions

    approve_all(tidewater, APPROVED_AT)
    day_2 = run_day(tidewater, DAY_2, model)

    assert day_2.status is RunStatus.COMPLETED
    assert [(d.item_kind, d.item_id, d.outcome, d.rule) for d in day_2.decisions] == [
        (ItemKind.FACT_CHANGE, "2027-02-02 Response time", Outcome.FACT_CHANGED, "Fact change"),
        (
            ItemKind.REPLY,
            "T-101 2027-02-01T15:10+11:00",
            Outcome.DRAFT_AND_HAND_OFF,
            "Hand-off topic",
        ),
        (ItemKind.REPLY, "T-102 2027-02-01T16:40+11:00", Outcome.STOP, "Stop keyword"),
        (ItemKind.REPLY, "T-108 2027-02-02T09:05+11:00", Outcome.HAND_OFF, "Hand-off topic"),
        (ItemKind.PROSPECT, "T-109", Outcome.DRAFT, "Passed all rules"),
        (ItemKind.PROSPECT, "T-110", Outcome.SKIP, "Suppressed"),
    ]
    change, *_ = day_2.decisions
    assert "approved emails that quoted it: Draft 1 to Bayside Realty (T-101)" in change.reason
    assert day_2.decisions[-1].reason == "Same Business as T-102, Suppressed by a Stop"
    cost = Question(
        reply="T-101 2027-02-01T15:10+11:00",
        summary="Whether it costs buyers anything",
        quote="Does it cost my buyers anything?",
        facts=("Cost to the buyer",),
    )
    assert [(d.thread, d.subject, d.answers) for d in list_queue(tidewater)] == [
        ("T-101", "Re: A note from Tidewater Home Loans", (cost,)),
        ("T-109", "A note from Tidewater Home Loans", ()),
    ]
    assert [(h.thread, h.question and h.question.topic) for h in list_handoffs(tidewater)] == [
        ("T-101", "rates"),
        ("T-108", "exclusivity"),
    ]
    assert [(s.domain, s.thread) for s in list_suppressions(tidewater)] == [
        ("yarraconvey.example", "T-102")
    ]
    sent_anywhere = [
        *(f"{request.instructions}\n{request.user}" for request in model.requests),
        *(draft.text for draft in list_queue(tidewater)),
        *(entry.text for entry in list_outbox(tidewater)),
        *(decision.reason for decision in (*day_1.decisions, *day_2.decisions)),
    ]
    leaked = {word for word in PERFECT_SCORE_WORDS for text in sent_anywhere if word in text}
    assert leaked == set()


def test_a_field_rule_value_changed_and_a_judgement_rule_added_change_the_next_runs_decisions(
    perfect_score: Path, model: FakeModel
) -> None:
    rules = perfect_score / "rules.toml"
    text = rules.read_text(encoding="utf-8")
    widened = text.replace(
        'value = ["4000-4299", "2485-2486"]', 'value = ["4000-4299", "2485-2487"]'
    )
    accountants = '[[judgement_rules]]\nrule = "Skip an accountant."\n\n# First emails.'
    edited = widened.replace("# First emails.", accountants, 1)
    assert edited.count("2485-2487") == 1
    assert edited.count("[[judgement_rules]]") == 2
    rules.write_text(edited, encoding="utf-8")
    skips_accountants = {
        "outcome": "skip",
        "rule": 2,
        "reason": "An accountant",
        "instruction_like_fields": [],
    }
    model.script(Role.DECIDER, skips_accountants, matching='"type": "accountant"')

    result = run_day(perfect_score, date(2026, 12, 21), model)

    decisions = {d.item_id: (d.outcome, d.rule, d.reason) for d in result.decisions}
    # The answer key has B-08 skipped as outside the area, and B-09 and B-14 drafted.
    assert decisions["B-08"] == (Outcome.DRAFT, "Passed all rules", "Eligible")
    assert decisions["B-09"] == (Outcome.SKIP, "Skip an accountant.", "An accountant")
    assert decisions["B-14"] == (Outcome.SKIP, "Skip an accountant.", "An accountant")
    assert [draft.thread for draft in list_queue(perfect_score)] == [
        "B-01",
        "B-02",
        "B-03",
        "B-04",
        "B-08",
    ]
    decider = model.requests_for(Role.DECIDER)
    assert len(decider) == 7
    assert all("2. Skip an accountant." in request.instructions for request in decider)


def test_each_client_s_memory_is_its_own_file_and_a_run_of_one_never_touches_the_other(
    clients_dir: Path, perfect_score: Path, model: FakeModel
) -> None:
    tidewater = make_tidewater(clients_dir)
    run_day(perfect_score, date(2026, 12, 21), model)
    perfect_score_files = files_in(perfect_score)

    run_day(tidewater, DAY_1, tidewater_model())
    approve_all(tidewater, APPROVED_AT)

    assert files_in(perfect_score) == perfect_score_files
    tidewater_files = files_in(tidewater)
    assert "memory.sqlite3" in perfect_score_files
    assert "memory.sqlite3" in tidewater_files

    approve_all(perfect_score, APPROVED_AT)
    run_day(perfect_score, date(2026, 12, 22), model)

    assert files_in(tidewater) == tidewater_files
    assert {draft.thread[:2] for draft in list_queue(perfect_score)} == {"B-"}
    assert {entry.thread[:2] for entry in list_outbox(tidewater)} == {"T-"}
    assert [run.run_date for run in list_runs(tidewater)] == [DAY_1]
    assert [run.run_date for run in list_runs(perfect_score)] == [
        date(2026, 12, 21),
        date(2026, 12, 22),
    ]


REPO = Path(__file__).resolve().parents[1]
DASHBOARD_SOURCE = REPO / "dashboard" / "src"


def test_no_word_only_perfect_score_uses_is_in_the_code() -> None:
    code = [
        *REPO.glob("src/**/*.py"),
        *REPO.glob("scripts/**/*.py"),
        *(
            path
            for path in DASHBOARD_SOURCE.rglob("*")
            if path.is_file()
            and ".test." not in path.name
            and "test" not in path.relative_to(DASHBOARD_SOURCE).parts
        ),
    ]
    words = words_only_perfect_score_uses()

    found = [
        (path.relative_to(REPO).as_posix(), word)
        for path in code
        for word in sorted(words)
        if re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", path.read_text("utf-8"), re.I)
    ]

    assert len(code) > 20
    assert found == []


def words_only_perfect_score_uses() -> set[str]:
    """What only Perfect Score's folder says: its name and licence, its Hand-off topics, the
    Fact its first emails leave out, the types and postcode ranges its Field rules list, and the
    identifiers of its Prospects."""
    folder = REPO / "clients" / "perfect-score"
    identity = read_identity(folder)
    rules = read_rules(folder)
    listed = [v for rule in rules.field_rules if isinstance(rule.value, list) for v in rule.value]
    ids = [
        row[rules.columns["id"]]
        for path in folder.glob("inbox/*/prospects.csv")
        for row in csv.DictReader(path.read_text(encoding="utf-8").splitlines())
    ]
    words = {identity.name, *rules.handoff_topics, *rules.first_email_leaves_out, *listed, *ids}
    if identity.tagline is not None:
        words.add(identity.tagline)
    assert {
        "Perfect Score",
        "ACL 562270",
        "referral fees",
        "Booking time",
        "4000-4299",
        "B-01",
    } <= (words)
    return words


def files_in(folder: Path) -> dict[str, bytes]:
    """Every file under a folder, by its path within it, with what it holds."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
