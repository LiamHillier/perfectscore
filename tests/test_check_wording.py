"""The code checks on a Draft's wording, through a person's edit of a waiting Draft: an edit is
checked as any Draft is, and refused naming each check it fails. The cases are those of Perfect
Score's rules file: its promise wording, and its customer-details rule."""

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import CheckResult, Draft, RefusedError, edit_draft, list_queue, run_day
from tests.conftest import CLIENTS, RUNTIME_FILES, day_1_model

DAY_1 = date(2026, 12, 21)
EDITED_AT = datetime(2026, 12, 21, 16, 10, tzinfo=timezone(timedelta(hours=10)))


@pytest.fixture(scope="module")
def day_1_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Perfect Score's folder after Day 1, run once for the module."""
    folder = tmp_path_factory.mktemp("day-1") / "perfect-score"
    shutil.copytree(CLIENTS / "perfect-score", folder, ignore=RUNTIME_FILES)
    run_day(folder, DAY_1, day_1_model())
    return folder


@pytest.fixture
def b01(day_1_run: Path, tmp_path: Path) -> tuple[Path, Draft]:
    """A copy of the folder after Day 1, and B-01's waiting first email in it."""
    folder = Path(shutil.copytree(day_1_run, tmp_path / "perfect-score"))
    return folder, next(draft for draft in list_queue(folder) if draft.thread == "B-01")


def edit(waiting: tuple[Path, Draft], text: str) -> Draft:
    """Edit the Draft's body to ``text``, under a line naming the Client."""
    folder, draft = waiting
    return edit_draft(folder, draft.id, f"Perfect Score.\n\n{text}", EDITED_AT)


def refusal(waiting: tuple[Path, Draft], text: str) -> str:
    with pytest.raises(RefusedError) as refused:
        edit(waiting, text)
    return refused.value.reason


def test_every_check_runs_on_every_draft_in_a_fixed_order(b01: tuple[Path, Draft]) -> None:
    _, draft = b01

    assert [(check.name, check.passed) for check in draft.checks] == [
        ("Client's name", True),
        ("Unsubscribe line", True),
        ("Promise wording", True),
        ("Customer details", True),
        ("Reviewer", True),
    ]


def test_an_edit_that_does_not_name_the_client_is_refused(b01: tuple[Path, Draft]) -> None:
    folder, draft = b01

    with pytest.raises(RefusedError) as refused:
        edit_draft(folder, draft.id, "Hello,\n\nWe help people with credit problems.", EDITED_AT)

    assert refused.value.reason == ("Failed the Client's name check: Does not name Perfect Score")


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("We guarantee approval.", '"we guarantee"'),
        ("we  GUARANTEE\napproval.", '"we guarantee"'),
        ("They will be approved in no time.", '"will be approved"'),
        ("A 100% success rate.", '"100%"'),
        ("We guarantee they will be approved.", '"we guarantee", "will be approved"'),
    ],
)
def test_promise_wording_is_found_as_whole_words_ignoring_case_and_spacing(
    b01: tuple[Path, Draft], text: str, found: str
) -> None:
    assert refusal(b01, text) == f"Failed the Promise wording check: Uses promise wording: {found}"


@pytest.mark.parametrize(
    "text",
    [
        "We never guarantee approval, a score or a timeframe.",
        "We can't guarantee approval.",
        "Everything we guaranteed holds.",
    ],
)
def test_wording_that_only_contains_a_promise_phrase_passes(
    b01: tuple[Path, Draft], text: str
) -> None:
    assert check(edit(b01, text), "Promise wording").passed


@pytest.mark.parametrize(
    "sentence",
    [
        "Just email us your client's details and credit history.",
        "Send us their details and we will be in touch.",
        "Please forward your customer's name and phone number.",
        "Could you email me the client's full credit history?",
        "Fill in your clients' personal and credit details on the form.",
        "Please don't worry, just send us their details.",
        "Send us your client\u2019s details.",
    ],
)
def test_a_sentence_asking_for_a_customers_details_fails(
    b01: tuple[Path, Draft], sentence: str
) -> None:
    reason = refusal(b01, f"Thanks for your note. {sentence} Kind regards.")

    assert reason.startswith("Failed the Customer details check: Asks for customer details: ")
    assert sentence.replace("\u2019", "'") in reason


@pytest.mark.parametrize(
    "sentence",
    [
        "Your customer books themselves via our website or phone; you don't send us their details.",
        "There is no need to send us their details.",
        "We never ask you to share a client's details.",
        "Rather than sending their details, they book directly.",
        "Please do not email us any customer details.",
        "Send them our way for a free credit file review.",
        "We can send you more details.",
        "Give your customers our name.",
    ],
)
def test_a_sentence_saying_not_to_send_details_or_asking_for_none_passes(
    b01: tuple[Path, Draft], sentence: str
) -> None:
    result = check(edit(b01, sentence), "Customer details")

    assert (result.passed, result.reason) == (True, "Asks for no customer details")


def check(draft: Draft, name: str) -> CheckResult:
    return next(result for result in draft.checks if result.name == name)
