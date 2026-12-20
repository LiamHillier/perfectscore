"""Opening a Hand-off through the core: what another agent does through the MCP server, and what
the pipeline does through it when the server is enabled. A Hand-off only asks a person to act:
opening one contacts no one, changes no Business or Draft, and writes nothing to the Outbox."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    BusinessState,
    DraftStatus,
    Guidance,
    HandOffCause,
    HandOffRequest,
    HandOffStatus,
    ItemKind,
    NotFoundError,
    RefusedError,
    approve_all,
    draft_from_handoff,
    list_handoffs,
    list_outbox,
    list_queue,
    open_handoff,
    read_thread,
    run_day,
)
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
BRISBANE = timezone(timedelta(hours=10))
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=BRISBANE)
DRAFTED_AT = datetime(2026, 12, 22, 14, 0, tzinfo=BRISBANE)
CALL_ABOUT_FEES = "Rang asking about referral fees; wants a call back this week"


def from_an_agent(thread: str, summary: str, business: str | None = None) -> HandOffRequest:
    """A Hand-off as another agent opens one: on a Thread, outside any run."""
    return HandOffRequest(
        thread=thread,
        business=business,
        cause=HandOffCause.AGENT,
        summary=summary,
        run_id=None,
        item_kind=ItemKind.THREAD,
        item_id=thread,
    )


def test_an_agent_opens_a_handoff_on_a_thread_with_a_one_line_summary(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    opened = open_handoff(perfect_score, from_an_agent("B-14", CALL_ABOUT_FEES))

    assert list_handoffs(perfect_score) == [opened]
    assert (
        opened.thread,
        opened.business,
        opened.cause,
        opened.summary,
        opened.status,
        opened.run_id,
        opened.item_kind,
        opened.item_id,
    ) == (
        "B-14",
        "GC Business Accountants",
        HandOffCause.AGENT,
        CALL_ABOUT_FEES,
        HandOffStatus.OPEN,
        None,
        ItemKind.THREAD,
        "B-14",
    )


def test_opening_a_handoff_changes_no_business_or_draft_and_writes_nothing_to_the_outbox(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    queue = list_queue(perfect_score)

    open_handoff(perfect_score, from_an_agent("B-14", CALL_ABOUT_FEES))

    assert list_queue(perfect_score) == queue
    assert read_thread(perfect_score, "B-14").business.state is BusinessState.CLAIMED
    assert list_outbox(perfect_score) == []
    assert not (perfect_score / "outbox.jsonl").exists()


def test_a_handoff_on_a_thread_no_business_has_yet_takes_the_name_it_is_given(
    perfect_score: Path,
) -> None:
    opened = open_handoff(
        perfect_score, from_an_agent("B-15", "Walked in asking about us", "Nerang Motors")
    )

    assert (opened.thread, opened.business) == ("B-15", "Nerang Motors")


def test_a_business_with_the_thread_keeps_its_own_name(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    opened = open_handoff(perfect_score, from_an_agent("B-14", CALL_ABOUT_FEES, "GC Biz"))

    assert opened.business == "GC Business Accountants"


@pytest.mark.parametrize(
    ("request_", "reason"),
    [
        (from_an_agent("B-14", "  ", "GC Business Accountants"), "A Hand-off needs a summary"),
        (
            from_an_agent("B-99", CALL_ABOUT_FEES),
            "No Business has Thread B-99 yet, so a Hand-off on it needs the Business's name",
        ),
        (
            from_an_agent("B-14", CALL_ABOUT_FEES, " "),
            "No Business has Thread B-14 yet, so a Hand-off on it needs the Business's name",
        ),
    ],
)
def test_a_handoff_with_something_missing_is_refused_and_opens_nothing(
    perfect_score: Path, request_: HandOffRequest, reason: str
) -> None:
    with pytest.raises(RefusedError) as refused:
        open_handoff(perfect_score, request_)

    assert refused.value.reason == reason
    assert list_handoffs(perfect_score) == []


@pytest.mark.parametrize(
    ("draft_id", "run_id", "error"),
    [(99, None, "there is no Draft 99"), (None, 99, "there is no run 99")],
)
def test_a_handoff_naming_a_draft_or_run_memory_does_not_hold_is_not_found(
    perfect_score: Path, draft_id: int | None, run_id: int | None, error: str
) -> None:
    agents = from_an_agent("B-15", CALL_ABOUT_FEES, "Nerang Motors")
    request = replace(agents, draft_id=draft_id, run_id=run_id)

    with pytest.raises(NotFoundError, match=error):
        open_handoff(perfect_score, request)

    assert list_handoffs(perfect_score) == []


def test_a_person_drafts_from_guidance_on_an_agents_handoff_as_on_any_other(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    opened = open_handoff(perfect_score, from_an_agent("B-14", CALL_ABOUT_FEES))
    guidance = "Offer a call on Monday morning."

    result = draft_from_handoff(perfect_score, opened.id, guidance, DRAFTED_AT, model)

    assert (result.draft.thread, result.draft.status, result.draft.guidance) == (
        "B-14",
        DraftStatus.QUEUED,
        (Guidance(handoff_id=opened.id, text=guidance),),
    )
    assert result.draft.subject.startswith("Re: ")
    [still_open] = [h for h in list_handoffs(perfect_score) if h.id == opened.id]
    assert still_open.guidance_draft == result.draft


def test_guidance_on_an_agents_handoff_on_a_thread_no_business_has_is_refused(
    perfect_score: Path, model: FakeModel
) -> None:
    opened = open_handoff(
        perfect_score, from_an_agent("tweed.example", CALL_ABOUT_FEES, "Tweed Motors")
    )

    with pytest.raises(RefusedError) as refused:
        draft_from_handoff(perfect_score, opened.id, "Offer a call", DRAFTED_AT, model)

    assert refused.value.reason == f"Hand-off {opened.id} has no Thread tweed.example to draft in"
    assert model.requests == []
    assert list_queue(perfect_score) == []
