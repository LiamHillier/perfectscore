"""Opening a run's Hand-offs through the MCP server (outreach-mcp), as another agent would.

The environment file's ``HANDOFFS_THROUGH_MCP_SERVER=true`` chooses this (see
``outreach.settings``); otherwise a run opens its Hand-offs itself, directly through the core.
"""

import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anyio
from mcp import Client, StdioServerParameters
from mcp.types import TextContent
from pydantic import TypeAdapter

from outreach.domain import HandOffRequest
from outreach.handoffs import HandOffsNotOpenedError

_log = logging.getLogger(__name__)

#: How the pipeline starts the server: the Python running the pipeline, with the server's module.
SERVER_COMMAND = (sys.executable, "-m", "outreach.mcp_server")


class McpHandOffs:
    """Opens a run's Hand-offs through the MCP server: it starts the server over stdio, as Claude
    does, for the clients folder that holds the Client's folder, and calls ``create_hand_off``
    once for each Hand-off, in order. One server serves the whole run.

    When the server cannot be started, or a call fails, it raises HandOffsNotOpenedError saying
    how many it opened; the run opens the rest directly.
    """

    def __init__(self, command: Sequence[str] = SERVER_COMMAND) -> None:
        """``command`` starts the server; ``--clients`` and the folder are added to it."""
        self._command = tuple(command)

    def open(self, client_folder: Path, requests: Sequence[HandOffRequest]) -> None:
        opened: list[HandOffRequest] = []
        try:
            anyio.run(self._open_through_server, client_folder, requests, opened)
        except Exception as error:  # whatever stops the server: the run opens the rest directly
            raise HandOffsNotOpenedError(len(opened), "the MCP server", _why(error)) from error
        _log.info("Opened %s through the MCP server", _handoffs(len(opened)))

    async def _open_through_server(
        self, client_folder: Path, requests: Sequence[HandOffRequest], opened: list[HandOffRequest]
    ) -> None:
        program, *args = self._command
        server = StdioServerParameters(
            command=program, args=[*args, "--clients", str(client_folder.parent)]
        )
        async with Client(server) as client:
            for request in requests:
                result = await client.call_tool(
                    "create_hand_off", _arguments(client_folder.name, request)
                )
                if result.is_error:
                    raise _RefusedByServerError(_text(result.content))
                opened.append(request)


class _RefusedByServerError(Exception):
    """The server answered a call to create_hand_off with an error."""


_REQUEST = TypeAdapter(HandOffRequest)


def _arguments(client: str, request: HandOffRequest) -> dict[str, Any]:
    """The create_hand_off tool's arguments for a Hand-off the pipeline opens."""
    return {"client": client, **_REQUEST.dump_python(request, mode="json")}


def _handoffs(count: int) -> str:
    return f"{count} Hand-off{'' if count == 1 else 's'}"


def _text(content: Sequence[object]) -> str:
    return " ".join(block.text for block in content if isinstance(block, TextContent))


def _why(error: BaseException) -> str:
    """The first error inside any group of them, in one line."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return " ".join(f"{type(error).__name__}: {error}".split())
