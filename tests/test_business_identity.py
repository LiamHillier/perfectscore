"""A Business is its email domain, however a list writes the address, and a domain and its
subdomains are the same Business: the do-not-contact list, a Stop, Claimed and Contacted hold for
all of them. Each email cell is read in code into one bare address, before any model is asked."""

import csv
import io
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    Decision,
    ItemKind,
    Outcome,
    RefusedError,
    RunStatus,
    approve,
    approve_all,
    list_outbox,
    list_queue,
    list_run_decisions,
    log_contact,
    read_thread,
    run_day,
)
from outreach.model import Role
from tests.answer_key import answer_day_2
from tests.conftest import FIRST_EMAIL
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
LATER = date(2027, 1, 4)
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
HEADER = ["biz_id", "business", "type", "suburb", "postcode", "contact_role", "email"]
#: The columns after the email: its source, the status and the notes.
REST = ["website", "active", ""]


def write_list(client_folder: Path, day: date, rows: list[tuple[str, str, str]]) -> None:
    """A day's business list of eligible car dealers in Southport, one per (id, business, email
    cell), each cell written as given."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow([*HEADER, "email_source", "status", "notes"])
    for prospect, business, email in rows:
        writer.writerow(
            [prospect, business, "car dealer", "Southport", "4215", "sales", email, *REST]
        )
    path = client_folder / "inbox" / day.isoformat() / "prospects.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.getvalue(), encoding="utf-8")


def decided(client_folder: Path, day: date, model: FakeModel) -> dict[str, Decision]:
    result = run_day(client_folder, day, model)
    return {d.item_id: d for d in result.decisions if d.item_kind is ItemKind.PROSPECT}


def asked_about(model: FakeModel, text: str) -> bool:
    """Whether any model was sent a request holding the text."""
    return any(text in request.user for request in model.requests)


@pytest.mark.parametrize(
    ("cell", "recipient"),
    [
        ("Jo Smith <Jo@Bermovals.EXAMPLE>", "Jo@bermovals.example"),
        ('"Jo Smith" <jo@bermovals.example>', "jo@bermovals.example"),
        ("jo@bermovals.example.", "jo@bermovals.example"),
        ("mailto:jo@bermovals.example?subject=Hello", "jo@bermovals.example"),
        ('"jo@bermovals.example" (Jo)', "jo@bermovals.example"),
        ("jo@bermovals.example <jo@bermovals.example>", "jo@bermovals.example"),
    ],
)
def test_a_draft_is_addressed_to_the_bare_address_however_the_cell_writes_it(
    perfect_score: Path, model: FakeModel, cell: str, recipient: str
) -> None:
    write_list(perfect_score, DAY_1, [("X-1", "Bermovals", cell)])

    result = decided(perfect_score, DAY_1, model)

    assert result["X-1"].outcome is Outcome.DRAFT
    [draft] = list_queue(perfect_score)
    assert draft.recipient == recipient
    assert read_thread(perfect_score, "X-1").business.domain == "bermovals.example"


@pytest.mark.parametrize(
    "cell",
    [
        "Sales <sales@redcliffecars.example>",
        "sales@redcliffecars.example.",
        "mailto:sales@redcliffecars.example?subject=hi",
        '"sales@redcliffecars.example" (Sales)',
        "Sales@RedcliffeCars.Example",
        "sales@mail.redcliffecars.example",
    ],
)
def test_a_business_on_the_do_not_contact_list_is_skipped_however_its_address_is_written(
    perfect_score: Path, model: FakeModel, cell: str
) -> None:
    write_list(perfect_score, DAY_1, [("D-1", "Redcliffe Car Sales", cell)])

    result = decided(perfect_score, DAY_1, model)

    assert (result["D-1"].outcome, result["D-1"].rule) == (Outcome.SKIP, "Do-not-contact list")
    assert list_queue(perfect_score) == []
    assert model.requests == []


@pytest.mark.parametrize(
    "cell",
    [
        "sales@redcliffecars.example; info@okcars.example",
        "sales@okcars.example, info@okcars.example",
        "Sales <sales@okcars.example> info@tradein.example",
    ],
)
def test_a_cell_holding_two_addresses_is_refused_before_any_model_is_asked(
    perfect_score: Path, model: FakeModel, cell: str
) -> None:
    write_list(perfect_score, DAY_1, [("D-6", "OK Cars", cell)])

    result = decided(perfect_score, DAY_1, model)

    assert (result["D-6"].outcome, result["D-6"].rule, result["D-6"].reason) == (
        Outcome.SKIP,
        "More than one email address",
        f'"{cell}" holds more than one email address; which to write to is never guessed',
    )
    assert model.requests == []
    assert list_queue(perfect_score) == []


def test_a_do_not_contact_entry_written_as_an_address_or_at_domain_counts_as_its_domain(
    perfect_score: Path, model: FakeModel
) -> None:
    (perfect_score / "do-not-contact.csv").write_text(
        "email_domain,added\n"
        "Sales@GCPrestige.example,2026-12-01\n"
        "@northsidefinance.example,2026-12-01\n"
        "Coastal Home Loans <info@coastalhomeloans.example>,\n",
        encoding="utf-8",
    )

    result = decided(perfect_score, DAY_1, model)

    for prospect in ("B-01", "B-02", "B-03", "B-10"):
        assert (result[prospect].outcome, result[prospect].rule) == (
            Outcome.SKIP,
            "Do-not-contact list",
        )
    assert not asked_about(model, "gcprestige.example")


@pytest.mark.parametrize(
    ("entry", "cause"),
    [
        ("Acme Pty Ltd", '"Acme Pty Ltd" is not an email domain or address'),
        (
            '"a@acme.example; b@acme.example"',
            '"a@acme.example; b@acme.example" holds more than one email address: give each its '
            "own row",
        ),
    ],
)
def test_a_do_not_contact_entry_naming_no_one_domain_stops_the_run(
    perfect_score: Path, model: FakeModel, entry: str, cause: str
) -> None:
    (perfect_score / "do-not-contact.csv").write_text(
        f"email_domain,added\nredcliffecars.example,2026-10-14\n{entry},\n", encoding="utf-8"
    )

    result = run_day(perfect_score, DAY_1, model)

    assert result.status is RunStatus.STOPPED
    assert result.alert is not None
    assert result.alert.cause == cause
    assert model.requests == []


@pytest.mark.parametrize(
    ("listed", "email", "outcome"),
    [
        ("redcliffecars.example", "sales@mail.redcliffecars.example", Outcome.SKIP),
        ("mail.redcliffecars.example", "sales@redcliffecars.example", Outcome.SKIP),
        ("redcliffecars.example", "sales@notredcliffecars.example", Outcome.DRAFT),
        ("mail.redcliffecars.example", "sales@shop.redcliffecars.example", Outcome.DRAFT),
    ],
)
def test_the_do_not_contact_list_covers_a_domain_and_its_subdomains_by_whole_labels(
    perfect_score: Path, model: FakeModel, listed: str, email: str, outcome: Outcome
) -> None:
    (perfect_score / "do-not-contact.csv").write_text(f"email_domain\n{listed}\n", encoding="utf-8")
    write_list(perfect_score, DAY_1, [("D-3", "Redcliffe Car Sales", email)])

    result = decided(perfect_score, DAY_1, model)

    assert result["D-3"].outcome is outcome


def test_a_draft_whose_business_is_listed_at_a_subdomain_since_it_was_queued_is_not_approved(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    [b01] = [draft for draft in list_queue(perfect_score) if draft.thread == "B-01"]
    with (perfect_score / "do-not-contact.csv").open("a", encoding="utf-8") as listed:
        listed.write("finance.gcprestige.example,2026-12-21\n")

    with pytest.raises(RefusedError) as refused:
        approve(perfect_score, b01.id, APPROVED_AT)

    assert refused.value.reason == "Gold Coast Prestige Cars is on the do-not-contact list"
    assert list_outbox(perfect_score) == []


@pytest.mark.parametrize(
    ("first", "later"),
    [
        ("sales@gcprestige.example", "Finance Desk <finance@gcprestige.example>"),
        ("sales@gcprestige.example", "finance@mail.gcprestige.example"),
        ("sales@mail.gcprestige.example", "finance@gcprestige.example"),
    ],
)
def test_a_business_contacted_once_is_never_contacted_again_at_its_domain_or_a_subdomain(
    perfect_score: Path, model: FakeModel, first: str, later: str
) -> None:
    write_list(perfect_score, DAY_1, [("B-01", "Gold Coast Prestige Cars", first)])
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    write_list(perfect_score, LATER, [("C-1", "Gold Coast Prestige Cars", later)])
    model.requests.clear()

    result = decided(perfect_score, LATER, model)

    assert (result["C-1"].outcome, result["C-1"].rule, result["C-1"].reason) == (
        Outcome.SKIP,
        "One contact per Business",
        "Same Business as B-01, already Contacted",
    )
    assert model.requests == []
    assert [entry.thread for entry in list_outbox(perfect_score)] == ["B-01"]


def test_a_domain_that_only_ends_the_same_is_another_business(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    write_list(perfect_score, LATER, [("C-1", "Not GC Prestige", "sales@notgcprestige.example")])

    result = decided(perfect_score, LATER, model)

    assert result["C-1"].outcome is Outcome.DRAFT


@pytest.mark.parametrize(
    "later",
    ["Principal <principal@northsidefinance.example>", "principal@mail.northsidefinance.example"],
)
def test_a_stop_holds_for_the_whole_business_however_a_later_address_is_written(
    perfect_score: Path, model: FakeModel, later: str
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    answer_day_2(model)
    run_day(perfect_score, DAY_2, model)  # B-02 asks to be removed: a Stop
    write_list(perfect_score, LATER, [("C-9", "Northside Finance Brokers", later)])

    result = decided(perfect_score, LATER, model)
    approve_all(perfect_score, APPROVED_AT)

    assert (result["C-9"].outcome, result["C-9"].rule, result["C-9"].reason) == (
        Outcome.SKIP,
        "Suppressed",
        "Same Business as B-02, Suppressed by a Stop",
    )
    assert [e.thread for e in list_outbox(perfect_score) if "northside" in e.recipient] == ["B-02"]


def test_the_first_prospect_at_a_domain_or_its_subdomain_in_a_list_is_the_one_drafted_for(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(
        perfect_score,
        DAY_1,
        [
            ("X-1", "Coastal Home Loans", "nerang@mail.coastalhomeloans.example"),
            ("X-2", "Coastal Home Loans", "Office <info@coastalhomeloans.example>"),
        ],
    )

    result = decided(perfect_score, DAY_1, model)

    assert result["X-1"].outcome is Outcome.DRAFT
    assert (result["X-2"].outcome, result["X-2"].reason) == (Outcome.SKIP, "Same Business as X-1")


def test_a_business_contacted_at_its_domain_during_the_run_defers_a_draft_to_a_subdomain(
    perfect_score: Path, model: FakeModel
) -> None:
    write_list(
        perfect_score, DAY_1, [("B-01", "Gold Coast Prestige Cars", "sales@mail.gc.example")]
    )
    model.script(
        Role.WRITER,
        FIRST_EMAIL,
        matching="sales@mail.gc.example",
        doing=lambda: log_contact(
            perfect_score, "gc.example", "Gold Coast Prestige Cars", "Phoned", APPROVED_AT
        ),
    )

    result = decided(perfect_score, DAY_1, model)

    assert (result["B-01"].outcome, result["B-01"].rule) == (Outcome.DEFERRED, "Thread changed")
    assert list_queue(perfect_score) == []


def test_a_prospect_at_a_subdomain_is_shown_in_the_thread_of_its_business(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    write_list(perfect_score, LATER, [("C-1", "GC Prestige Finance", "f@mail.gcprestige.example")])

    result = run_day(perfect_score, LATER, model)

    assert [p.decision.item_id for p in read_thread(perfect_score, "B-01").prospects] == [
        "B-01",
        "C-1",
    ]
    assert result.run_id is not None
    [row] = [
        row
        for row in list_run_decisions(perfect_score, result.run_id)
        if row.decision.item_id == "C-1"
    ]
    assert row.thread == "B-01"
