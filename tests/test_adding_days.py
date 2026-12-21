"""Adding later days to a Client: a fragment in the Brief's shape is placed as a Brief is split,
a day it gives no date for takes the day after the Client's last inbox date, and the days are
added as new inbox dates, checked as a run reads them. The simulation then offers each next.
Through the core's public interface, with the fake model, on a temporary copy of the Client
folder."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    InboxFile,
    NotSaved,
    Outcome,
    PlacedFileProblem,
    RefusedError,
    add_inbox_days,
    approve_all,
    place_days,
    read_data_files,
    read_simulation,
    run_next_date,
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

    placed = place_days(perfect_score, FRAGMENT)
    add_inbox_days(perfect_score, placed.files)

    assert [(given.day, given.run_date) for given in placed.files] == [(3, DAY_3), (3, DAY_3)]
    assert (placed.not_saved, placed.problems) == ((), ())
    [day_3] = [day for day in read_data_files(perfect_score).inbox_days if day.run_date == DAY_3]
    assert {file: data.text for file, data in day_3.files.items()} == {
        given.file: given.text for given in placed.files
    }
    assert read_simulation(perfect_score).next_date == DAY_3

    ran = run_next_date(perfect_score, model)

    assert ran.run_date == DAY_3
    assert [(d.item_id, d.outcome) for d in ran.decisions if d.item_id == "B-17"] == [
        ("B-17", Outcome.DRAFT)
    ]


def test_placing_says_what_is_not_saved_and_why_a_file_cannot_be_saved_where_it_is_placed(
    perfect_score: Path,
) -> None:
    fragment = (
        "FACT SHEET\nfact,detail\nWho we are,Us.\n\n"
        "DAY 2 (22 December 2026) REPLIES\nthread,received_at,message\n"
        "B-09,2026-12-22T08:15+10:00,Hi.\n"
    )

    placed = place_days(perfect_score, fragment)

    assert [(given.file, given.run_date) for given in placed.files] == [
        (InboxFile.REPLIES, date(2026, 12, 22))
    ]
    assert placed.not_saved == (NotSaved(2, "A Fact sheet: replace it in its own section"),)
    assert placed.problems == (
        PlacedFileProblem(0, "2026-12-22 is already an inbox date: change its files in its row"),
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            lambda given: replace(given, run_date=date(2026, 12, 22)),
            "2026-12-22 is already an inbox date: change its files in its row",
        ),
        (lambda given: replace(given, run_date=None), "Give each file the date it arrives on"),
        (
            lambda given: replace(given, file=InboxFile.BUSINESS_LIST),
            "2026-12-23 has two business lists: change the date of one",
        ),
    ],
)
def test_days_that_cannot_be_added_are_refused_and_nothing_is_written(
    perfect_score: Path, change: object, reason: str
) -> None:
    business_list, replies = place_days(perfect_score, FRAGMENT).files
    assert callable(change)
    before = read_data_files(perfect_score)

    with pytest.raises(RefusedError) as refused:
        add_inbox_days(perfect_score, (business_list, change(replies)))

    assert refused.value.reason == reason
    assert read_data_files(perfect_score) == before
