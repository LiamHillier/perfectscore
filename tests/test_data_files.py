"""Changing a Client's data files from Setup: the Fact sheet, the do-not-contact list, and an
inbox date's business list, Fact changes and replies. Each save is checked by the readers a run
uses and written to the Client's folder, and the next run reads what was saved. Through the
core's public interface, with the fake model, on a temporary copy of the Client folder."""

import shutil
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    ClientFolderError,
    DataFile,
    InboxFile,
    ItemKind,
    Outcome,
    RefusedError,
    RunStatus,
    SetupPart,
    approve_all,
    list_facts_in_force,
    read_data_files,
    read_simulation,
    run_again_without_fact_sheet,
    run_day,
    run_next_date,
    save_file_text,
    save_inbox_date,
)
from outreach.model import Role
from tests.answer_key import answer_day_2, asked, question
from tests.fakes.held import HeldModel, Running
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
DAY_3 = date(2026, 12, 23)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
IS_IT_FREE = question("Whether the review is free", "Is the review free?", ("Free review",))


def test_a_saved_fact_sheet_is_what_the_next_run_reads(
    perfect_score: Path, model: FakeModel
) -> None:
    fact_sheet = perfect_score / "fact-sheet.csv"
    saved = fact_sheet.read_text(encoding="utf-8").replace(
        "within 2 business days", "within 3 business days"
    )

    save_file_text(perfect_score, SetupPart.FACT_SHEET, saved)
    run = run_day(perfect_score, DAY_1, model)

    assert fact_sheet.read_text(encoding="utf-8") == saved
    assert run.run_id is not None
    [booking] = [
        f for f in list_facts_in_force(perfect_score, run.run_id) if f.name == "Booking time"
    ]
    assert booking.detail == "Free reviews are currently booked within 3 business days."


#: The Fact sheet with a detail holding an unquoted comma: one more field than the header.
UNQUOTED_COMMA = "fact,detail\nWho we are,A credit repair business, licensed.\n"
NO_DETAIL_COLUMN = "fact,words\nWho we are,A credit repair business.\n"


@pytest.mark.parametrize("bad", [UNQUOTED_COMMA, NO_DETAIL_COLUMN])
def test_a_fact_sheet_that_fails_changes_no_file_and_gives_the_message_a_run_stops_with(
    perfect_score: Path, model: FakeModel, bad: str
) -> None:
    before = every_file(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_file_text(perfect_score, SetupPart.FACT_SHEET, bad)

    assert every_file(perfect_score) == before
    assert the_run_stops_with(perfect_score, "fact-sheet.csv", bad, DAY_1, model) == (
        refused.value.path,
        refused.value.cause,
    )


def test_a_fact_sheet_without_a_fact_an_inbox_date_changes_is_refused_as_a_run_would_be(
    perfect_score: Path, model: FakeModel
) -> None:
    fact_sheet = perfect_score / "fact-sheet.csv"
    without_booking_time = "".join(
        line
        for line in fact_sheet.read_text(encoding="utf-8").splitlines(keepends=True)
        if not line.startswith("Booking time,")
    )
    before = every_file(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_file_text(perfect_score, SetupPart.FACT_SHEET, without_booking_time)

    assert every_file(perfect_score) == before
    assert refused.value.path == perfect_score / "inbox" / "2026-12-22" / "fact-changes.csv"
    assert the_run_stops_with(
        perfect_score, "fact-sheet.csv", without_booking_time, DAY_2, model
    ) == (refused.value.path, refused.value.cause)


# --- The do-not-contact list ------------------------------------------------------------------


def test_a_saved_do_not_contact_list_is_what_the_next_run_reads(
    perfect_score: Path, model: FakeModel
) -> None:
    saved = "email_domain,added\nredcliffecars.example,2026-10-14\ngcprestige.example,\n"

    save_file_text(perfect_score, SetupPart.DO_NOT_CONTACT_LIST, saved)
    run = run_day(perfect_score, DAY_1, model)

    assert (perfect_score / "do-not-contact.csv").read_text(encoding="utf-8") == saved
    assert [(d.outcome, d.rule) for d in run.decisions if d.item_id == "B-01"] == [
        (Outcome.SKIP, "Do-not-contact list")
    ]


def test_a_do_not_contact_list_with_no_domain_column_changes_no_file_and_gives_the_runs_message(
    perfect_score: Path, model: FakeModel
) -> None:
    bad = "domain\ngcprestige.example\n"
    before = every_file(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_file_text(perfect_score, SetupPart.DO_NOT_CONTACT_LIST, bad)

    assert every_file(perfect_score) == before
    assert the_run_stops_with(perfect_score, "do-not-contact.csv", bad, DAY_1, model) == (
        refused.value.path,
        refused.value.cause,
    )


# --- Inbox dates ------------------------------------------------------------------------------

#: Day 3, as a person adds it: a new Prospect, a Fact change and a reply on a Day 2 Thread.
DAY_3_BUSINESS_LIST = (
    "biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes\n"
    "B-17,Robina Car Finance,finance broker,Robina,4226,broker,hello@robinacarfinance.example,"
    "website,active,\n"
)
DAY_3_FACT_CHANGES = (
    "fact,new detail\nBooking time,Free reviews are currently booked within 7 business days.\n"
)
DAY_3_REPLIES = "thread,received_at,message\nB-15,2026-12-23T09:00+10:00,Is the review free?\n"


def test_a_date_added_after_the_last_is_offered_next_and_its_run_reads_its_files(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)
    model.script(Role.DECIDER, asked(IS_IT_FREE), matching="Is the review free?")

    save_inbox_date(
        perfect_score,
        DAY_3,
        {
            InboxFile.BUSINESS_LIST: DAY_3_BUSINESS_LIST,
            InboxFile.FACT_CHANGES: DAY_3_FACT_CHANGES,
            InboxFile.REPLIES: DAY_3_REPLIES,
        },
    )

    day_3 = perfect_score / "inbox" / "2026-12-23"
    assert (day_3 / "prospects.csv").read_text(encoding="utf-8") == DAY_3_BUSINESS_LIST
    assert (day_3 / "fact-changes.csv").read_text(encoding="utf-8") == DAY_3_FACT_CHANGES
    assert (day_3 / "replies.csv").read_text(encoding="utf-8") == DAY_3_REPLIES
    simulation = read_simulation(perfect_score)
    assert (simulation.dates, simulation.next_date) == ((DAY_1, DAY_2, DAY_3), DAY_3)
    run = run_next_date(perfect_score, model)
    assert run.run_date == DAY_3
    assert [(d.item_kind, d.item_id) for d in run.decisions][:2] == [
        (ItemKind.FACT_CHANGE, "2026-12-23 Booking time"),
        (ItemKind.REPLY, "B-15 2026-12-23T09:00+10:00"),
    ]
    assert "B-17" in [d.item_id for d in run.decisions]


def test_a_file_of_a_date_not_yet_run_can_be_replaced_or_removed(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    day_2 = perfect_score / "inbox" / "2026-12-22"
    business_list = (day_2 / "prospects.csv").read_bytes()

    save_inbox_date(
        perfect_score, DAY_2, {InboxFile.REPLIES: DAY_3_REPLIES, InboxFile.FACT_CHANGES: None}
    )

    assert (day_2 / "replies.csv").read_text(encoding="utf-8") == DAY_3_REPLIES
    assert not (day_2 / "fact-changes.csv").exists()
    assert (day_2 / "prospects.csv").read_bytes() == business_list


def test_a_date_left_with_none_of_its_files_is_no_longer_an_inbox_date(
    perfect_score: Path,
) -> None:
    save_inbox_date(
        perfect_score,
        DAY_2,
        {InboxFile.BUSINESS_LIST: None, InboxFile.FACT_CHANGES: None, InboxFile.REPLIES: None},
    )

    assert not (perfect_score / "inbox" / "2026-12-22").exists()
    assert read_simulation(perfect_score).dates == (DAY_1,)


def test_a_new_date_needs_at_least_one_file(perfect_score: Path) -> None:
    before = every_file(perfect_score)

    with pytest.raises(RefusedError) as refused:
        save_inbox_date(perfect_score, DAY_3, {InboxFile.REPLIES: None})

    assert refused.value.reason == (
        "Give 2026-12-23 at least one of a business list, Fact changes and replies"
    )
    assert every_file(perfect_score) == before
    assert not (perfect_score / "inbox" / "2026-12-23").exists()


#: Day 3's business list without the column the rules map the postcode to.
NO_POSTCODE = (
    "biz_id,business,type,suburb,contact_role,email,email_source,status,notes\n"
    "B-17,Robina Car Finance,finance broker,Robina,broker,hello@robinacarfinance.example,"
    "website,active,\n"
)
BAD_RECEIVED_AT = "thread,received_at,message\nB-15,yesterday morning,Is the review free?\n"
UNKNOWN_FACT = "fact,new detail\nOpening hours,We open at nine.\n"


@pytest.mark.parametrize(
    ("file", "name", "bad"),
    [
        (InboxFile.BUSINESS_LIST, "prospects.csv", NO_POSTCODE),
        (InboxFile.REPLIES, "replies.csv", BAD_RECEIVED_AT),
        (InboxFile.FACT_CHANGES, "fact-changes.csv", UNKNOWN_FACT),
    ],
)
def test_an_inbox_file_that_fails_changes_no_file_and_gives_the_message_a_run_stops_with(
    perfect_score: Path, model: FakeModel, file: InboxFile, name: str, bad: str
) -> None:
    before = every_file(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_inbox_date(
            perfect_score, DAY_3, {InboxFile.BUSINESS_LIST: DAY_3_BUSINESS_LIST, file: bad}
        )

    assert every_file(perfect_score) == before
    assert not (perfect_score / "inbox" / "2026-12-23").exists()
    assert the_run_stops_with(perfect_score, f"inbox/2026-12-23/{name}", bad, DAY_3, model) == (
        refused.value.path,
        refused.value.cause,
    )


def test_a_date_already_run_is_refused_but_a_date_whose_run_stopped_can_be_changed(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    # A replies file without its received_at column stops the run of its date.
    (perfect_score / "inbox" / "2026-12-22" / "replies.csv").write_text(
        "thread,message\nT-1,Hello\n", encoding="utf-8"
    )
    stopped = run_day(perfect_score, DAY_2, model)
    assert stopped.status is RunStatus.STOPPED
    before = every_file(perfect_score)

    with pytest.raises(RefusedError) as refused:
        save_inbox_date(perfect_score, DAY_1, {InboxFile.REPLIES: DAY_3_REPLIES})

    assert refused.value.reason == "Already run: Start over first"
    assert every_file(perfect_score) == before
    save_inbox_date(perfect_score, DAY_2, {InboxFile.REPLIES: DAY_3_REPLIES})
    assert (perfect_score / "inbox" / "2026-12-22" / "replies.csv").read_text(
        encoding="utf-8"
    ) == DAY_3_REPLIES


# --- What Setup shows of them ----------------------------------------------------------------


def test_the_data_files_are_read_with_their_text_rows_and_whether_each_date_has_been_run(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)

    files = read_data_files(perfect_score)

    fact_sheet = (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8")
    assert files.fact_sheet == DataFile(text=fact_sheet, rows=8)
    assert files.do_not_contact_list is not None
    assert files.do_not_contact_list.rows == 1
    assert [
        (day.run_date, day.already_run, {file: data.rows for file, data in day.files.items()})
        for day in files.inbox_days
    ] == [
        (DAY_1, True, {InboxFile.BUSINESS_LIST: 14}),
        (
            DAY_2,
            False,
            {InboxFile.BUSINESS_LIST: 2, InboxFile.FACT_CHANGES: 1, InboxFile.REPLIES: 5},
        ),
    ]
    replies = files.inbox_days[1].files[InboxFile.REPLIES].text
    assert replies == (perfect_score / "inbox" / "2026-12-22" / "replies.csv").read_text(
        encoding="utf-8"
    )
    assert files.new_date == DAY_3


def test_a_client_with_no_data_files_reads_as_none_and_has_no_date_to_start_from(
    perfect_score: Path,
) -> None:
    for name in ("fact-sheet.csv", "do-not-contact.csv"):
        (perfect_score / name).unlink()
    shutil.rmtree(perfect_score / "inbox")

    files = read_data_files(perfect_score)

    assert (files.fact_sheet, files.do_not_contact_list) == (None, None)
    assert (files.inbox_days, files.new_date) == ((), None)
    assert not (perfect_score / "memory.sqlite3").exists()


# --- Never while a run is going ----------------------------------------------------------------


def test_every_save_is_refused_while_a_run_of_the_client_is_going(
    perfect_score: Path, model: FakeModel
) -> None:
    held = HeldModel(model)
    going = Running(lambda: run_next_date(perfect_score, held))
    held.wait_until_asked()
    before = every_file(perfect_score)
    fact_sheet = (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8")
    saves: list[Callable[[], None]] = [
        lambda: save_file_text(perfect_score, SetupPart.FACT_SHEET, fact_sheet),
        lambda: save_file_text(
            perfect_score, SetupPart.DO_NOT_CONTACT_LIST, "email_domain\nus.example\n"
        ),
        lambda: save_inbox_date(perfect_score, DAY_3, {InboxFile.REPLIES: DAY_3_REPLIES}),
    ]
    try:
        for save in saves:
            with pytest.raises(RefusedError) as refused:
                save()
            assert (
                refused.value.reason == "The run of 2026-12-21 is still going; wait until it ends"
            )
        assert every_file(perfect_score) == before
    finally:
        held.let_go()
    assert going.result().status is RunStatus.COMPLETED


def test_no_save_touches_memory_the_outbox_file_alerts_or_reports(
    perfect_score: Path, model: FakeModel
) -> None:
    run_next_date(perfect_score, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_next_date(perfect_score, model)
    run_again_without_fact_sheet(perfect_score)
    written = written_by_runs(perfect_score)
    assert {"memory.sqlite3", "outbox.jsonl"} <= written.keys()
    assert any(name.startswith("alerts/") for name in written)
    assert any(name.startswith("reports/") for name in written)
    fact_sheet = (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8")

    saves: list[Callable[[], None]] = [
        lambda: save_file_text(
            perfect_score, SetupPart.FACT_SHEET, fact_sheet.replace("2 business", "3 business")
        ),
        lambda: save_file_text(
            perfect_score, SetupPart.DO_NOT_CONTACT_LIST, "email_domain\nus.example\n"
        ),
        lambda: save_inbox_date(perfect_score, DAY_3, {InboxFile.REPLIES: DAY_3_REPLIES}),
        lambda: save_inbox_date(perfect_score, DAY_3, {InboxFile.REPLIES: None}),
    ]
    for save in saves:
        save()
        assert written_by_runs(perfect_score) == written


def written_by_runs(client_folder: Path) -> dict[str, bytes]:
    """Memory, the Outbox file, alerts and reports, by path."""
    return {
        name: data
        for name, data in every_file(client_folder).items()
        if name.startswith(("memory.sqlite3", "outbox.jsonl", "alerts/", "reports/"))
    }


def the_run_stops_with(
    client_folder: Path, file: str, text: str, run_date: date, model: FakeModel
) -> tuple[Path, str]:
    """Write ``text`` to the Client's ``file`` by hand and run the date: the path and cause of
    the alert it stops with."""
    (client_folder / file).parent.mkdir(parents=True, exist_ok=True)
    (client_folder / file).write_text(text, encoding="utf-8")
    result = run_day(client_folder, run_date, model)
    assert result.alert is not None
    return result.alert.path, result.alert.cause


def every_file(client_folder: Path) -> dict[str, bytes]:
    """Every file in the Client folder, memory and the Outbox file included, by its path."""
    return {
        path.relative_to(client_folder).as_posix(): path.read_bytes()
        for path in sorted(client_folder.rglob("*"))
        if path.is_file()
    }
