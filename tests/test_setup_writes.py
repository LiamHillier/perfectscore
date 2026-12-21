"""Changing a Client's setup from the dashboard: the core writes the rules file, the identity
file and the Skill from what a person saved, after checking each with the readers a run uses."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from outreach import (
    FORMATS,
    ClientFolderError,
    ClientPart,
    InboxFile,
    NewInboxFile,
    Outcome,
    RefusedError,
    SetupColumn,
    SetupIdentity,
    Skill,
    add_inbox_days,
    approve_all,
    list_run_decisions,
    read_data_files,
    read_setup,
    run_day,
    save_file_text,
    save_identity,
    save_inbox_date,
    save_rules,
    save_skill,
)
from outreach.lock import Holding, hold
from tests.conftest import CLIENTS
from tests.fakes.model import FakeModel
from tests.made_up_client import make_tidewater

COMMITTED = CLIENTS / "perfect-score"
DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
DAY_3 = date(2026, 12, 23)
#: Day 1's Drafts are approved the afternoon they are drafted, Brisbane time.
APPROVED_AT = datetime(2026, 12, 21, 14, 0, tzinfo=timezone(timedelta(hours=10)))


def save_as_read(folder: Path, file: str) -> None:
    """Save one of the Client's own files from what Setup reads of it, changing nothing: a rules,
    identity or Skill file from its form, a data file from its text."""
    setup, data = read_setup(folder), read_data_files(folder)
    match file.split("/"):
        case ["rules.toml"]:
            assert setup.rules is not None
            save_rules(folder, setup.rules)
        case ["identity.toml"]:
            assert setup.identity is not None
            save_identity(folder, setup.identity)
        case ["SKILL.md"]:
            assert setup.skill is not None
            save_skill(folder, setup.skill)
        case ["fact-sheet.csv"]:
            assert data.fact_sheet is not None
            save_file_text(folder, ClientPart.FACT_SHEET, data.fact_sheet.text)
        case ["do-not-contact.csv"]:
            assert data.do_not_contact_list is not None
            save_file_text(folder, ClientPart.DO_NOT_CONTACT_LIST, data.do_not_contact_list.text)
        case ["inbox", day, name]:
            [inbox_day] = [d for d in data.inbox_days if d.run_date.isoformat() == day]
            [kind] = [f.kind for f in FORMATS.data_files if f.name == name]
            assert isinstance(kind, InboxFile)
            save_inbox_date(folder, inbox_day.run_date, {kind: inbox_day.files[kind].text})
        case _:
            raise AssertionError(f"{file} is not one of a Client's own files")


#: Every one of Perfect Score's own files, which are written as a save writes each.
OWN_FILES = sorted(
    path.relative_to(COMMITTED).as_posix() for path in COMMITTED.rglob("*") if path.is_file()
)


@pytest.mark.parametrize("file", OWN_FILES)
def test_each_file_saved_as_setup_reads_it_is_written_back_byte_for_byte(
    perfect_score: Path, file: str
) -> None:
    save_as_read(perfect_score, file)

    assert (perfect_score / file).read_bytes() == _committed(file)


@pytest.mark.parametrize("client", ["perfect-score", "tidewater"])
def test_each_clients_rules_identity_and_skill_read_back_as_they_were_once_saved(
    client: str, clients_dir: Path, tmp_path: Path
) -> None:
    folder = clients_dir / client if client == "perfect-score" else make_tidewater(tmp_path)
    before = read_setup(folder)
    assert before.rules is not None
    assert before.identity is not None
    assert before.skill is not None

    save_rules(folder, before.rules)
    save_identity(folder, before.identity)
    save_skill(folder, before.skill)

    assert read_setup(folder) == before


# --- A save that would fail the run's reader -------------------------------------------------


@pytest.mark.parametrize(
    ("change", "cause"),
    [
        (
            {"field": "rating"},
            "field rule 'Still trading' uses field 'rating', which [columns] does not map",
        ),
        (
            {"operator": "near"},
            "field rule 'Still trading': unknown operator 'near'; the operators are: is one of, "
            "is not one of, in ranges, equals, is not empty",
        ),
        (
            {"value": ["active", "trading"]},
            "field rule 'Still trading': 'equals' needs a single value",
        ),
    ],
    ids=["unmapped field", "unknown operator", "a list for equals"],
)
def test_a_rule_the_run_would_stop_on_is_refused_with_its_message_and_changes_no_file(
    perfect_score: Path, change: dict[str, Any], cause: str
) -> None:
    rules = read_setup(perfect_score).rules
    assert rules is not None
    *others, still_trading = rules.field_rules
    broken = replace(rules, field_rules=(*others, replace(still_trading, **change)))
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_rules(perfect_score, broken)

    assert (refused.value.path, refused.value.cause) == (perfect_score / "rules.toml", cause)
    assert _files(perfect_score) == before


def test_a_column_mapping_without_a_required_field_is_refused_and_changes_no_file(
    perfect_score: Path,
) -> None:
    rules = read_setup(perfect_score).rules
    assert rules is not None
    columns = tuple(mapped for mapped in rules.columns if mapped.field != "email")
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_rules(perfect_score, replace(rules, columns=columns))

    assert refused.value.cause == "[columns] must map email"
    assert _files(perfect_score) == before


def test_a_field_mapped_twice_is_refused_as_the_run_would_refuse_the_file(
    perfect_score: Path,
) -> None:
    rules = read_setup(perfect_score).rules
    assert rules is not None
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_rules(
            perfect_score, replace(rules, columns=(*rules.columns, SetupColumn("type", "kind")))
        )

    assert refused.value.cause.startswith("not valid TOML: Cannot overwrite a value")
    assert _files(perfect_score) == before


def test_a_column_mapping_a_business_list_not_yet_run_lacks_is_refused_with_the_runs_message(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    rules = read_setup(perfect_score).rules
    assert rules is not None
    renamed = tuple(
        SetupColumn(mapped.field, "suburb_name") if mapped.field == "suburb" else mapped
        for mapped in rules.columns
    )
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_rules(perfect_score, replace(rules, columns=renamed))

    # Day 1 has been run, so its list is not checked again; Day 2's is, as its run would read it.
    assert (refused.value.path, refused.value.cause) == (
        perfect_score / "inbox" / "2026-12-22" / "prospects.csv",
        "no column 'suburb_name'",
    )
    assert _files(perfect_score) == before


def test_an_identity_with_a_blank_line_is_refused_with_the_runs_message_and_changes_no_file(
    perfect_score: Path,
) -> None:
    identity = read_setup(perfect_score).identity
    assert identity is not None
    blank = replace(identity, sign_off="  ")
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_identity(perfect_score, blank)

    assert refused.value.path == perfect_score / "identity.toml"
    assert refused.value.cause == "sign_off: String should have at least 1 character"
    assert _files(perfect_score) == before


@pytest.mark.parametrize(
    ("change", "cause"),
    [
        (
            {"name": "Outreach Skill"},
            "the frontmatter needs a name of lower-case letters, digits and hyphens",
        ),
        ({"body": "\n"}, "there is nothing after the frontmatter"),
        (
            {"description": "Two lines\nof description"},
            "the name and the description must each be one line",
        ),
    ],
    ids=["name", "blank body", "two-line description"],
)
def test_a_skill_the_writer_could_not_load_is_refused_and_changes_no_file(
    perfect_score: Path, change: dict[str, str], cause: str
) -> None:
    skill = read_setup(perfect_score).skill
    assert skill is not None
    before = _files(perfect_score)

    with pytest.raises(ClientFolderError) as refused:
        save_skill(perfect_score, replace(skill, **change))

    assert (refused.value.path, refused.value.cause) == (perfect_score / "SKILL.md", cause)
    assert _files(perfect_score) == before


def test_a_saved_identity_and_skill_are_what_the_next_run_reads(perfect_score: Path) -> None:
    save_identity(
        perfect_score,
        SetupIdentity(
            name=" Northwind Lending ",
            sender_name="Northwind Lending",
            sign_off="Regards,\nThe Northwind desk",
            unsubscribe_line="Reply 'stop' and we won't write again.",
            first_email_subject='A "quick" note',
            tagline="",
        ),
    )
    save_skill(
        perfect_score,
        Skill("northwind-outreach", "How Northwind writes: plainly.", "# Tone\n\nPlain.\n\n"),
    )

    saved = read_setup(perfect_score)
    assert saved.identity == SetupIdentity(
        name="Northwind Lending",
        sender_name="Northwind Lending",
        sign_off="Regards,\nThe Northwind desk",
        unsubscribe_line="Reply 'stop' and we won't write again.",
        first_email_subject='A "quick" note',
        tagline=None,
    )
    assert saved.skill == Skill(
        "northwind-outreach", "How Northwind writes: plainly.", "# Tone\n\nPlain."
    )
    # Unchanged: as copied from the checkout, whatever its line endings.
    assert (perfect_score / "rules.toml").read_bytes().replace(b"\r\n", b"\n") == _committed(
        "rules.toml"
    )


# --- What a save changes ----------------------------------------------------------------------


def test_a_field_rule_changed_between_runs_decides_the_next_run_and_leaves_the_earlier_one(
    perfect_score: Path, model: FakeModel
) -> None:
    day_1 = run_day(perfect_score, DAY_1, model)
    assert day_1.run_id is not None
    approve_all(perfect_score, APPROVED_AT)
    day_1_decisions = list_run_decisions(perfect_score, day_1.run_id)
    rules = read_setup(perfect_score).rules
    assert rules is not None
    area = next(rule for rule in rules.field_rules if rule.name == "Service area")
    narrower = replace(area, value=["4000-4210", "4212-4299", "2485-2486"])
    save_rules(
        perfect_score,
        replace(
            rules,
            field_rules=tuple(narrower if rule is area else rule for rule in rules.field_rules),
        ),
    )

    day_2 = run_day(perfect_score, DAY_2, model)

    b15 = next(decision for decision in day_2.decisions if decision.item_id == "B-15")
    assert (b15.outcome, b15.rule, b15.reason) == (
        Outcome.SKIP,
        "Service area",
        "Postcode 4211 is outside the area",
    )
    assert list_run_decisions(perfect_score, day_1.run_id) == day_1_decisions


def test_saving_touches_none_of_what_runs_and_approvals_wrote(
    perfect_score: Path, model: FakeModel
) -> None:
    run_day(perfect_score, DAY_1, model)
    approve_all(perfect_score, APPROVED_AT)
    run_day(perfect_score, DAY_2, model)
    setup = read_setup(perfect_score)
    assert setup.rules is not None
    assert setup.identity is not None
    assert setup.skill is not None
    written = {
        name: content
        for name, content in _files(perfect_score).items()
        if name.startswith(("memory.sqlite3", "outbox.jsonl", "alerts/", "reports/"))
    }
    assert {"memory.sqlite3", "outbox.jsonl"} <= written.keys()

    save_rules(
        perfect_score, replace(setup.rules, judgement_rules=("Skip a business that is shut.",))
    )
    save_identity(perfect_score, setup.identity)
    save_skill(perfect_score, replace(setup.skill, body="# Tone\n\nPlain."))

    assert {name: _files(perfect_score)[name] for name in written} == written
    assert not [name for name in _files(perfect_score) if name.endswith(".saving")]


# --- While the Client is held -----------------------------------------------------------------


def test_while_the_client_is_held_every_save_is_refused_and_changes_no_file(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)
    rules, identity, skill = setup.rules, setup.identity, setup.skill
    assert rules is not None
    assert identity is not None
    assert skill is not None
    fact_sheet = (perfect_score / "fact-sheet.csv").read_text(encoding="utf-8")
    replies = "thread,received_at,message\n"
    saves: list[Callable[[], None]] = [
        lambda: save_rules(perfect_score, rules),
        lambda: save_identity(perfect_score, identity),
        lambda: save_skill(perfect_score, skill),
        lambda: save_file_text(perfect_score, ClientPart.FACT_SHEET, fact_sheet),
        lambda: save_inbox_date(perfect_score, DAY_3, {InboxFile.REPLIES: replies}),
        lambda: add_inbox_days(perfect_score, [NewInboxFile(DAY_3, InboxFile.REPLIES, replies)]),
    ]
    before = _files(perfect_score)

    with hold(perfect_score, Holding.RUN) as held:
        held.run(DAY_1)
        for save in saves:
            with pytest.raises(RefusedError) as refused:
                save()
            assert refused.value.reason == (
                "The run of 2026-12-21 is still going; wait until it ends"
            )

    assert _files(perfect_score) == before
    save_rules(perfect_score, rules)


def _files(folder: Path) -> dict[str, bytes]:
    """Every file in a Client folder, by its path in it."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _committed(name: str) -> bytes:
    """A committed Client file as git keeps it, whatever the checkout's line endings."""
    return (COMMITTED / name).read_bytes().replace(b"\r\n", b"\n")


# --- A file a run would stop on, fixed as text -----------------------------------------------


def test_a_file_that_fails_is_shown_as_text_and_saved_as_text_only_once_it_passes(
    perfect_score: Path,
) -> None:
    identity_file = perfect_score / "identity.toml"
    as_supplied = identity_file.read_text(encoding="utf-8")
    broken = as_supplied.replace("sign_off", "signoff")
    identity_file.write_text(broken, encoding="utf-8")
    [problem] = read_setup(perfect_score).problems
    assert (problem.part, problem.text) == (ClientPart.IDENTITY, broken)

    with pytest.raises(ClientFolderError) as refused:
        save_file_text(perfect_score, ClientPart.IDENTITY, broken.replace("Perfect", ""))

    assert (refused.value.path, refused.value.cause) == (problem.path, problem.cause)
    assert identity_file.read_text(encoding="utf-8") == broken
    save_file_text(perfect_score, ClientPart.IDENTITY, as_supplied)
    assert read_setup(perfect_score).problems == ()
