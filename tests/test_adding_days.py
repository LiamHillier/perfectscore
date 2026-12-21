"""Adding later days to a Client: a fragment in the Brief's shape is split as a Brief is, a day it
gives no date for takes the day after the Client's last inbox date, and each day is saved through
the inbox write. The simulation then offers it next. Through the core's public interface, with
the fake model, on a temporary copy of the Client folder."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from outreach import (
    InboxFile,
    Outcome,
    approve_all,
    read_data_files,
    read_simulation,
    run_next_date,
    save_inbox_date,
    split_brief,
)
from tests.answer_key import answer_day_2
from tests.fakes.model import FakeModel

DAY_3 = date(2026, 12, 23)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
FRAGMENT = """\
    DAY 3 NEW BUSINESSES

    biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes
    B-17,Robina Finance,finance broker,Robina,4226,owner,hi@robina.example,website,active,

    DAY 3 REPLIES

    thread,received_at,message
    B-09,2026-12-23T08:15+10:00,Thanks. Is the review free?
"""


def test_a_pasted_third_day_with_no_date_is_saved_after_the_last_and_offered_next(
    perfect_score: Path, model: FakeModel
) -> None:
    run_next_date(perfect_score, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_next_date(perfect_score, model)
    assert read_simulation(perfect_score).next_date is None

    split = split_brief(FRAGMENT, undated_from=read_data_files(perfect_score).new_date)
    for block in split.blocks:
        assert block.run_date is not None
        save_inbox_date(perfect_score, block.run_date, {InboxFile(block.kind): block.text})

    assert [(block.day, block.run_date) for block in split.blocks] == [(3, DAY_3), (3, DAY_3)]
    [day_3] = [day for day in read_data_files(perfect_score).inbox_days if day.run_date == DAY_3]
    assert {file: data.text for file, data in day_3.files.items()} == {
        InboxFile(block.kind): block.text for block in split.blocks
    }
    assert read_simulation(perfect_score).next_date == DAY_3

    ran = run_next_date(perfect_score, model)

    assert ran.run_date == DAY_3
    assert [(d.item_id, d.outcome) for d in ran.decisions if d.item_id == "B-17"] == [
        ("B-17", Outcome.DRAFT)
    ]
