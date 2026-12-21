"""An id too large for memory to store names nothing: a Draft, Hand-off or run id beyond the
64-bit integers SQLite stores is not found, like any other id memory does not hold, through the
API, the command line and the MCP tools, and nothing changes."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent

from outreach import Model, list_handoffs, list_outbox, list_queue, run_day
from outreach.api import Clock, create_app, get_clock, get_model
from outreach.cli import ExitCode, main
from outreach.mcp_server import create_server
from tests.fakes.model import FakeModel

DAY_1 = date(2026, 12, 21)
AT = datetime(2026, 12, 21, 16, 30, tzinfo=timezone(timedelta(hours=10)))
CLIENT = "/api/clients/perfect-score"
#: Ids SQLite cannot store: just past its largest integer, far past it, and past its smallest.
OUT_OF_RANGE = [2**63, 99999999999999999999, -(2**63) - 1]
BODY = "Hello,\n\nPerfect Score offers a free credit file review.\n\nThe Perfect Score team"


@pytest.fixture
def day_1(perfect_score: Path, model: FakeModel) -> Path:
    """Perfect Score after Day 1: six Drafts waiting, and a run in memory."""
    run_day(perfect_score, DAY_1, model)
    return perfect_score


@pytest.fixture
def api(day_1: Path, model: FakeModel) -> Iterator[TestClient]:
    """The API serving the Client after Day 1, with its clock stopped and the fake model."""
    app = create_app(day_1.parent)

    def stopped_clock() -> Clock:
        return lambda: AT

    def fake_model() -> Model:
        return model

    app.dependency_overrides[get_clock] = stopped_clock
    app.dependency_overrides[get_model] = fake_model
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("too_large", OUT_OF_RANGE)
@pytest.mark.parametrize(
    ("path", "body", "status", "detail"),
    [
        ("drafts/{id}/approve", None, 404, "there is no Draft {id}"),
        ("drafts/{id}/edit", {"body": BODY}, 404, "there is no Draft {id}"),
        ("drafts/{id}/reject", None, 404, "there is no Draft {id}"),
        ("handoffs/{id}/draft", {"guidance": "Say yes."}, 409, "There is no Hand-off {id}"),
        ("handoffs/{id}/resolve", {"note": "Called them."}, 409, "There is no Hand-off {id}"),
    ],
    ids=["approve", "edit", "reject", "draft from a hand-off", "resolve a hand-off"],
)
def test_an_action_on_an_id_too_large_to_store_is_refused_as_for_any_unknown_id(
    api: TestClient,
    day_1: Path,
    too_large: int,
    path: str,
    body: dict[str, str] | None,
    status: int,
    detail: str,
) -> None:
    queue = list_queue(day_1)

    response = api.post(f"{CLIENT}/{path.format(id=too_large)}", json=body)

    assert (response.status_code, response.json()) == (
        status,
        {"detail": detail.format(id=too_large)},
    )
    assert (list_queue(day_1), list_outbox(day_1), list_handoffs(day_1)) == (queue, [], [])


@pytest.mark.parametrize("too_large", OUT_OF_RANGE)
def test_a_run_too_large_to_store_is_not_found_on_the_api(api: TestClient, too_large: int) -> None:
    response = api.get(f"{CLIENT}/runs/{too_large}/decisions")

    assert (response.status_code, response.json()) == (
        404,
        {"detail": f"there is no run {too_large}"},
    )


@pytest.mark.parametrize("too_large", OUT_OF_RANGE)
@pytest.mark.parametrize(
    ("command", "said"),
    [
        (["approve", "{id}"], "error: there is no Draft {id}"),
        (["edit", "{id}", "--file", "{file}"], "error: there is no Draft {id}"),
        (["reject", "{id}"], "error: there is no Draft {id}"),
        (["resolve", "{id}", "--note", "Called them."], "refused: There is no Hand-off {id}"),
        (["draft", "{id}", "--guidance", "Say yes."], "refused: There is no Hand-off {id}"),
        (["decisions", "--run", "{id}"], "error: there is no run {id}"),
    ],
    ids=["approve", "edit", "reject", "resolve", "draft", "decisions"],
)
def test_a_command_naming_an_id_too_large_to_store_says_there_is_no_such_thing(
    clients_dir: Path,
    day_1: Path,
    model: FakeModel,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    too_large: int,
    command: list[str],
    said: str,
) -> None:
    body_file = tmp_path / "body.txt"
    body_file.write_text(BODY, encoding="utf-8")
    name, *rest = (part.format(id=too_large, file=body_file) for part in command)
    queue = list_queue(day_1)

    status = main(
        [name, "perfect-score", *rest, "--clients", str(clients_dir)],
        model=model,
        clock=lambda: AT,
    )

    assert status == ExitCode.ERROR
    assert capsys.readouterr().err == f"{said.format(id=too_large)}\n"
    assert (list_queue(day_1), list_outbox(day_1), list_handoffs(day_1)) == (queue, [], [])


@pytest.mark.anyio
@pytest.mark.parametrize("too_large", OUT_OF_RANGE)
@pytest.mark.parametrize(
    ("tool", "arguments", "reason"),
    [
        ("list_run_decisions", {"run_id": "{id}"}, "there is no run {id}"),
        (
            "create_hand_off",
            {"thread": "B-01", "summary": "Call them back", "run_id": "{id}"},
            "there is no run {id}",
        ),
        (
            "create_hand_off",
            {"thread": "B-01", "summary": "Call them back", "draft_id": "{id}"},
            "there is no Draft {id}",
        ),
    ],
    ids=["list_run_decisions", "create_hand_off for a run", "create_hand_off with a Draft"],
)
async def test_a_tool_naming_an_id_too_large_to_store_is_refused_with_the_reason(
    clients_dir: Path,
    day_1: Path,
    too_large: int,
    tool: str,
    arguments: dict[str, str],
    reason: str,
) -> None:
    called = {name: too_large if value == "{id}" else value for name, value in arguments.items()}

    async with Client(create_server(clients_dir)) as client:
        result = await client.call_tool(tool, {"client": "perfect-score", **called})

    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    assert content.text == f"Error executing tool {tool}: {reason.format(id=too_large)}"
    assert list_handoffs(day_1) == []
