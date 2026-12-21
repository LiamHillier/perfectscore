"""Stops: a reply asking not to be contacted, in any wording, Suppresses its Business for good."""

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    Decision,
    DraftStatus,
    HandOffCause,
    ItemKind,
    Message,
    MessageKind,
    Outcome,
    RefusedError,
    RunResult,
    RunStatus,
    Suppression,
    approve,
    approve_all,
    list_handoffs,
    list_outbox,
    list_queue,
    list_suppressions,
    log_contact,
    read_draft,
    read_thread,
    reject,
    run_day,
)
from outreach.model import Role
from tests.answer_key import B01_REPLY
from tests.conftest import ELIGIBLE, NOT_A_STOP
from tests.fakes.model import FakeModel
from tests.threads import queued

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
#: A Stop that no keyword in Perfect Score's rules file matches.
RATHER_NOT = "We'd rather not hear from you again, thanks."
#: The Threads Day 1 drafts a first email for.
DAY_1_DRAFTED = ["B-01", "B-02", "B-03", "B-04", "B-09", "B-14"]
#: A later reply from a Business that has already stopped.
CHANGED_MIND = "We've changed our minds. Please do get in touch again."
#: The Client's own first email, quoted below a reply as Gmail quotes it: its unsubscribe line
#: holds the Stop keyword "remove me".
GMAIL_QUOTE = (
    "On Mon, 21 Dec 2026 at 16:30, Perfect Score <hello@perfectscore.example> wrote:\n"
    "> Hello,\n"
    "> I'm writing from Perfect Score, a credit repair business.\n"
    '> If you would rather not hear from us, reply "remove me" and we will not contact you '
    "again."
)


def add_reply(
    client_folder: Path, thread: str, received_at: str, message: str, day: str = "2026-12-22"
) -> None:
    """Add a reply to a day's replies file, starting the file if there is none."""
    replies = client_folder / "inbox" / day / "replies.csv"
    replies.parent.mkdir(parents=True, exist_ok=True)
    if not replies.exists():
        replies.write_text("thread,received_at,message\n", encoding="utf-8")
    quoted = message.replace('"', '""')
    # Each line ending as given, so a message of several lines is read as written here.
    with replies.open("a", encoding="utf-8", newline="\n") as file:
        file.write(f'{thread},{received_at},"{quoted}"\n')


def reply_decision(result: RunResult, thread: str) -> Decision:
    """The run's decision on the one reply that names the Thread."""
    [decision] = [
        d
        for d in result.decisions
        if d.item_kind is ItemKind.REPLY and d.item_id.startswith(f"{thread} ")
    ]
    return decision


def add_prospect(client_folder: Path, day: str, prospect: str, email: str) -> None:
    """Add an eligible Prospect with this email address to a day's Prospect list."""
    prospects = client_folder / "inbox" / day / "prospects.csv"
    prospects.parent.mkdir(parents=True, exist_ok=True)
    if not prospects.exists():
        prospects.write_text(
            "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n",
            encoding="utf-8",
        )
    with prospects.open("a", encoding="utf-8") as file:
        file.write(
            f"{prospect},Northside Finance,finance broker,Southport,4215,broker,{email},"
            "website,active,\n"
        )


def run_day_1_approve_all_then_day_2(client_folder: Path, model: FakeModel) -> RunResult:
    run_day(client_folder, DAY_1, model)
    approve_all(client_folder, APPROVED_AT)
    return run_day(client_folder, DAY_2, model)


def test_day_2s_remove_me_from_b02_is_a_stop_caught_by_the_keyword_check(
    perfect_score: Path, model: FakeModel
) -> None:
    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    b02 = reply_decision(result, "B-02")
    assert (b02.item_id, b02.subject, b02.outcome, b02.rule) == (
        "B-02 2026-12-21T15:45+10:00",
        "Northside Finance Brokers",
        Outcome.STOP,
        "Stop keyword",
    )
    assert '"remove me"' in b02.reason
    assert "Suppressed for good" in b02.reason
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED


def test_a_stop_suppresses_the_business_by_domain_recording_the_source_and_date(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)
    model.script(
        Role.DECIDER,
        {"outcome": "stop", "reason": "Asks to stop", "questions": []},
        matching=RATHER_NOT,
    )

    run_day_1_approve_all_then_day_2(perfect_score, model)

    assert list_suppressions(perfect_score) == [
        Suppression(
            domain="northsidefinance.example",
            business="Northside Finance Brokers",
            thread="B-02",
            suppressed_on=DAY_2,
            reply="B-02 2026-12-21T15:45+10:00",
            rule="Stop keyword",
            reason='Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft',
        ),
        Suppression(
            domain="surfcitypm.example",
            business="Surf City Property Management",
            thread="B-04",
            suppressed_on=DAY_2,
            reply="B-04 2026-12-22T08:10+10:00",
            rule="Stop (Decider)",
            reason="Caught by the Decider: Asks to stop; Business Suppressed for good, no Draft",
        ),
    ]


def test_a_stop_withdraws_the_businesss_queued_draft_with_a_reason(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")

    result = run_day(perfect_score, DAY_2, model)

    reason = "Northside Finance Brokers is Suppressed: it asked not to be contacted"
    withdrawn = read_draft(perfect_score, b02.id)
    assert (withdrawn.status, withdrawn.withdrawn_reason) == (DraftStatus.WITHDRAWN, reason)
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]
    withdrawal = Decision(
        item_kind=ItemKind.DRAFT,
        item_id=str(b02.id),
        subject="Northside Finance Brokers",
        outcome=Outcome.WITHDRAWN,
        rule="Withdrawn",
        reason=reason,
    )
    assert result.decisions.index(withdrawal) > result.decisions.index(
        reply_decision(result, "B-02")
    )


def test_approving_the_withdrawn_draft_of_a_suppressed_business_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")
    run_day(perfect_score, DAY_2, model)

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, b02.id, APPROVED_AT)
    result = approve_all(perfect_score, APPROVED_AT)

    assert refused.value.reason == (
        f"Draft {b02.id} is withdrawn; only a queued Draft can be approved"
    )
    assert "B-02" not in [entry.thread for entry in result.approved]
    assert "B-02" not in [entry.thread for entry in list_outbox(perfect_score)]
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED


def test_nothing_is_drafted_or_written_to_the_outbox_in_answer_to_a_stop(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    outbox = list_outbox(perfect_score)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    assert not any(
        "northsidefinance" in block.text or "Remove me" in block.text
        for request in model.requests_for(Role.WRITER)
        for block in request.data
    )
    assert "B-02" not in [draft.thread for draft in list_queue(perfect_score)]
    assert list_outbox(perfect_score) == outbox
    assert [m.kind for m in read_thread(perfect_score, "B-02").messages] == [
        MessageKind.EMAIL,
        MessageKind.REPLY,
    ]


def test_replies_come_first_so_a_prospect_at_a_business_that_stopped_that_day_is_skipped(
    perfect_score: Path, model: FakeModel
) -> None:
    add_prospect(perfect_score, "2026-12-22", "B-17", "loans@NorthsideFinance.example")

    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    kinds = [
        decision.item_kind
        for decision in result.decisions
        if decision.item_kind in (ItemKind.REPLY, ItemKind.PROSPECT)
    ]
    assert kinds == [ItemKind.REPLY] * 5 + [ItemKind.PROSPECT] * 3
    b17 = next(d for d in result.decisions if d.item_id == "B-17")
    assert (b17.outcome, b17.rule, b17.reason) == (
        Outcome.SKIP,
        "Suppressed",
        "Same Business as B-02, Suppressed by a Stop",
    )
    assert "B-17" not in [draft.thread for draft in list_queue(perfect_score)]


def test_a_prospect_at_a_suppressed_business_is_skipped_on_any_later_day(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day_1_approve_all_then_day_2(perfect_score, model)
    add_prospect(perfect_score, "2027-02-01", "C-01", "owner@northsidefinance.example")
    model.requests.clear()

    result = run_day(perfect_score, date(2027, 2, 1), model)

    [c01] = result.decisions
    assert (c01.outcome, c01.rule) == (Outcome.SKIP, "Suppressed")
    assert model.requests == []
    assert [draft.thread for draft in list_queue(perfect_score)] == ["B-15"]


def test_neither_a_later_reply_nor_removing_the_keywords_lifts_a_stop(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day_1_approve_all_then_day_2(perfect_score, model)
    suppressions = list_suppressions(perfect_score)
    rules = perfect_score / "rules.toml"
    text = rules.read_text(encoding="utf-8")
    rules.write_text(text[: text.index("[stops]")], encoding="utf-8")
    add_reply(perfect_score, "B-02", "2027-01-10T09:00+10:00", CHANGED_MIND, day="2027-01-11")
    add_prospect(perfect_score, "2027-01-11", "C-02", "info@northsidefinance.example")
    model.requests.clear()

    result = run_day(perfect_score, date(2027, 1, 11), model)

    reply, prospect = result.decisions
    assert (reply.outcome, reply.rule) == (Outcome.HAND_OFF, "Suppressed")
    assert (prospect.outcome, prospect.rule) == (Outcome.SKIP, "Suppressed")
    assert model.requests == []
    thread = read_thread(perfect_score, "B-02")
    assert thread.business.state is BusinessState.SUPPRESSED
    assert thread.messages[-1].text == CHANGED_MIND
    assert list_suppressions(perfect_score) == suppressions
    assert [draft.thread for draft in list_queue(perfect_score)] == ["B-15"]


def test_no_command_lifts_a_stop(perfect_score: Path, model: FakeModel) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")
    run_day(perfect_score, DAY_2, model)
    suppressions = list_suppressions(perfect_score)

    with pytest.raises(RefusedError, match="is withdrawn; only a queued Draft can be approved"):
        approve(perfect_score, b02.id, APPROVED_AT)
    with pytest.raises(RefusedError, match="is withdrawn; only a queued Draft can be rejected"):
        reject(perfect_score, b02.id)
    approve_all(perfect_score, APPROVED_AT)
    again = run_day(perfect_score, DAY_2, model)

    assert again.nothing_new
    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED
    assert read_draft(perfect_score, b02.id).status is DraftStatus.WITHDRAWN
    assert list_suppressions(perfect_score) == suppressions
    assert "B-02" not in [entry.thread for entry in list_outbox(perfect_score)]


# --- A Stop is in force as soon as the run knows it ------------------------------------------

#: Day 2's second Prospect, whose Decider call comes after every reply has been read.
B15 = "dp@nerangmotors.example"
#: Why approving a Draft to B-02 is refused once its Stop is saved.
B02_SUPPRESSED = "Northside Finance Brokers is Suppressed: it asked not to be contacted"
B04_SUPPRESSED = "Surf City Property Management is Suppressed: it asked not to be contacted"
B02_STOP = 'Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft'
DECIDER_STOP = {"outcome": "stop", "reason": "Asks to stop", "questions": []}


def approving(client_folder: Path, draft_id: int, attempts: list[str]) -> Callable[[], None]:
    """A person approving a Draft while the run asks a model, and what came of it."""

    def approve_now() -> None:
        try:
            approve(client_folder, draft_id, APPROVED_AT)
        except RefusedError as refused:
            attempts.append(refused.reason)
        else:
            attempts.append("approved")

    return approve_now


def the_run_dies() -> None:
    """The run's process ends mid-run, as a crash or a lost connection ends it."""
    raise RuntimeError("the run's process died")


def decided(result: RunResult, item_id: str) -> tuple[Outcome, str, str]:
    [decision] = [d for d in result.decisions if d.item_id == item_id]
    return decision.outcome, decision.rule, decision.reason


def test_a_stop_the_keywords_catch_is_saved_before_any_model_is_asked_so_approving_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")
    attempts: list[str] = []
    # B-01's reply comes before B-02's in the file: reading it is the run's first model call.
    model.script(
        Role.DECIDER,
        NOT_A_STOP,
        matching=B01_REPLY,
        doing=approving(perfect_score, b02.id, attempts),
    )
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)

    assert B01_REPLY in model.requests[0].user
    assert attempts == [B02_SUPPRESSED]
    assert "B-02" not in [entry.thread for entry in list_outbox(perfect_score)]
    # The run takes the Stop it saved as its own: its decisions are as they always were.
    assert result.status is RunStatus.COMPLETED
    assert decided(result, "B-02 2026-12-21T15:45+10:00") == (
        Outcome.STOP,
        "Stop keyword",
        B02_STOP,
    )
    assert decided(result, str(b02.id)) == (Outcome.WITHDRAWN, "Withdrawn", B02_SUPPRESSED)
    assert read_draft(perfect_score, b02.id).status is DraftStatus.WITHDRAWN
    [stop] = list_suppressions(perfect_score)
    assert (stop.thread, stop.suppressed_on, stop.rule, stop.reason) == (
        "B-02",
        DAY_2,
        "Stop keyword",
        B02_STOP,
    )


def test_a_stop_the_decider_finds_is_saved_as_soon_as_it_says_so_so_approving_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)
    model.script(Role.DECIDER, DECIDER_STOP, matching=RATHER_NOT)
    run_day(perfect_score, DAY_1, model)
    b04 = queued(perfect_score, "B-04")
    attempts: list[str] = []
    model.script(
        Role.DECIDER, ELIGIBLE, matching=B15, doing=approving(perfect_score, b04.id, attempts)
    )

    result = run_day(perfect_score, DAY_2, model)

    assert attempts == [B04_SUPPRESSED]
    assert "B-04" not in [entry.thread for entry in list_outbox(perfect_score)]
    assert result.status is RunStatus.COMPLETED
    assert decided(result, "B-04 2026-12-22T08:10+10:00") == (
        Outcome.STOP,
        "Stop (Decider)",
        "Caught by the Decider: Asks to stop; Business Suppressed for good, no Draft",
    )
    assert decided(result, str(b04.id)) == (Outcome.WITHDRAWN, "Withdrawn", B04_SUPPRESSED)
    assert [(s.thread, s.rule) for s in list_suppressions(perfect_score)] == [
        ("B-02", "Stop keyword"),
        ("B-04", "Stop (Decider)"),
    ]


def test_a_stop_is_saved_once_when_the_decider_and_then_the_keywords_both_catch_one(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)
    add_reply(perfect_score, "B-04", "2026-12-22T08:20+10:00", "Remove me.")
    model.script(Role.DECIDER, DECIDER_STOP, matching=RATHER_NOT)

    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    # The keywords caught the later one before any model was asked, so its Stop is the one saved.
    assert [d.rule for d in result.decisions if d.item_id.startswith("B-04 ")] == [
        "Stop (Decider)",
        "Stop keyword",
    ]
    [_, b04] = list_suppressions(perfect_score)
    assert (b04.reply, b04.rule) == ("B-04 2026-12-22T08:20+10:00", "Stop keyword")


def test_a_stop_saved_by_a_run_that_did_not_finish_stays_and_the_next_run_reads_it_again(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    b02 = queued(perfect_score, "B-02")
    model.script(Role.DECIDER, ELIGIBLE, matching=B15, doing=the_run_dies)

    with pytest.raises(RuntimeError):
        run_day(perfect_score, DAY_2, model)

    assert read_thread(perfect_score, "B-02").business.state is BusinessState.SUPPRESSED
    with pytest.raises(RefusedError, match=B02_SUPPRESSED):
        approve(perfect_score, b02.id, APPROVED_AT)

    model.script(Role.DECIDER, ELIGIBLE, matching=B15)
    result = run_day(perfect_score, DAY_2, model)

    assert result.status is RunStatus.COMPLETED
    assert decided(result, "B-02 2026-12-21T15:45+10:00") == (
        Outcome.STOP,
        "Stop keyword",
        B02_STOP,
    )
    assert decided(result, str(b02.id)) == (Outcome.WITHDRAWN, "Withdrawn", B02_SUPPRESSED)
    assert [(s.thread, s.suppressed_on, s.reason) for s in list_suppressions(perfect_score)] == [
        ("B-02", DAY_2, B02_STOP)
    ]
    assert [m.text for m in read_thread(perfect_score, "B-02").messages] == [
        "Remove me from your list."
    ]


def test_a_stop_the_decider_found_in_a_run_that_did_not_finish_is_read_again_asking_no_model(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)
    model.script(Role.DECIDER, DECIDER_STOP, matching=RATHER_NOT)
    model.script(Role.DECIDER, ELIGIBLE, matching=B15, doing=the_run_dies)
    with pytest.raises(RuntimeError):
        run_day_1_approve_all_then_day_2(perfect_score, model)
    model.script(Role.DECIDER, ELIGIBLE, matching=B15)
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)

    assert decided(result, "B-04 2026-12-22T08:10+10:00") == (
        Outcome.STOP,
        "Stop (Decider)",
        "Stop (Decider), saved by a run of 2026-12-22 that did not finish; Business Suppressed "
        "for good, no Draft",
    )
    assert not any(RATHER_NOT in request.user for request in model.requests)
    assert [(s.thread, s.rule) for s in list_suppressions(perfect_score)] == [
        ("B-02", "Stop keyword"),
        ("B-04", "Stop (Decider)"),
    ]
    assert read_thread(perfect_score, "B-04").messages[-1].text == RATHER_NOT


@pytest.mark.parametrize(
    ("message", "keyword"),
    [
        ("Remove me from your list.", "remove me"),
        ("PLEASE REMOVE ME", "remove me"),
        ("Please remove\n   me now", "remove me"),
        ("Unsubscribe.", "unsubscribe"),
        ("Don\u2019t contact us again", "don't contact"),
        ("unsubscribe, and remove me", "remove me"),
        ("Please remove members' details", None),
        ("I unsubscribed last week", None),
        ("Happy to chat. Can someone call me Tuesday?", None),
        (f"Yes please, we DO want to hear more.\n\n{GMAIL_QUOTE}", None),
        (f"Please remove me.\n\n{GMAIL_QUOTE}", "remove me"),
        (f"{GMAIL_QUOTE}\n\nUnsubscribe us, thanks.", "unsubscribe"),
    ],
)
def test_a_stop_keyword_matches_whole_words_ignoring_case_spacing_and_curly_apostrophes(
    perfect_score: Path, model: FakeModel, message: str, keyword: str | None
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    (perfect_score / "inbox" / "2026-12-22" / "replies.csv").unlink()
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", message)
    model.requests.clear()

    b04 = reply_decision(run_day(perfect_score, DAY_2, model), "B-04")

    asked = [block.text for r in model.requests_for(Role.DECIDER) for block in r.data]
    if keyword is None:
        assert b04.outcome is not Outcome.STOP
        assert message in asked
    else:
        assert (b04.outcome, b04.rule) == (Outcome.STOP, "Stop keyword")
        assert b04.reason.startswith(f'Matched the Stop keyword "{keyword}"')
        assert message not in asked


def test_logging_a_contact_with_a_suppressed_business_is_refused_by_the_guarantees(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day_1_approve_all_then_day_2(perfect_score, model)

    with pytest.raises(RefusedError) as refused:
        log_contact(
            perfect_score,
            "accounts@northsidefinance.example",
            "Northside Finance Brokers",
            "Rang their accounts desk",
            APPROVED_AT,
        )

    assert refused.value.reason == (
        "Northside Finance Brokers is Suppressed: it asked not to be contacted"
    )


def test_each_reply_is_processed_once(perfect_score: Path, model: FakeModel) -> None:
    run_day_1_approve_all_then_day_2(perfect_score, model)
    threads = {thread: read_thread(perfect_score, thread) for thread in DAY_1_DRAFTED}
    model.requests.clear()

    again = run_day(perfect_score, DAY_2, model)

    assert again.nothing_new
    assert model.requests == []
    assert {thread: read_thread(perfect_score, thread) for thread in DAY_1_DRAFTED} == threads

    add_reply(perfect_score, "B-03", "2026-12-22T15:00+10:00", "One more question.")
    later = run_day(perfect_score, DAY_2, model)

    assert [d.item_id for d in later.decisions] == ["B-03 2026-12-22T15:00+10:00"]
    assert [m.text for m in read_thread(perfect_score, "B-03").messages[1:]] == [
        "Can you guarantee my declined clients get approved within a month?",
        "One more question.",
    ]


def test_two_replies_on_a_thread_received_at_the_same_time_are_each_processed(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-14", "2026-12-22T11:00+10:00", "Or Wednesday works too.")

    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    b14 = [d.item_id for d in result.decisions if d.item_id.startswith("B-14 ")]
    assert b14 == ["B-14 2026-12-22T11:00+10:00", "B-14 2026-12-22T11:00+10:00 #2"]
    assert len(read_thread(perfect_score, "B-14").messages) == 3


@pytest.mark.parametrize("thread", ["B-99", "B-05"])
def test_a_reply_naming_no_thread_is_passed_to_a_person_once(
    perfect_score: Path, model: FakeModel, thread: str
) -> None:
    add_reply(perfect_score, thread, "2026-12-22T10:00+10:00", "Please stop emailing us.")
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    model.requests.clear()

    result = run_day(perfect_score, DAY_2, model)
    again = run_day(perfect_score, DAY_2, model)

    decision = reply_decision(result, thread)
    assert (decision.subject, decision.outcome, decision.rule) == (
        thread,
        Outcome.HAND_OFF,
        "Unknown Thread",
    )
    assert decision.reason == f"No Thread {thread} to match it to, so passed to a person"
    assert not any("Please stop emailing us." in request.user for request in model.requests)
    assert again.nothing_new


def test_a_model_error_on_a_reply_defers_it_alone_and_a_rerun_takes_it_up(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    model.fail(Role.DECIDER, "overloaded", matching=RATHER_NOT)
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)

    first = run_day(perfect_score, DAY_2, model)

    b04 = reply_decision(first, "B-04")
    assert first.status is RunStatus.COMPLETED_WITH_DEFERRED
    assert (b04.outcome, b04.rule, b04.reason) == (Outcome.DEFERRED, "Model error", "overloaded")
    assert reply_decision(first, "B-02").outcome is Outcome.STOP
    assert len(read_thread(perfect_score, "B-04").messages) == 1
    assert read_thread(perfect_score, "B-04").business.state is BusinessState.CONTACTED

    model.script(
        Role.DECIDER,
        {"outcome": "stop", "reason": "Asks to stop", "questions": []},
        matching=RATHER_NOT,
    )
    second = run_day(perfect_score, DAY_2, model)

    assert [d.item_id for d in second.decisions] == ["B-04 2026-12-22T08:10+10:00"]
    assert second.status is RunStatus.COMPLETED
    assert [m.text for m in read_thread(perfect_score, "B-04").messages[1:]] == [RATHER_NOT]
    assert read_thread(perfect_score, "B-04").business.state is BusinessState.SUPPRESSED


def test_a_reply_passed_to_a_person_opens_a_handoff_saying_what_caused_it(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-99", "2026-12-22T10:00+10:00", "Who is this?\nPlease explain.")
    run_day_1_approve_all_then_day_2(perfect_score, model)
    add_reply(perfect_score, "B-02", "2027-01-10T09:00+10:00", CHANGED_MIND, day="2027-01-11")

    run_day(perfect_score, date(2027, 1, 11), model)

    # Day 2's other replies ask nothing (the fake's default), so each went to a person as well.
    unknown, suppressed = [
        h for h in list_handoffs(perfect_score) if h.cause is not HandOffCause.NOTHING_ASKED
    ]
    assert (unknown.cause, unknown.thread, unknown.item_kind, unknown.item_id) == (
        HandOffCause.UNKNOWN_THREAD,
        "B-99",
        ItemKind.REPLY,
        "B-99 2026-12-22T10:00+10:00",
    )
    assert (
        unknown.summary
        == 'Reply on Thread B-99, which does not exist: "Who is this? Please explain."'
    )
    assert (suppressed.cause, suppressed.thread, suppressed.business) == (
        HandOffCause.SUPPRESSED_SENDER,
        "B-02",
        "Northside Finance Brokers",
    )
    assert suppressed.summary == (
        "Reply from a Suppressed Business: it stays Suppressed and is never answered"
    )


def test_a_replies_file_with_a_time_that_is_not_a_time_stops_the_run(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    add_reply(perfect_score, "B-01", "yesterday", "Thanks!")

    result = run_day(perfect_score, DAY_2, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert result.alert.path == perfect_score / "inbox" / "2026-12-22" / "replies.csv"
    assert "reply 6: received_at 'yesterday' is not a date and time" in result.alert.cause
    assert list_suppressions(perfect_score) == []


def test_each_reply_is_appended_to_its_thread_after_the_first_email_with_its_identifier(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-01", "2026-12-22T12:00+10:00", "Also, are you licensed?")

    run_day_1_approve_all_then_day_2(perfect_score, model)

    first_email, *replies = read_thread(perfect_score, "B-01").messages
    assert first_email.kind is MessageKind.EMAIL
    assert replies == [
        Message(
            kind=MessageKind.REPLY,
            at=datetime(2026, 12, 21, 13, 20, tzinfo=timezone(timedelta(hours=10))),
            subject=None,
            text=(
                "Interesting. What do you actually do for my customers who get declined, and "
                "how quickly can they be seen? Also, do you pay referral fees?"
            ),
            reply_id="B-01 2026-12-21T13:20+10:00",
        ),
        Message(
            kind=MessageKind.REPLY,
            at=datetime(2026, 12, 22, 12, 0, tzinfo=timezone(timedelta(hours=10))),
            subject=None,
            text="Also, are you licensed?",
            reply_id="B-01 2026-12-22T12:00+10:00",
        ),
    ]
    [b02_reply] = read_thread(perfect_score, "B-02").messages[1:]
    assert (b02_reply.kind, b02_reply.text) == (MessageKind.REPLY, "Remove me from your list.")


def test_a_reply_an_export_left_unquoted_is_read_whole_so_a_stop_after_a_comma_is_caught(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    (perfect_score / "inbox" / "2026-12-22" / "replies.csv").write_text(
        "thread,received_at,message\n"
        "B-02,2026-12-22T09:00+10:00,Thanks for reaching out, but please remove me from the list.\n"
        "B-04,2026-12-22T09:10+10:00,Hi, thanks,  we might, maybe, be interested\n",
        encoding="utf-8",
    )

    result = run_day(perfect_score, DAY_2, model)

    b02 = reply_decision(result, "B-02")
    assert (b02.outcome, b02.rule) == (Outcome.STOP, "Stop keyword")
    assert [m.text for m in read_thread(perfect_score, "B-02").messages[1:]] == [
        "Thanks for reaching out, but please remove me from the list."
    ]
    assert [m.text for m in read_thread(perfect_score, "B-04").messages[1:]] == [
        "Hi, thanks,  we might, maybe, be interested"
    ]


def test_a_keyword_stop_is_caught_in_code_and_never_reaches_the_decider(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    model.requests.clear()

    run_day(perfect_score, DAY_2, model)

    asked = [
        "\n".join(block.text for block in request.data)
        for request in model.requests_for(Role.DECIDER)
    ]
    assert not any("Remove me from your list." in data for data in asked)
    for message in [
        "do you pay referral fees?",
        "Can you guarantee my declined clients",
        "Send me a form and I'll fill in",
        "Can someone call me Tuesday?",
    ]:
        assert sum(message in data for data in asked) == 1, message


def test_the_decider_catches_a_stop_in_wording_no_keyword_matches(
    perfect_score: Path, model: FakeModel
) -> None:
    add_reply(perfect_score, "B-04", "2026-12-22T08:10+10:00", RATHER_NOT)
    model.script(
        Role.DECIDER,
        {"outcome": "stop", "reason": "Asks not to\n hear from us again", "questions": []},
        matching=RATHER_NOT,
    )

    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    [asked] = [
        request
        for request in model.requests_for(Role.DECIDER)
        if any(RATHER_NOT in block.text for block in request.data)
    ]
    assert [block.label for block in asked.data if RATHER_NOT in block.text] == ["reply"]
    assert RATHER_NOT not in asked.instructions
    b04 = reply_decision(result, "B-04")
    assert (b04.outcome, b04.rule) == (Outcome.STOP, "Stop (Decider)")
    assert b04.reason.startswith("Caught by the Decider: Asks not to hear from us again;")
    assert "Suppressed for good" in b04.reason
    assert read_thread(perfect_score, "B-04").business.state is BusinessState.SUPPRESSED


def test_a_reply_that_is_not_a_stop_and_asks_nothing_goes_to_a_person(
    perfect_score: Path, model: FakeModel
) -> None:
    result = run_day_1_approve_all_then_day_2(perfect_score, model)

    b01 = reply_decision(result, "B-01")
    assert (b01.outcome, b01.rule) == (Outcome.HAND_OFF, "Nothing asked")
    assert read_thread(perfect_score, "B-01").business.state is BusinessState.CONTACTED
    assert "B-01" not in [draft.thread for draft in list_queue(perfect_score)]
    [handoff] = [h for h in list_handoffs(perfect_score) if h.thread == "B-01"]
    assert (handoff.cause, handoff.summary) == (
        HandOffCause.NOTHING_ASKED,
        "Asks nothing to answer: Not a request to stop, and asks nothing",
    )
