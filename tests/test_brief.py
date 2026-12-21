"""Splitting a Brief: code finds each CSV block by its header row, copies it word for word (each
line trimmed), takes its kind from the header and dates each day's blocks from the Brief's own
text. No model is called. Through the core's public interface."""

from datetime import date
from pathlib import Path

import pytest

from outreach import InboxFile, UndatedFile, split_brief

REPO = Path(__file__).resolve().parents[1]
BRIEF = REPO / "docs" / "reference" / "brief.md"
PERFECT_SCORE = REPO / "clients" / "perfect-score"
DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)


def committed(path: str) -> str:
    """A committed Perfect Score file, with its line endings as the repository holds them."""
    return (PERFECT_SCORE / path).read_text(encoding="utf-8").replace("\r\n", "\n")


def test_the_brief_splits_into_the_committed_data_files_with_each_day_dated() -> None:
    split = split_brief(BRIEF.read_text(encoding="utf-8"))

    assert [(block.kind, block.day, block.run_date, block.text) for block in split.blocks] == [
        (InboxFile.BUSINESS_LIST, 1, DAY_1, committed("inbox/2026-12-21/prospects.csv")),
        (UndatedFile.FACT_SHEET, None, None, committed("fact-sheet.csv")),
        (UndatedFile.DO_NOT_CONTACT_LIST, None, None, committed("do-not-contact.csv")),
        (InboxFile.BUSINESS_LIST, 2, DAY_2, committed("inbox/2026-12-22/prospects.csv")),
        (InboxFile.FACT_CHANGES, 2, DAY_2, committed("inbox/2026-12-22/fact-changes.csv")),
        (InboxFile.REPLIES, 2, DAY_2, committed("inbox/2026-12-22/replies.csv")),
    ]
    assert split.unplaced == ()


def test_an_indented_paste_with_windows_line_endings_splits_the_same() -> None:
    brief = BRIEF.read_text(encoding="utf-8")
    pasted = "\r\n".join(f"    {line}\t" for line in brief.splitlines())

    assert split_brief(pasted) == split_brief(brief)


def test_a_day_the_brief_gives_no_date_for_has_none() -> None:
    split = split_brief(
        "Run 1 = Day 1 (run date 2027-01-05).\n"
        "\n"
        "DAY 1 NEW BUSINESSES\n"
        "id,name,kind\n"
        "X-1,Harbour Cafe,cafe\n"
        "\n"
        "DAY 2 NEW BUSINESSES\n"
        "id,name,kind\n"
        "X-2,Pier Bakery,bakery\n"
    )

    assert [(block.day, block.run_date) for block in split.blocks] == [
        (1, date(2027, 1, 5)),
        (2, None),
    ]


def test_a_date_written_out_pairs_with_its_day_too() -> None:
    split = split_brief("DAY 3 (Thursday 7 Jan 2027) NEW BUSINESSES\nid,name,kind\nX-3,Dock,cafe\n")

    assert [(block.day, block.run_date) for block in split.blocks] == [(3, date(2027, 1, 7))]


def test_a_business_list_naming_no_day_takes_the_next_and_replies_naming_none_the_last() -> None:
    split = split_brief(
        "Day 1 is 2027-01-05 and Day 2 is 2027-01-06.\n"
        "\n"
        "Businesses\n"
        "id,name,kind\n"
        "X-1,Harbour Cafe,cafe\n"
        "\n"
        "More businesses\n"
        "id,name,kind\n"
        "X-2,Pier Bakery,bakery\n"
        "\n"
        "What came back\n"
        "thread,received_at,message\n"
        "X-1,2027-01-05T10:00+10:00,Tell me more.\n"
    )

    assert [(block.kind, block.day, block.run_date) for block in split.blocks] == [
        (InboxFile.BUSINESS_LIST, 1, date(2027, 1, 5)),
        (InboxFile.BUSINESS_LIST, 2, date(2027, 1, 6)),
        (InboxFile.REPLIES, 2, date(2027, 1, 6)),
    ]
    assert [block.heading for block in split.blocks] == [
        "Businesses",
        "More businesses",
        "What came back",
    ]


def test_a_quoted_field_keeps_its_comma_and_its_line_breaks_inside_the_block() -> None:
    replies = (
        "thread,received_at,message\n"
        'X-1,2027-01-05T10:00+10:00,"Yes, please.\n'
        "\n"
        'Call me, if you can."\n'
        "X-2,2027-01-05T11:00+10:00,No thanks.\n"
    )

    split = split_brief(f"DAY 1 REPLIES\n{replies}\nThat is all.\n")

    assert [(block.kind, block.text) for block in split.blocks] == [(InboxFile.REPLIES, replies)]
    assert split.unplaced == ()


def test_an_unknown_header_is_reported_as_unplaced_and_prose_with_commas_is_not_data() -> None:
    split = split_brief(
        "- Target types: cafes, bakeries, delis.\n"
        "Due Fri 8 Jan 2027, 5 pm.\n"
        "\n"
        "Staff list\n"
        "name,phone\n"
        "Ana,0400 000 000\n"
        "\n"
        "fact,detail\n"
        "Who we are,A bakery supplier.\n"
    )

    assert [block.kind for block in split.blocks] == [UndatedFile.FACT_SHEET]
    [unplaced] = split.unplaced
    assert (unplaced.text, unplaced.line) == ("name,phone\nAna,0400 000 000\n", 5)
    assert "header" in unplaced.reason


def test_a_fragment_s_undated_days_take_the_dates_after_the_last_inbox_date() -> None:
    fragment = (
        "DAY 3 NEW BUSINESSES\n"
        "id,name,kind\n"
        "X-3,Dock Cafe,cafe\n"
        "\n"
        "DAY 3 REPLIES\n"
        "thread,received_at,message\n"
        "X-1,2027-01-06T09:00+10:00,Sounds good.\n"
        "\n"
        "DAY 4 NEW BUSINESSES\n"
        "id,name,kind\n"
        "X-4,Quay Deli,deli\n"
    )

    split = split_brief(fragment, undated_from=date(2027, 1, 7))

    assert [(block.kind, block.day, block.run_date) for block in split.blocks] == [
        (InboxFile.BUSINESS_LIST, 3, date(2027, 1, 7)),
        (InboxFile.REPLIES, 3, date(2027, 1, 7)),
        (InboxFile.BUSINESS_LIST, 4, date(2027, 1, 8)),
    ]


def test_a_heading_with_a_comma_straight_above_a_header_is_a_heading() -> None:
    split = split_brief(
        "Day 2, new businesses\nid,name,kind,email\nX-2,Pier Bakery,bakery,hi@pier.example\n"
    )

    assert [(block.kind, block.day, block.heading) for block in split.blocks] == [
        (InboxFile.BUSINESS_LIST, 2, "Day 2, new businesses")
    ]
    assert split.unplaced == ()


def test_a_header_with_ordinary_punctuation_in_a_column_name_is_a_business_list() -> None:
    business_list = (
        "id,business,email,phone (mobile),status\n"
        "X-1,Dock Cafe,hi@dock.example,0400 000 000,trading\n"
    )

    split = split_brief(f"DAY 1 NEW BUSINESSES\n{business_list}\n")

    assert [(block.kind, block.text) for block in split.blocks] == [
        (InboxFile.BUSINESS_LIST, business_list)
    ]
    assert split.unplaced == ()


@pytest.mark.parametrize("header", ["email_domain", "email_domain,added"])
def test_a_do_not_contact_list_of_one_column_or_two_is_the_do_not_contact_list(
    header: str,
) -> None:
    rows = "taken.example\ngone.example\n" if header == "email_domain" else "taken.example,\n"
    listed = f"{header}\n{rows}"

    split = split_brief(f"DO NOT CONTACT\n{listed}\nThat is all.\n")

    assert [(block.kind, block.text) for block in split.blocks] == [
        (UndatedFile.DO_NOT_CONTACT_LIST, listed)
    ]
    assert split.unplaced == ()


def test_a_one_column_do_not_contact_list_ends_at_its_code_fence() -> None:
    split = split_brief("```\nemail_domain\ntaken.example\n```\nDAY 1 NEW BUSINESSES\n")

    assert [(block.kind, block.text) for block in split.blocks] == [
        (UndatedFile.DO_NOT_CONTACT_LIST, "email_domain\ntaken.example\n")
    ]


def test_prose_with_commas_is_never_data() -> None:
    split = split_brief(
        "Skip anything in 2487, which is outside the area, and anything from a bought list.\n"
        "\n"
        "- Target types: cafes, bakeries, delis.\n"
        "- Not targets: caterers, grocers, delis.\n"
        "| P-01, P-02 | Draft | Eligible |\n"
        "| P-03, P-04 | Skip | Too far |\n"
        "\n"
        "Thanks, and good luck.\n"
    )

    assert split.blocks == ()
    assert split.unplaced == ()


def test_lines_that_look_like_csv_under_no_header_a_client_takes_are_shown_as_not_placed() -> None:
    split = split_brief(
        "DAY 1 NEW BUSINESSES\n"
        "id,business,email@work,status\n"
        "X-1,Dock Cafe,hi@dock.example,trading\n"
        "X-2,Pier Bakery,hi@pier.example,trading\n"
        "\n"
        "DAY 2 NEW BUSINESSES\n"
        "id,business,email,status\n"
        "X-3,Quay Deli,hi@quay.example,trading,closing soon\n"
    )

    assert split.blocks == ()
    assert [(text.line, text.text) for text in split.unplaced] == [
        (
            2,
            "id,business,email@work,status\n"
            "X-1,Dock Cafe,hi@dock.example,trading\n"
            "X-2,Pier Bakery,hi@pier.example,trading\n",
        ),
        (7, "id,business,email,status\nX-3,Quay Deli,hi@quay.example,trading,closing soon\n"),
    ]
    first, second = split.unplaced
    assert "header" in first.reason
    assert "5 fields" in second.reason
