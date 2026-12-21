"""The code checks on a Draft's wording, through a person's edit of a waiting Draft: an edit is
checked as any Draft is, and refused naming each check it fails. The cases are those of Perfect
Score's rules file: its promise wording, and its customer-details rule. The checks read the text
as it shows, so invisible characters and letters of another width hide no wording from them."""

import shutil
import unicodedata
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
    ("text", "found"),
    [
        pytest.param("We guar\u00adantee approval.", '"we guarantee"', id="soft hyphen"),
        pytest.param("We guar\u200bantee approval.", '"we guarantee"', id="zero-width space"),
        pytest.param("They will be ap\u200dproved.", '"will be approved"', id="joiner"),
        pytest.param("They will\u200c be approved.", '"will be approved"', id="non-joiner"),
        pytest.param("A 100\u2060% success rate.", '"100%"', id="word joiner"),
        pytest.param(
            "We \uff47\uff55\uff41\uff52\uff41\uff4e\uff54\uff45\uff45 approval.",
            '"we guarantee"',
            id="full-width letters",
        ),
        pytest.param("A 100\uff05 success rate.", '"100%"', id="full-width percent sign"),
    ],
)
def test_promise_wording_is_found_through_invisible_characters_and_letters_of_another_width(
    b01: tuple[Path, Draft], text: str, found: str
) -> None:
    assert refusal(b01, text) == f"Failed the Promise wording check: Uses promise wording: {found}"


def test_invisible_format_characters_are_removed_from_the_saved_text(
    b01: tuple[Path, Draft],
) -> None:
    edited = edit(b01, "Free re\u00adviews\u200b are booked\u2060 by phone\ufeff.")

    assert "\n\nFree reviews are booked by phone.\n\n" in edited.text
    assert [char for char in edited.text if unicodedata.category(char) == "Cf"] == []


def test_the_clients_name_is_found_through_invisible_characters(b01: tuple[Path, Draft]) -> None:
    folder, draft = b01

    edited = edit_draft(folder, draft.id, "Hello from Per\u00adfect\u200b Score.", EDITED_AT)

    assert check(edited, "Client's name").passed
    assert edited.text.startswith("Hello from Perfect Score.\n\n")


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
        "Send us your tenants' details.",
        "Send through the contact details of anyone moving out.",
        "Email us a list of tenants who are leaving.",
        "Please email over the full names and phone numbers of your declined clients.",
        "Could you share your borrowers' credit reports with us?",
        "Let us have the phone numbers of people you think could use a review.",
        "Please forward the contact details of each buyer who was declined.",
        "Upload your member list to our portal.",
        "Send us your homeowners' details.",
        "Pass on the names of any renters looking for help.",
        "Attach everyone's credit files.",
        "Send us their de\u00adtails.",
    ],
)
def test_a_sentence_asking_for_a_customers_details_fails(
    b01: tuple[Path, Draft], sentence: str
) -> None:
    reason = refusal(b01, f"Thanks for your note. {sentence} Kind regards.")

    assert reason.startswith("Failed the Customer details check: Asks for customer details: ")
    assert sentence.replace("\u2019", "'").replace("\u00ad", "") in reason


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
        "You don't need to send us your tenants' details.",
        "There is no need to send through the contact details of anyone moving out.",
        "Please don't email us a list of tenants who are leaving.",
        "Feel free to share the details of it with anyone who might benefit.",
        "We can share details of our offer for tenants.",
        "I can send you the names of a few clients we have helped.",
        "Give anyone who has been declined our phone number.",
        "Share this email with anyone moving out.",
        "Pass our details on to your tenants and buyers.",
        "People you refer remain your customer.",
    ],
)
def test_a_sentence_saying_not_to_send_details_or_asking_for_none_passes(
    b01: tuple[Path, Draft], sentence: str
) -> None:
    result = check(edit(b01, sentence), "Customer details")

    assert (result.passed, result.reason) == (True, "Asks for no customer details")


def check(draft: Draft, name: str) -> CheckResult:
    return next(result for result in draft.checks if result.name == name)
