"""`outreach serve` serves the MCP server too, over MCP's Streamable HTTP transport at /mcp, so an
agent elsewhere reaches the served Clients through the same two tools. It answers requests made
to this machine, and to the public host names serve is given; any other Host is refused, so no
web page can reach it by pointing its own name at the machine."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from outreach import BusinessState, list_outbox, read_thread
from outreach.cli import main, server_config

PUBLIC_HOST = "outreach.example.com"
NERANG = "dp@nerangmotors.example"


@pytest.fixture(autouse=True)
def no_public_hosts_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OUTREACH_PUBLIC_HOSTS", raising=False)


def served_app(clients_dir: Path, *options: str) -> FastAPI:
    """The app ``outreach serve`` serves for the clients folder, with the options given."""
    app = server_config(["serve", "--clients", str(clients_dir), *options]).app
    assert isinstance(app, FastAPI)
    return app


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[httpx2.AsyncClient]:
    """The app with its lifespan running, as uvicorn runs it, reached over HTTP in this process
    at whatever host a request's URL names."""
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
    ):
        yield http


def agent_at(url: str, http: httpx2.AsyncClient) -> Client:
    """The MCP SDK's client, as an agent elsewhere connects: over Streamable HTTP to ``url``."""
    return Client(streamable_http_client(url, http_client=http))


async def tools_at(url: str, http: httpx2.AsyncClient) -> list[str]:
    async with agent_at(url, http) as agent:
        listed = await agent.list_tools()
    return sorted(tool.name for tool in listed.tools)


@pytest.mark.anyio
async def test_an_agent_at_the_public_host_records_into_a_served_client_through_the_mcp_server(
    clients_dir: Path, perfect_score: Path
) -> None:
    app = served_app(clients_dir, "--public-hosts", PUBLIC_HOST)

    async with running(app) as http, agent_at(f"https://{PUBLIC_HOST}/mcp", http) as agent:
        tools = await agent.list_tools()
        logged = await agent.call_tool(
            "log_contact",
            {
                "client": "perfect-score",
                "email": NERANG,
                "business": "Nerang Motors",
                "summary": "Called the dealer principal",
            },
        )

    assert sorted(tool.name for tool in tools.tools) == ["create_hand_off", "log_contact"]
    assert not logged.is_error
    assert read_thread(perfect_score, "nerangmotors.example").business.state is (
        BusinessState.CONTACTED
    )
    assert list_outbox(perfect_score) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8000/mcp", "http://localhost:8000/mcp", "http://localhost/mcp"]
)
async def test_the_mcp_server_always_answers_this_machine(clients_dir: Path, url: str) -> None:
    async with running(served_app(clients_dir)) as http:
        assert await tools_at(url, http) == ["create_hand_off", "log_contact"]


#: The same refused request as an agent of each protocol era opens with.
OPENING_REQUESTS = [
    pytest.param({"method": "ping"}, {}, id="handshake era"),
    pytest.param(
        {"method": "server/discover"}, {"MCP-Protocol-Version": "2026-07-28"}, id="2026-07-28"
    ),
]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("options", "url"),
    [
        pytest.param((), f"https://{PUBLIC_HOST}/mcp", id="no public hosts given"),
        pytest.param(
            ("--public-hosts", PUBLIC_HOST), "https://elsewhere.example/mcp", id="another host"
        ),
    ],
)
@pytest.mark.parametrize(("message", "headers"), OPENING_REQUESTS)
async def test_a_request_made_to_a_host_serve_was_not_given_is_refused(
    clients_dir: Path,
    options: Sequence[str],
    url: str,
    message: dict[str, str],
    headers: dict[str, str],
) -> None:
    async with running(served_app(clients_dir, *options)) as http:
        refused = await http.post(
            url,
            json={"jsonrpc": "2.0", "id": 1, **message},
            headers={"Accept": "application/json, text/event-stream", **headers},
        )

    assert (refused.status_code, refused.text) == (421, "Invalid Host header")


@pytest.mark.anyio
async def test_the_public_hosts_are_read_from_the_environment_when_serve_is_not_given_them(
    clients_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OUTREACH_PUBLIC_HOSTS", f" {PUBLIC_HOST}, other.example.com ,")

    async with running(served_app(clients_dir)) as http:
        for host in (PUBLIC_HOST, "other.example.com"):
            assert await tools_at(f"https://{host}/mcp", http) == ["create_hand_off", "log_contact"]

    async with running(served_app(clients_dir, "--public-hosts", "only.example.com")) as http:
        refused = await http.post(
            f"https://{PUBLIC_HOST}/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Accept": "application/json, text/event-stream"},
        )
    assert refused.status_code == 421


@pytest.mark.parametrize("given", ["https://outreach.example.com", "outreach.example.com:443"])
@pytest.mark.parametrize("by_the_environment", [False, True], ids=["option", "environment"])
def test_a_public_host_given_with_a_scheme_or_port_is_refused_and_nothing_is_served(
    clients_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: str,
    by_the_environment: bool,
) -> None:
    if by_the_environment:
        monkeypatch.setenv("OUTREACH_PUBLIC_HOSTS", given)
    options = [] if by_the_environment else ["--public-hosts", given]

    with pytest.raises(SystemExit) as stopped:
        main(["serve", "--clients", str(clients_dir), *options])

    assert stopped.value.code == 2
    assert f"{given!r} is not a host name, such as outreach.example.com" in capsys.readouterr().err


def test_the_dashboard_does_not_answer_for_the_mcp_server(clients_dir: Path) -> None:
    with TestClient(served_app(clients_dir), base_url="http://127.0.0.1:8000") as served:
        stream = served.get("/mcp")
        below = served.get("/mcp/anything")

    assert (stream.status_code, stream.headers["allow"]) == (405, "POST")
    assert below.status_code == 404
    assert '<div id="root">' not in stream.text + below.text
