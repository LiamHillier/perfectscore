"""Editing a Draft: a person changes a waiting Draft's body before approving it. The edit is
saved only if it passes the same code checks as any Draft, and the Writer's original is kept."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    MAX_BODY_LENGTH,
    DraftStatus,
    ItemKind,
    NotFoundError,
    RefusedError,
    approve,
    edit_draft,
    list_handoffs,
    read_draft,
    read_thread,
    reject,
    run_day,
)
from outreach.model import Role
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel
from tests.threads import queued

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
LATER = date(2026, 12, 28)
BRISBANE = timezone(timedelta(hours=10))
EDITED_AT = datetime(2026, 12, 21, 16, 10, tzinfo=BRISBANE)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
#: Perfect Score's unsubscribe line, word for word from its identity file.
UNSUBSCRIBE_LINE = (
    'If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)
#: A person's own wording of B-01's first email: it names the Client and promises nothing.
EDITED_BODY = (
    "Hi there,\n\n"
    "I'm writing from Perfect Score, a credit repair business holding Australian Credit "
    "Licence 562270. If a customer of yours has been declined for finance, they can book a "
    "free credit file review with one of our specialists.\n\n"
    "The Perfect Score team"
)


def outbox_file(client_folder: Path) -> list[dict[str, object]]:
    path = client_folder / "outbox.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_an_edit_that_passes_is_saved_and_approving_it_writes_the_edited_text_to_the_outbox(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    edited_text = f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"

    edited = edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)

    assert edited.text == edited_text
    assert queued(perfect_score, "B-01").text == edited_text
    entry = approve(perfect_score, b01.id, APPROVED_AT)
    assert entry.text == edited_text
    [written] = outbox_file(perfect_score)
    assert written["text"] == edited_text
    [email] = read_thread(perfect_score, "B-01").messages
    assert email.text == edited_text


def test_the_writers_original_is_kept_and_editing_again_replaces_only_the_edit(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    second_body = EDITED_BODY.replace("Hi there,", "Good morning,")
    edited_again_at = EDITED_AT + timedelta(minutes=5)

    edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)
    edit_draft(perfect_score, b01.id, second_body, edited_again_at)

    draft = queued(perfect_score, "B-01")
    assert draft.text == f"{second_body}\n\n{UNSUBSCRIBE_LINE}"
    assert draft.writer_text == b01.text
    assert draft.edited_at == edited_again_at
    assert (draft.subject, draft.recipient) == ("Introducing Perfect Score", b01.recipient)
    assert draft.facts_used == ("Who we are", "Free education", "Free review", "Your customer")


def test_the_code_checks_run_on_the_edit_and_the_reviewers_verdict_on_the_writers_text_is_kept(
    perfect_score: Path, model: FakeModel
) -> None:
    model.by_default(Role.REVIEWER, {"verdict": "pass", "reason": "Every claim is in the Facts"})
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    reviewer_calls = len(model.requests_for(Role.REVIEWER))

    edited = edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)

    assert [(check.name, check.passed, check.reason) for check in edited.checks] == [
        ("Client's name", True, "Names Perfect Score"),
        ("Unsubscribe line", True, "Has the unsubscribe line"),
        ("Promise wording", True, "Uses no promise wording"),
        ("Customer details", True, "Asks for no customer details"),
        ("Reviewer", True, "Every claim is in the Facts"),
    ]
    assert len(model.requests_for(Role.REVIEWER)) == reviewer_calls


def test_code_appends_the_unsubscribe_line_once_even_when_the_new_body_ends_with_it(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")

    edited = edit_draft(perfect_score, b01.id, f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}\n", EDITED_AT)

    assert edited.text == f"{EDITED_BODY}\n\n{UNSUBSCRIBE_LINE}"


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param(UNSUBSCRIBE_LINE, id="word for word"),
        pytest.param(UNSUBSCRIBE_LINE.removesuffix("."), id="without its full stop"),
        pytest.param(UNSUBSCRIBE_LINE.replace(".", "!"), id="with other punctuation"),
        pytest.param(
            UNSUBSCRIBE_LINE.replace(" reply", "\nreply").replace("we will", "we  will"),
            id="spaced differently",
        ),
        pytest.param(UNSUBSCRIBE_LINE.replace("If you", "if you"), id="in other case"),
        pytest.param(
            UNSUBSCRIBE_LINE.replace('"remove me"', "\u201cremove me\u201d"), id="curly quotes"
        ),
    ],
)
def test_an_unsubscribe_line_typed_into_the_body_appears_once_at_the_end(
    perfect_score: Path, model: FakeModel, typed: str
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    body = f"{EDITED_BODY}\n\n{typed}\n\nP.S. Happy to talk any time."

    edited = edit_draft(perfect_score, b01.id, body, EDITED_AT)

    assert edited.text == f"{EDITED_BODY}\n\nP.S. Happy to talk any time.\n\n{UNSUBSCRIBE_LINE}"
    [shown] = [d for d in read_thread(perfect_score, "B-01").drafts if d.draft.id == b01.id]
    assert shown.body == f"{EDITED_BODY}\n\nP.S. Happy to talk any time."


def test_an_unsubscribe_line_typed_inside_a_paragraph_leaves_the_rest_of_it(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    body = f"{EDITED_BODY} {UNSUBSCRIBE_LINE} Thanks again."

    edited = edit_draft(perfect_score, b01.id, body, EDITED_AT)

    assert edited.text == f"{EDITED_BODY} Thanks again.\n\n{UNSUBSCRIBE_LINE}"


def test_an_edit_as_long_as_a_body_can_be_is_saved(perfect_score: Path, model: FakeModel) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    body = f"{EDITED_BODY}\n\nP.S. {'More. ' * 2000}"[:MAX_BODY_LENGTH]

    edited = edit_draft(perfect_score, b01.id, body, EDITED_AT)

    assert edited.text == f"{body.rstrip()}\n\n{UNSUBSCRIBE_LINE}"


def test_an_edit_longer_than_a_body_can_be_is_refused_and_the_draft_is_unchanged(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    body = f"{EDITED_BODY}\n\nP.S. {'More. ' * 2000}"[: MAX_BODY_LENGTH + 1]

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, b01.id, body, EDITED_AT)

    assert refused.value.reason == (
        "The new body is 10,001 characters long; a Draft's body can be at most 10,000"
    )
    assert queued(perfect_score, "B-01") == b01


@pytest.mark.parametrize(
    ("body", "refusal"),
    [
        pytest.param(
            EDITED_BODY.replace("they can book", "we guarantee they can book"),
            'Failed the Promise wording check: Uses promise wording: "we guarantee"',
            id="promise wording",
        ),
        pytest.param(
            EDITED_BODY.replace("Perfect Score", "our firm"),
            "Failed the Client's name check: Does not name Perfect Score",
            id="without the Client's name",
        ),
        pytest.param(
            EDITED_BODY.replace(
                "The Perfect Score team",
                "Please send us their credit reports.\n\nThe Perfect Score team",
            ),
            'Failed the Customer details check: Asks for customer details: "Please send us '
            'their credit reports."',
            id="asking for customer details",
        ),
    ],
)
def test_an_edit_that_fails_a_code_check_is_refused_with_the_check_and_the_draft_is_unchanged(
    perfect_score: Path, model: FakeModel, body: str, refusal: str
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, b01.id, body, EDITED_AT)

    assert refused.value.reason == refusal
    assert queued(perfect_score, "B-01") == b01


def test_a_refused_edit_leaves_an_earlier_edit_as_it_was(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    edited = edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)

    with pytest.raises(RefusedError):
        edit_draft(perfect_score, b01.id, "Hello,\n\nWe promise results.", APPROVED_AT)

    assert queued(perfect_score, "B-01") == edited


def test_editing_an_approved_or_rejected_draft_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01, b02 = queued(perfect_score, "B-01"), queued(perfect_score, "B-02")
    approve(perfect_score, b01.id, APPROVED_AT)
    reject(perfect_score, b02.id)

    with pytest.raises(RefusedError) as approved:
        edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)
    with pytest.raises(RefusedError) as rejected:
        edit_draft(perfect_score, b02.id, EDITED_BODY, EDITED_AT)

    assert approved.value.reason == f"Draft {b01.id} is approved; only a queued Draft can be edited"
    assert rejected.value.reason == f"Draft {b02.id} is rejected; only a queued Draft can be edited"
    assert read_draft(perfect_score, b01.id) == replace(b01, status=DraftStatus.APPROVED)
    assert read_draft(perfect_score, b02.id) == replace(b02, status=DraftStatus.REJECTED)
    assert [entry["text"] for entry in outbox_file(perfect_score)] == [b01.text]


def test_editing_a_draft_that_failed_its_checks_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    promise = "Hello,\n\nPerfect Score will fix your credit. We guarantee it.\n\nThe team"
    model.script(
        Role.WRITER, {**FIRST_EMAIL, "body": promise}, matching="hello@northsidefinance.example"
    )
    run_day(perfect_score, DAY_1, model)
    [handoff] = list_handoffs(perfect_score)
    assert handoff.draft is not None

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, handoff.draft.id, EDITED_BODY, EDITED_AT)

    assert refused.value.reason == (
        f"Draft {handoff.draft.id} is failed; only a queued Draft can be edited"
    )
    assert read_draft(perfect_score, handoff.draft.id) == handoff.draft


def test_editing_a_withdrawn_draft_is_refused(perfect_score: Path, model: FakeModel) -> None:
    run_day(perfect_score, DAY_1, model)
    b03 = queued(perfect_score, "B-03")
    later_list = perfect_score / "inbox" / LATER.isoformat() / "prospects.csv"
    later_list.parent.mkdir(parents=True)
    later_list.write_text(
        "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
        "B-17,Coastal Home Loans,mortgage broker,Robina,4226,office,"
        "info@coastalhomeloans.example,website,ceased trading,\n",
        encoding="utf-8",
    )
    run_day(perfect_score, LATER, model)

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, b03.id, EDITED_BODY, EDITED_AT)

    assert refused.value.reason == f"Draft {b03.id} is withdrawn; only a queued Draft can be edited"
    assert read_draft(perfect_score, b03.id).text == b03.text


def test_editing_a_draft_for_a_business_suppressed_since_it_was_queued_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b01 = queued(perfect_score, "B-01")
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as file:
        file.write("gcprestige.example,2026-12-21\n")

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, b01.id, EDITED_BODY, EDITED_AT)

    assert refused.value.reason == "Gold Coast Prestige Cars is on the do-not-contact list"
    assert queued(perfect_score, "B-01") == b01


def test_the_state_of_the_draft_is_checked_before_its_new_text(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")
    reject(perfect_score, b02.id)

    with pytest.raises(RefusedError) as refused:
        edit_draft(perfect_score, b02.id, "Hello,\n\nWe promise results.", EDITED_AT)

    assert refused.value.reason == f"Draft {b02.id} is rejected; only a queued Draft can be edited"


def test_editing_a_draft_that_does_not_exist_is_not_found(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    with pytest.raises(NotFoundError, match="there is no Draft 999"):
        edit_draft(perfect_score, 999, EDITED_BODY, EDITED_AT)


def test_an_edited_draft_replaced_by_a_redraft_says_the_edits_were_not_carried_over(
    perfect_score: Path, model: FakeModel
) -> None:
    rules = perfect_score / "rules.toml"
    rules.write_text(
        rules.read_text(encoding="utf-8").replace('["Booking time"]', "[]"), encoding="utf-8"
    )

    def quoting(days: int) -> dict[str, object]:
        return {
            "body": (
                "Hello,\n\nPerfect Score offers your declined customers a free credit file "
                f"review, currently booked within {days} business days.\n\nThe Perfect Score team"
            ),
            "facts_used": ["Who we are", "Free review", "Booking time"],
        }

    model.script(Role.WRITER, quoting(2), matching="sales@gcprestige.example")
    run_day(perfect_score, DAY_1, model)
    old = queued(perfect_score, "B-01")
    edit_draft(perfect_score, old.id, EDITED_BODY, EDITED_AT)
    model.script(Role.WRITER, quoting(5), matching="sales@gcprestige.example")

    day_2 = run_day(perfect_score, DAY_2, model)

    withdrawn = read_draft(perfect_score, old.id)
    assert withdrawn.status is DraftStatus.WITHDRAWN
    assert withdrawn.withdrawn_reason == (
        "Used Booking time, which changed on 2026-12-22; redrafted from the current Facts; "
        "the edits a person made to it were not carried over"
    )
    [withdrawal] = [
        d for d in day_2.decisions if (d.item_kind, d.item_id) == (ItemKind.DRAFT, str(old.id))
    ]
    assert withdrawal.reason == withdrawn.withdrawn_reason
    new = queued(perfect_score, "B-01")
    assert "within 5 business days" in new.text
    assert (new.writer_text, new.edited_at) == (None, None)


def test_a_draft_not_edited_has_no_writers_original_apart_from_its_text(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    b01 = queued(perfect_score, "B-01")

    assert (b01.writer_text, b01.edited_at) == (None, None)
