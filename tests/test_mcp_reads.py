"""The MCP server's read tools: another Claude agent reads what the dashboard shows of a Client,
the Threads, the Approval queue, the open Hand-offs, the Outbox and the runs, each as the core
reads it. Reading changes nothing, and each tool says so."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from pydantic import TypeAdapter

from outreach import (
    Draft,
    HandOff,
    ListedClient,
    OutboxEntry,
    RoleUsage,
    Run,
    RunDecision,
    Thread,
    ThreadSummary,
    list_clients,
    list_handoffs,
    list_outbox,
    list_queue,
    list_run_decisions,
    list_runs,
    list_threads,
    read_thread,
    usage_outside_runs,
)
from outreach.mcp_server import create_server
from tests.fakes.model import FakeModel
from tests.threads import day_2_answered

CLIENT = "perfect-score"
RECORDING = {"log_contact", "create_hand_off"}


def dumped(value: object, kind: Any) -> Any:
    """``value`` as JSON reads it: what an agent receives as a tool's structured content."""
    return TypeAdapter(kind).dump_python(value, mode="json")


#: Each read tool, the arguments it is called with, and what the core reads for the same
#: question, as the tool answers it.
READS: list[tuple[str, dict[str, Any], Callable[[Path], Any]]] = [
    (
        "list_clients",
        {},
        lambda folder: {"clients": dumped(list_clients(folder.parent), list[ListedClient])},
    ),
    (
        "list_threads",
        {"client": CLIENT},
        lambda folder: {"threads": dumped(list_threads(folder), list[ThreadSummary])},
    ),
    (
        "read_thread",
        {"client": CLIENT, "thread": "B-01"},
        lambda folder: dumped(read_thread(folder, "B-01"), Thread),
    ),
    (
        "list_approval_queue",
        {"client": CLIENT},
        lambda folder: {"drafts": dumped(list_queue(folder), list[Draft])},
    ),
    (
        "list_hand_offs",
        {"client": CLIENT},
        lambda folder: {"hand_offs": dumped(list_handoffs(folder), list[HandOff])},
    ),
    (
        "list_outbox",
        {"client": CLIENT},
        lambda folder: {"emails": dumped(list_outbox(folder), list[OutboxEntry])},
    ),
    (
        "list_runs",
        {"client": CLIENT},
        lambda folder: {
            "runs": dumped(list_runs(folder), list[Run]),
            "outside_runs": dumped(usage_outside_runs(folder), tuple[RoleUsage, ...]),
        },
    ),
    (
        "list_run_decisions",
        {"client": CLIENT, "run_id": 2},
        lambda folder: {"decisions": dumped(list_run_decisions(folder, 2), list[RunDecision])},
    ),
]


#: Every tool the server offers, by name, sorted.
TOOLS = sorted([*RECORDING, *(name for name, _, _ in READS)])


def text(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


@pytest.mark.anyio
@pytest.mark.parametrize(("tool", "arguments", "read"), READS, ids=[read[0] for read in READS])
async def test_each_read_tool_answers_what_the_core_reads(
    clients_dir: Path,
    perfect_score: Path,
    model: FakeModel,
    tool: str,
    arguments: dict[str, Any],
    read: Callable[[Path], Any],
) -> None:
    day_2_answered(perfect_score, model)

    async with Client(create_server(clients_dir)) as client:
        result = await client.call_tool(tool, arguments)

    expected = read(perfect_score)
    assert any(expected.values()), "Day 2 answered leaves something for every read to show"
    assert not result.is_error
    assert result.structured_content == expected
    assert json.loads(text(result)) == expected


@pytest.mark.anyio
async def test_every_tool_but_the_two_that_record_says_it_changes_nothing(
    clients_dir: Path,
) -> None:
    async with Client(create_server(clients_dir)) as client:
        listed = await client.list_tools()

    read_only = {
        tool.name: bool(tool.annotations and tool.annotations.read_only_hint)
        for tool in listed.tools
    }
    assert read_only == {
        **{name: False for name in RECORDING},
        **{name: True for name, _, _ in READS},
    }


@pytest.mark.anyio
async def test_reading_a_client_with_nothing_in_memory_answers_an_empty_list_by_name(
    clients_dir: Path,
) -> None:
    async with Client(create_server(clients_dir)) as client:
        result = await client.call_tool("list_threads", {"client": CLIENT})

    assert result.structured_content == {"threads": []}
    assert json.loads(text(result)) == {"threads": []}


@pytest.mark.anyio
async def test_a_logged_contact_reads_back_by_its_email_domain(
    clients_dir: Path, perfect_score: Path
) -> None:
    async with Client(create_server(clients_dir)) as client:
        await client.call_tool(
            "log_contact",
            {
                "client": CLIENT,
                "email": "dp@nerangmotors.example",
                "business": "Nerang Motors",
                "summary": "Called the dealer principal",
            },
        )
        result = await client.call_tool(
            "read_thread", {"client": CLIENT, "thread": "nerangmotors.example"}
        )

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["business"] == {
        "domain": "nerangmotors.example",
        "name": "Nerang Motors",
        "thread": "nerangmotors.example",
        "state": "contacted",
    }
    assert result.structured_content["messages"] == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments", "reason"),
    [
        ("read_thread", {"client": CLIENT, "thread": "B-99"}, "there is no Thread B-99"),
        ("list_run_decisions", {"client": CLIENT, "run_id": 9}, "there is no run 9"),
    ],
)
async def test_reading_what_memory_does_not_hold_is_refused_with_the_reason(
    clients_dir: Path, tool: str, arguments: dict[str, Any], reason: str
) -> None:
    async with Client(create_server(clients_dir)) as client:
        result = await client.call_tool(tool, arguments)

    assert result.is_error
    assert text(result) == f"Error executing tool {tool}: {reason}"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [(tool, arguments) for tool, arguments, _ in READS if "client" in arguments],
    ids=[tool for tool, arguments, _ in READS if "client" in arguments],
)
async def test_reading_a_client_that_is_not_a_folder_under_the_clients_folder_is_refused(
    clients_dir: Path, tool: str, arguments: dict[str, Any]
) -> None:
    outside = "../clients/perfect-score"
    async with Client(create_server(clients_dir)) as client:
        result = await client.call_tool(tool, {**arguments, "client": outside})

    assert result.is_error
    assert text(result) == f"Error executing tool {tool}: There is no Client {outside}"
