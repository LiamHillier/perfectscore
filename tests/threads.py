"""Threads for a test to start from, built through the core's public interface as the answer key
says, and what waits on them."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import Draft, HandOff, approve_all, list_handoffs, list_queue, run_day
from tests.answer_key import answer_day_2
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
#: When a person approved Day 1's Drafts.
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))

#: What a person types on B-01's referral-fees Hand-off, which Day 2 opens.
NO_REFERRAL_FEES = "We don't pay referral fees. We keep the review free for the customer instead."


def queued(client_folder: Path, thread: str) -> Draft:
    """The one Draft waiting on a Thread: a Thread never has two."""
    [draft] = [draft for draft in list_queue(client_folder) if draft.thread == thread]
    return draft


def add_reply(client_folder: Path, day: date, thread: str, received_at: str, text: str) -> None:
    """Add a reply to a day's replies file, starting the file if there is none."""
    replies = client_folder / "inbox" / day.isoformat() / "replies.csv"
    replies.parent.mkdir(parents=True, exist_ok=True)
    if not replies.exists():
        replies.write_text("thread,received_at,message\n", encoding="utf-8")
    with replies.open("a", encoding="utf-8") as file:
        file.write(f'{thread},{received_at},"{text}"\n')


def day_1_approved(client_folder: Path, model: FakeModel) -> None:
    """Day 1 run, and every Draft it queued approved."""
    run_day(client_folder, DAY_1, model)
    approve_all(client_folder, APPROVED_AT)


def day_2_answered(client_folder: Path, model: FakeModel) -> None:
    """Day 1 approved, then Day 2 run as the answer key says, its Drafts left waiting."""
    day_1_approved(client_folder, model)
    answer_day_2(model)
    run_day(client_folder, DAY_2, model)


def referral_fees(client_folder: Path) -> HandOff:
    """B-01's Hand-off for referral fees, which Day 2 opens."""
    [handoff] = [h for h in list_handoffs(client_folder) if h.thread == "B-01"]
    return handoff
