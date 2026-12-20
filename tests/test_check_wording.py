"""The code checks on a Draft's wording, called directly: like the Field rule operators, they
are pure functions with many edge cases."""

import pytest

from outreach.checks import DraftCheck, check_draft
from outreach.domain import CheckResult

UNSUBSCRIBE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
PROMISE_WORDING = ["we guarantee", "will be approved", "100%"]


def check(text: str, name: DraftCheck) -> CheckResult:
    """One check's result on a Draft that is ``text`` with the unsubscribe line appended."""
    results = check_draft(
        f"Perfect Score.\n\n{text}\n\n{UNSUBSCRIBE}",
        client_name="Perfect Score",
        unsubscribe_line=UNSUBSCRIBE,
        promise_wording=PROMISE_WORDING,
    )
    return next(result for result in results if result.name == name)


def test_every_check_runs_on_every_draft_in_a_fixed_order() -> None:
    results = check_draft(
        f"Perfect Score.\n\n{UNSUBSCRIBE}",
        client_name="Perfect Score",
        unsubscribe_line=UNSUBSCRIBE,
        promise_wording=PROMISE_WORDING,
    )

    assert [(result.name, result.passed) for result in results] == [
        ("Client's name", True),
        ("Unsubscribe line", True),
        ("Promise wording", True),
        ("Customer details", True),
    ]


def test_a_draft_without_the_exact_unsubscribe_line_fails() -> None:
    (_, unsubscribe, *_) = check_draft(
        'Perfect Score.\n\nReply "remove me" and we will not contact you again.',
        client_name="Perfect Score",
        unsubscribe_line=UNSUBSCRIBE,
        promise_wording=PROMISE_WORDING,
    )

    assert unsubscribe == CheckResult("Unsubscribe line", False, "The unsubscribe line is missing")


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
    text: str, found: str
) -> None:
    result = check(text, DraftCheck.PROMISE_WORDING)

    assert (result.passed, result.reason) == (False, f"Uses promise wording: {found}")


@pytest.mark.parametrize(
    "text",
    [
        "We never guarantee approval, a score or a timeframe.",
        "We can't guarantee approval.",
        "Everything we guaranteed holds.",
    ],
)
def test_wording_that_only_contains_a_promise_phrase_passes(text: str) -> None:
    assert check(text, DraftCheck.PROMISE_WORDING).passed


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
def test_a_sentence_asking_for_a_customers_details_fails(sentence: str) -> None:
    result = check(f"Thanks for your note. {sentence} Kind regards.", DraftCheck.CUSTOMER_DETAILS)

    assert not result.passed
    assert result.reason.startswith("Asks for customer details: ")
    assert sentence.replace("\u2019", "'") in result.reason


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
def test_a_sentence_saying_not_to_send_details_or_asking_for_none_passes(sentence: str) -> None:
    result = check(sentence, DraftCheck.CUSTOMER_DETAILS)

    assert (result.passed, result.reason) == (True, "Asks for no customer details")
