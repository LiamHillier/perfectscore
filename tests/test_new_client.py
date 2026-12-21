"""Making a new Client: the core writes a Client folder from its rules, identity, Skill and data
files, after checking every part with the readers a run uses. Through the core's public
interface, with the fake model, in a temporary copy of the clients folder."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from outreach import (
    InboxFile,
    ListedClient,
    NewClient,
    NewClientPart,
    NewClientProblem,
    NewClientRefusedError,
    NewInboxFile,
    Operator,
    RefusedError,
    SetupFieldRule,
    SetupIdentity,
    approve_all,
    check_new_client,
    create_client,
    list_clients,
    list_handoffs,
    list_queue,
    read_setup,
    review_brief,
    run_day,
)
from outreach.lock import Holding, hold
from tests.answer_key import answer_day_2
from tests.conftest import day_1_model

REPO = Path(__file__).resolve().parents[1]
BRIEF = REPO / "docs" / "reference" / "brief.md"
DAY_1 = date(2026, 12, 21)
DAY_2 = date(2026, 12, 22)
#: Day 1's Drafts are approved the afternoon they are drafted, Brisbane time.
APPROVED_AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))


def from_the_brief(folder: str, perfect_score: Path) -> NewClient:
    """A new Client made from the brief's review, with Perfect Score's rules, identity and
    Skill."""
    review = review_brief(BRIEF.read_text(encoding="utf-8"))
    setup = read_setup(perfect_score)
    assert setup.identity is not None
    assert setup.skill is not None
    assert setup.rules is not None
    return replace(
        review.client,
        folder=folder,
        identity=SetupIdentity(**setup.identity.model_dump()),
        skill=setup.skill,
        rules=setup.rules,
    )


def both_days(folder: Path) -> list[tuple[object, ...]]:
    """What Day 1 and Day 2 decide for the Client, with Day 1's Drafts approved before Day 2,
    and the queue and Hand-offs Day 2 leaves."""
    model = day_1_model()
    day_1 = run_day(folder, DAY_1, model)
    approve_all(folder, APPROVED_AT)
    answer_day_2(model)
    day_2 = run_day(folder, DAY_2, model)
    return [
        *((d.item_kind, d.item_id, d.outcome, d.rule, d.reason) for d in day_1.decisions),
        *((d.item_kind, d.item_id, d.outcome, d.rule, d.reason) for d in day_2.decisions),
        *((draft.thread, draft.subject, draft.text) for draft in list_queue(folder)),
        *((h.thread, h.question and h.question.topic) for h in list_handoffs(folder)),
    ]


def test_a_client_made_from_the_split_brief_runs_both_days_as_the_hand_made_one_does(
    clients_dir: Path, perfect_score: Path
) -> None:
    created = create_client(clients_dir, from_the_brief("from-the-brief", perfect_score))

    assert created == ListedClient(
        client="from-the-brief", name="Perfect Score", tagline="ACL 562270", problem=None
    )
    made = clients_dir / "from-the-brief"
    assert texts_in(made) == texts_in(perfect_score)
    assert both_days(made) == both_days(perfect_score)


def texts_in(folder: Path) -> dict[str, str]:
    """Every file of a Client's own under its folder, by its path within it, with its text, line
    endings aside. Memory, which reading the setup makes, is not the Client's own file."""
    return {
        path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8").replace("\r\n", "\n")
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.name.startswith("memory.sqlite3")
    }


def test_every_part_that_fails_is_refused_with_its_cause_and_nothing_is_written(
    clients_dir: Path, perfect_score: Path
) -> None:
    good = from_the_brief("broken", perfect_score)
    unmapped = SetupFieldRule("Region", "region", Operator.EQUALS, "north", "Region is {value}")
    day_1_list, fact_sheet, *rest = good.inbox
    broken = replace(
        good,
        identity=replace(good.identity, sender_name="  "),
        rules=replace(good.rules, field_rules=(*good.rules.field_rules, unmapped)),
        fact_sheet=good.fact_sheet.replace("fact,detail", "fact,words"),
        inbox=(
            replace(day_1_list, run_date=None),
            replace(fact_sheet, text="fact,new detail\nOpening hours,Nine to five.\n"),
            *rest,
            NewInboxFile(DAY_2, InboxFile.BUSINESS_LIST, "biz_id,business\nB-99,Nobody\n"),
        ),
    )
    before = files_in(clients_dir)

    with pytest.raises(NewClientRefusedError) as refused:
        create_client(clients_dir, broken)

    assert files_in(clients_dir) == before
    assert refused.value.problems == (
        NewClientProblem(
            NewClientPart.IDENTITY,
            "sender_name: String should have at least 1 character",
            file="identity.toml",
        ),
        NewClientProblem(
            NewClientPart.RULES,
            "field rule 'Region' uses field 'region', which [columns] does not map",
            file="rules.toml",
        ),
        NewClientProblem(NewClientPart.FACT_SHEET, "no column 'detail'", file="fact-sheet.csv"),
        NewClientProblem(
            NewClientPart.INBOX, "It has no date: give the date it arrives on", inbox_file=0
        ),
        NewClientProblem(
            NewClientPart.INBOX,
            "2026-12-22 has two business lists: change the date of one",
            inbox_file=4,
        ),
    )
    assert str(refused.value) == (
        "Not created: identity.toml: sender_name: String should have at least 1 character "
        "(and 4 more)"
    )


def test_an_inbox_file_a_run_would_stop_on_is_refused_with_the_runs_cause_beside_its_part(
    clients_dir: Path, perfect_score: Path
) -> None:
    good = from_the_brief("broken", perfect_score)
    day_1_list, *rest = good.inbox
    no_email = day_1_list.text.replace(",email,", ",mail,", 1)
    broken = replace(
        good,
        inbox=(
            replace(day_1_list, text=no_email),
            *(
                replace(given, text="fact,new detail\nOpening hours,Nine to five.\n")
                if given.file is InboxFile.FACT_CHANGES
                else given
                for given in rest
            ),
        ),
    )

    with pytest.raises(NewClientRefusedError) as refused:
        create_client(clients_dir, broken)

    # A business list without a column the rules map is a problem of the rules as much as of
    # the list: it shows beside both, naming the list.
    assert refused.value.problems == (
        NewClientProblem(
            NewClientPart.RULES, "no column 'email'", file="inbox/2026-12-21/prospects.csv"
        ),
        NewClientProblem(
            NewClientPart.INBOX,
            "changes the Fact 'Opening hours', which the Fact sheet does not have",
            file="inbox/2026-12-22/fact-changes.csv",
            inbox_file=2,
        ),
        NewClientProblem(
            NewClientPart.INBOX,
            "no column 'email'",
            file="inbox/2026-12-21/prospects.csv",
            inbox_file=0,
        ),
    )


def test_checking_a_new_client_gives_what_create_would_refuse_and_writes_nothing(
    clients_dir: Path, perfect_score: Path
) -> None:
    good = from_the_brief("checked", perfect_score)
    unmapped = SetupFieldRule("Region", "region", Operator.EQUALS, "north", "Region is {value}")
    broken = replace(good, rules=replace(good.rules, field_rules=(unmapped,)))
    before = files_in(clients_dir)

    assert check_new_client(clients_dir, good) == ()
    assert check_new_client(clients_dir, broken) == (
        NewClientProblem(
            NewClientPart.RULES,
            "field rule 'Region' uses field 'region', which [columns] does not map",
            file="rules.toml",
        ),
    )
    assert check_new_client(clients_dir, replace(good, folder="perfect-score")) == (
        NewClientProblem(
            NewClientPart.FOLDER,
            "The clients folder already has perfect-score: give the new Client another name",
        ),
    )
    assert files_in(clients_dir) == before


def test_a_folder_name_the_clients_folder_has_is_refused_and_nothing_is_written(
    clients_dir: Path, perfect_score: Path
) -> None:
    taken = from_the_brief("perfect-score", perfect_score)
    before = files_in(clients_dir)

    with pytest.raises(NewClientRefusedError) as refused:
        create_client(clients_dir, taken)

    assert files_in(clients_dir) == before
    assert refused.value.problems == (
        NewClientProblem(
            NewClientPart.FOLDER,
            "The clients folder already has perfect-score: give the new Client another name",
        ),
    )


def test_while_the_new_clients_folder_is_held_create_is_refused_and_nothing_is_written(
    clients_dir: Path, perfect_score: Path
) -> None:
    new = from_the_brief("from-the-brief", perfect_score)

    with (
        hold(clients_dir / "from-the-brief", Holding.CHANGE),
        pytest.raises(RefusedError) as refused,
    ):
        create_client(clients_dir, new)

    assert refused.value.reason == (
        "Saving a change to the Client's files is still going; wait until it ends"
    )
    assert [folder.name for folder in clients_dir.iterdir() if folder.is_dir()] == ["perfect-score"]


@pytest.mark.parametrize("folder", ["", "Perfect Score", "../elsewhere", "-dash", ".hidden"])
def test_a_folder_name_that_is_not_one_is_refused(
    clients_dir: Path, perfect_score: Path, folder: str
) -> None:
    with pytest.raises(NewClientRefusedError) as refused:
        create_client(clients_dir, from_the_brief(folder, perfect_score))

    [problem] = refused.value.problems
    assert problem.part is NewClientPart.FOLDER
    assert [listed.client for listed in list_clients(clients_dir)] == ["perfect-score"]


def test_the_hidden_folder_a_client_is_made_in_is_never_listed(
    clients_dir: Path, perfect_score: Path
) -> None:
    hidden = clients_dir / ".new-client-abc"
    hidden.mkdir()
    (hidden / "identity.toml").write_bytes((perfect_score / "identity.toml").read_bytes())

    assert [listed.client for listed in list_clients(clients_dir)] == ["perfect-score"]


def files_in(folder: Path) -> dict[str, bytes]:
    """Every file under a folder, by its path within it, with what it holds."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_a_brief_with_no_do_not_contact_list_gives_an_empty_one_and_says_so() -> None:
    brief = BRIEF.read_text(encoding="utf-8")
    without = brief.replace("email_domain,added\nredcliffecars.example,2026-10-14\n", "")

    review = review_brief(without)

    assert review_brief(brief).notices == ()
    assert review.notices == ("No do-not-contact list found: the Client gets an empty one",)
    assert review.client.do_not_contact_list == "email_domain,added\n"
