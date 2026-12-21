"""The MCP server: another Claude agent records into a Client's memory through two tools, log a
contact and create a Hand-off. Both go through the core and its Guarantees; no tool approves a
Draft or writes to the Outbox."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, TextContent

from outreach import (
    BusinessState,
    HandOffCause,
    list_handoffs,
    list_outbox,
    list_threads,
    read_thread,
)
from outreach.mcp_server import create_server
from tests.test_mcp_reads import TOOLS

NERANG = "dp@nerangmotors.example"
NOW = datetime(2026, 12, 22, 14, 5, tzinfo=timezone(timedelta(hours=10)))


def started_over_stdio(clients_dir: Path) -> StdioServerParameters:
    """The server as Claude starts it: its own process, speaking MCP over stdin and stdout."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "outreach.mcp_server", "--clients", str(clients_dir)],
    )


@pytest.mark.anyio
async def test_the_server_started_over_stdio_records_through_each_of_its_two_recording_tools(
    clients_dir: Path, perfect_score: Path
) -> None:
    async with Client(started_over_stdio(clients_dir)) as client:
        tools = await client.list_tools()
        logged = await client.call_tool(
            "log_contact",
            {
                "client": "perfect-score",
                "email": NERANG,
                "business": "Nerang Motors",
                "summary": "Called the dealer principal",
            },
        )
        opened = await client.call_tool(
            "create_hand_off",
            {
                "client": "perfect-score",
                "thread": "nerangmotors.example",
                "summary": "Wants a call back on Tuesday",
            },
        )
        again = await client.call_tool(
            "log_contact",
            {
                "client": "perfect-score",
                "email": NERANG,
                "business": "Nerang Motors",
                "summary": "Called again",
            },
        )

    assert sorted(tool.name for tool in tools.tools) == TOOLS
    assert not logged.is_error
    assert not opened.is_error
    assert again.is_error
    assert text(again) == (
        "Error executing tool log_contact: Nerang Motors is already Contacted (Thread "
        "nerangmotors.example): a Business is never Claimed or Contacted twice"
    )
    assert read_thread(perfect_score, "nerangmotors.example").business.state is (
        BusinessState.CONTACTED
    )
    [handoff] = list_handoffs(perfect_score)
    assert (handoff.thread, handoff.business, handoff.cause, handoff.summary) == (
        "nerangmotors.example",
        "Nerang Motors",
        HandOffCause.AGENT,
        "Wants a call back on Tuesday",
    )
    assert list_outbox(perfect_score) == []


def text(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


@pytest.mark.anyio
async def test_a_logged_contact_is_timed_by_the_servers_clock(
    clients_dir: Path, perfect_score: Path
) -> None:
    server = create_server(clients_dir, clock=lambda: NOW)

    async with Client(server) as client:
        result = await client.call_tool(
            "log_contact",
            {
                "client": "perfect-score",
                "email": NERANG,
                "business": "Nerang Motors",
                "summary": "Called",
            },
        )

    assert result.structured_content == {
        "business": {
            "domain": "nerangmotors.example",
            "name": "Nerang Motors",
            "thread": "nerangmotors.example",
            "state": "contacted",
        },
        "summary": "Called",
        "contacted_at": "2026-12-22T14:05:00+10:00",
    }


@pytest.mark.anyio
async def test_a_contact_the_guarantees_forbid_is_refused_with_the_reason_and_records_nothing(
    clients_dir: Path, perfect_score: Path
) -> None:
    async with Client(create_server(clients_dir, clock=lambda: NOW)) as client:
        result = await client.call_tool(
            "log_contact",
            {
                "client": "perfect-score",
                "email": "sales@redcliffecars.example",
                "business": "Redcliffe Car Sales",
                "summary": "Called",
            },
        )

    assert result.is_error
    assert text(result) == (
        "Error executing tool log_contact: Redcliffe Car Sales is on the do-not-contact list"
    )
    assert list_threads(perfect_score) == []


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["nobody", "..", "../clients/perfect-score", "perfect-score/.."])
async def test_a_client_that_is_not_a_folder_under_the_clients_folder_is_refused(
    clients_dir: Path, name: str
) -> None:
    async with Client(create_server(clients_dir, clock=lambda: NOW)) as client:
        logged = await client.call_tool(
            "log_contact",
            {"client": name, "email": NERANG, "business": "Nerang Motors", "summary": "Called"},
        )
        opened = await client.call_tool(
            "create_hand_off", {"client": name, "thread": "x", "business": "X", "summary": "Hi"}
        )

    assert text(logged) == f"Error executing tool log_contact: There is no Client {name}"
    assert text(opened) == f"Error executing tool create_hand_off: There is no Client {name}"
