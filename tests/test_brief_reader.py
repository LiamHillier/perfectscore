"""The Brief reader: it reads a whole Brief and proposes a new Client's rules, identity and Skill,
checked as Create checks a Client. Through the core's public interface, with the fake model, in a
temporary copy of the clients folder."""

from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import pytest

from outreach import (
    ModelError,
    NewClient,
    NewClientPart,
    NewClientProblem,
    NewClientRefusedError,
    NewClientReview,
    Setup,
    SetupIdentity,
    create_client,
    propose_setup,
    read_setup,
    review_brief,
)
from outreach.model import DataBlock, Role, Usage
from tests.fakes.model import FAKE_COST_USD, FAKE_INPUT_TOKENS, FAKE_OUTPUT_TOKENS, FakeModel
from tests.test_new_client import both_days, files_in, texts_in

REPO = Path(__file__).resolve().parents[1]
BRIEF = (REPO / "docs" / "reference" / "brief.md").read_text(encoding="utf-8")


def reading_of(setup: Setup) -> dict[str, object]:
    """The Brief reader's answer proposing ``setup``'s rules, identity and Skill."""
    assert setup.rules is not None
    assert setup.identity is not None
    assert setup.skill is not None
    return {
        "rules": asdict(setup.rules),
        "identity": setup.identity.model_dump(),
        "skill": asdict(setup.skill),
    }


def test_the_proposal_is_the_setup_the_brief_reader_read_with_what_reading_cost(
    perfect_score: Path,
) -> None:
    setup = read_setup(perfect_score)
    model = FakeModel()
    model.script(Role.BRIEF_READER, reading_of(setup))

    proposal = propose_setup(model, BRIEF)

    assert setup.identity is not None
    assert setup.skill is not None
    assert setup.rules is not None
    # The brief's review by code, with the rules, identity and Skill the Brief reader read.
    by_code = review_brief(BRIEF)
    assert proposal == NewClientReview(
        client=replace(
            by_code.client,
            identity=SetupIdentity(**setup.identity.model_dump()),
            skill=setup.skill,
            rules=setup.rules,
        ),
        unplaced=by_code.unplaced,
        notices=by_code.notices,
        problems=(),
        usage=Usage("fake-brief_reader", FAKE_INPUT_TOKENS, FAKE_OUTPUT_TOKENS, FAKE_COST_USD),
    )


def made_from(folder: str, proposal: NewClientReview) -> NewClient:
    """The new Client a proposal's review holds, as Create makes it when nothing is changed."""
    return replace(proposal.client, folder=folder)


def test_a_client_made_from_the_proposal_and_the_briefs_data_runs_as_the_hand_made_one_does(
    clients_dir: Path, perfect_score: Path
) -> None:
    model = FakeModel()
    model.script(Role.BRIEF_READER, reading_of(read_setup(perfect_score)))

    create_client(clients_dir, made_from("from-the-proposal", propose_setup(model, BRIEF)))

    made = clients_dir / "from-the-proposal"
    assert texts_in(made) == texts_in(perfect_score)
    assert both_days(made) == both_days(perfect_score)


def with_field_rule(reading: dict[str, Any], **changed: object) -> dict[str, Any]:
    """The reading with its first Field rule changed."""
    rules = reading["rules"]
    first, *rest = rules["field_rules"]
    return {**reading, "rules": {**rules, "field_rules": [{**first, **changed}, *rest]}}


def with_column(reading: dict[str, Any], field: str, column: str) -> dict[str, Any]:
    """The reading with one more field mapped."""
    rules = reading["rules"]
    mapped = [*rules["columns"], {"field": field, "column": column}]
    return {**reading, "rules": {**rules, "columns": mapped}}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        pytest.param(
            lambda reading: with_field_rule(reading, field="region"),
            NewClientProblem(
                NewClientPart.RULES,
                "field rule 'Not a competitor' uses field 'region', which [columns] does not map",
                file="rules.toml",
            ),
            id="unmapped field",
        ),
        pytest.param(
            lambda reading: with_column(reading, "region", "region"),
            NewClientProblem(
                NewClientPart.RULES, "no column 'region'", file="inbox/2026-12-21/prospects.csv"
            ),
            id="a column the business lists lack",
        ),
    ],
)
def test_an_invalid_proposal_shows_why_beside_its_part_and_create_is_refused_until_fixed(
    clients_dir: Path, perfect_score: Path, change: Any, problem: NewClientProblem
) -> None:
    reading = reading_of(read_setup(perfect_score))
    model = FakeModel()
    model.script(Role.BRIEF_READER, change(reading))
    before = files_in(clients_dir)

    proposal = propose_setup(model, BRIEF)

    assert proposal.problems[0] == problem
    assert files_in(clients_dir) == before
    with pytest.raises(NewClientRefusedError) as refused:
        create_client(clients_dir, made_from("from-the-proposal", proposal))
    assert refused.value.problems[0] == problem
    assert files_in(clients_dir) == before

    setup = read_setup(perfect_score)
    assert setup.rules is not None
    fixed = replace(proposal, client=replace(proposal.client, rules=setup.rules))
    create_client(clients_dir, made_from("from-the-proposal", fixed))
    assert (clients_dir / "from-the-proposal" / "rules.toml").is_file()


def test_the_brief_reaches_the_brief_reader_only_inside_a_data_block(perfect_score: Path) -> None:
    model = FakeModel()
    model.script(Role.BRIEF_READER, reading_of(read_setup(perfect_score)))

    propose_setup(model, BRIEF)

    [request] = model.requests
    assert request.role is Role.BRIEF_READER
    assert request.data == (DataBlock("brief", BRIEF),)
    lines = [line for line in BRIEF.splitlines() if len(line.strip()) > 12]
    assert lines
    assert [line for line in lines if line in request.instructions] == []
    assert "Perfect Score" not in request.system


def test_an_operator_outside_the_fixed_set_is_no_usable_answer(perfect_score: Path) -> None:
    reading = reading_of(read_setup(perfect_score))
    model = FakeModel()
    model.script(Role.BRIEF_READER, with_field_rule(reading, operator="is like"))

    with pytest.raises(ModelError) as error:
        propose_setup(model, BRIEF)

    assert "the brief_reader's output is invalid" in str(error.value)
    assert "operator" in str(error.value)


def test_a_brief_reader_with_no_usable_answer_is_a_model_error_and_proposes_nothing() -> None:
    model = FakeModel()
    model.fail(Role.BRIEF_READER, "the Brief reader gave no usable answer: it refused")

    with pytest.raises(ModelError) as error:
        propose_setup(model, BRIEF)

    assert str(error.value) == "the Brief reader gave no usable answer: it refused"
