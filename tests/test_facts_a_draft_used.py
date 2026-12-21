"""A Draft and the Facts it used. A missed earlier date run after a later one writes from the
newest Facts already in force. Through the core's public interface, with the fake model, on a
temporary copy of the Client folder."""

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    Fact,
    ItemKind,
    approve,
    list_facts_in_force,
    run_day,
)
from outreach.model import Role
from tests.answer_key import B01_REPLY, answer_day_2
from tests.fakes.model import FakeModel
from tests.threads import DAY_1, DAY_2, day_1_approved, queued

DAY_3 = date(2026, 12, 23)
APPROVED_LATER = datetime(2026, 12, 23, 9, 0, tzinfo=timezone(timedelta(hours=10)))
TWO_DAYS = "Free reviews are currently booked within 2 business days."
FIVE_DAYS = "Free reviews are currently booked within 5 business days (was 2)."


def fact_sheet_shown(model: FakeModel, matching: str) -> str:
    """The Fact sheet the Writer was shown in the one request whose data holds ``matching``."""
    [writing] = [r for r in model.requests_for(Role.WRITER) if matching in r.user]
    return {block.label: block.text for block in writing.data}["fact sheet"]


# --- A missed date run late -------------------------------------------------------------------


def test_a_missed_earlier_date_run_after_a_later_one_writes_from_the_newest_facts_in_force(
    perfect_score: Path, model: FakeModel
) -> None:
    # Day 2's Fact change arrives on Day 3 instead, and Day 3 is run before Day 2.
    day_3 = perfect_score / "inbox" / DAY_3.isoformat()
    day_3.mkdir()
    shutil.move(perfect_score / "inbox" / DAY_2.isoformat() / "fact-changes.csv", day_3)
    day_1_approved(perfect_score, model)
    run_day(perfect_score, DAY_3, model)
    answer_day_2(model)
    model.requests.clear()

    day_2 = run_day(perfect_score, DAY_2, model)

    assert day_2.run_id is not None
    assert ItemKind.FACT_CHANGE not in [d.item_kind for d in day_2.decisions]
    shown = fact_sheet_shown(model, B01_REPLY)
    assert FIVE_DAYS in shown
    assert TWO_DAYS not in shown
    in_force = list_facts_in_force(perfect_score, day_2.run_id)
    [booking_time] = [fact for fact in in_force if fact.name == "Booking time"]
    assert booking_time == Fact("Booking time", FIVE_DAYS, changed_on=DAY_3, was=TWO_DAYS)
    b01 = queued(perfect_score, "B-01")
    assert "Booking time" in b01.facts_used
    assert approve(perfect_score, b01.id, APPROVED_LATER).draft_id == b01.id
    assert run_day(perfect_score, DAY_2, model).nothing_new
    assert run_day(perfect_score, DAY_3, model).nothing_new
    assert run_day(perfect_score, DAY_1, model).nothing_new
