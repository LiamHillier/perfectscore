"""The MCP server: a thin adapter over the core, so that another Claude agent can record into a
Client's memory.

    outreach-mcp [--clients DIR]

It speaks MCP over standard input and output (stdio), so nothing else is ever written to
standard output. It offers two tools, each for a Client named by its folder under the clients
folder:

- ``log_contact``: record a contact with a Business made outside the pipeline, so that the
  pipeline never contacts that Business again;
- ``create_hand_off``: pass something to a person, with a one-line summary.

Each calls the core's public interface, so the Guarantees hold, and a refusal reaches the agent
as a tool error carrying its one-line reason. No tool approves a Draft or writes to the Outbox.
The time of a logged contact is read from the clock here and passed to the core.

The pipeline opens its own Hand-offs through this server when the environment file sets
``HANDOFFS_THROUGH_MCP_SERVER=true`` (see :class:`McpHandOffs`); otherwise a run opens them
itself, directly through the core.
"""

import argparse
import logging
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import anyio
from dotenv import dotenv_values
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent
from pydantic import Field, TypeAdapter

import outreach
from outreach import (
    ClientFolderError,
    HandOff,
    HandOffCause,
    HandOffOpener,
    HandOffRequest,
    ItemKind,
    LoggedContact,
    ModelSettingsError,
    NotFoundError,
    Question,
    RefusedError,
)

_log = logging.getLogger(__name__)

#: The project's clients folder, wherever the server is started from.
DEFAULT_CLIENTS_DIR = Path(__file__).resolve().parents[2] / "clients"

#: How the pipeline starts this server: the Python running the pipeline, with this module.
SERVER_COMMAND = (sys.executable, "-m", "outreach.mcp_server")

#: Reads the time now, with its offset from UTC.
type Clock = Callable[[], datetime]

INSTRUCTIONS = (
    "Records into a partner outreach pipeline's memory for a named Client. log_contact records "
    "that a Business was contacted outside the pipeline, so the pipeline never contacts it "
    "again; create_hand_off passes something to a person with a one-line summary. Neither sends "
    "anything: no tool here approves an email or writes to the Outbox. A refusal says why in "
    "one line."
)

type _ClientName = Annotated[
    str, Field(description="The Client's name: its folder under the clients folder.")
]


def _now() -> datetime:
    return datetime.now().astimezone()


def create_server(clients_dir: Path = DEFAULT_CLIENTS_DIR, clock: Clock = _now) -> MCPServer:
    """The server for the Clients under ``clients_dir``. ``clock`` reads the time of a logged
    contact; tests stop it."""
    server = MCPServer("partner-outreach", instructions=INSTRUCTIONS, log_level=None)

    @server.tool(name="log_contact")
    def log_contact_tool(
        client: _ClientName,
        email: Annotated[
            str,
            Field(
                description="The email address contacted, or just its domain: the domain "
                "identifies the Business."
            ),
        ],
        business: Annotated[str, Field(description="The Business's name.")],
        summary: Annotated[str, Field(description="One line: what the contact was.")],
    ) -> LoggedContact:
        """Record a contact with a Business made outside the pipeline, so that the pipeline
        never contacts that Business again. The Business becomes Contacted, with its Thread
        named by its email domain. Nothing is sent, drafted, approved or written to the Outbox.
        Refused, with the reason, for a Business that asked not to be contacted, is on the
        do-not-contact list, or was already drafted for or contacted."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return outreach.log_contact(folder, email, business, summary, clock())

    @server.tool(name="create_hand_off")
    def create_hand_off_tool(
        client: _ClientName,
        thread: Annotated[
            str,
            Field(
                description="The Thread it is about, named as the Approval queue and replies "
                "name it; a logged contact's Thread is its email domain."
            ),
        ],
        summary: Annotated[str, Field(description="One line: what a person needs to do, and why.")],
        business: Annotated[
            str | None,
            Field(description="The Business's name. Needed only when no Business has the Thread."),
        ] = None,
        cause: Annotated[
            HandOffCause,
            Field(
                description="What sent it to a person. Leave it out unless you are the pipeline."
            ),
        ] = HandOffCause.AGENT,
        run_id: Annotated[
            int | None,
            Field(description="The run that opened it. Set by the pipeline only."),
        ] = None,
        item_kind: Annotated[
            ItemKind | None,
            Field(
                description="What caused it, as the run's decision names it. Set by the pipeline "
                "only; left out, it is the Thread."
            ),
        ] = None,
        item_id: Annotated[
            str | None,
            Field(description="The identifier of what caused it. Set by the pipeline only."),
        ] = None,
        draft_id: Annotated[
            int | None,
            Field(description="The failed Draft it carries. Set by the pipeline only."),
        ] = None,
        question: Annotated[
            Question | None,
            Field(description="The reply's question it carries. Set by the pipeline only."),
        ] = None,
    ) -> HandOff:
        """Pass something to a person: open a Hand-off on a Thread with a one-line summary. It
        contacts no one and changes nothing else; a person reads it and acts."""
        folder = _client_folder(clients_dir, client)
        request = HandOffRequest(
            thread=thread,
            business=business,
            cause=cause,
            summary=summary,
            run_id=run_id,
            item_kind=item_kind or ItemKind.THREAD,
            item_id=item_id or thread,
            draft_id=draft_id,
            question=question,
        )
        with _refusals():
            return outreach.open_handoff(folder, request)

    return server


def _client_folder(clients_dir: Path, client: str) -> Path:
    """The named Client's folder: one directly under the clients folder. Any other name, such as
    a path, is not a Client."""
    folder = clients_dir / client
    if client in {"", ".", ".."} or Path(client).name != client or not folder.is_dir():
        raise ToolError(f"There is no Client {client}")
    return folder


@contextmanager
def _refusals() -> Iterator[None]:
    """The core's refusals reach the agent as tool errors carrying their one-line reason."""
    try:
        yield
    except RefusedError as refusal:
        raise ToolError(refusal.reason) from None
    except (NotFoundError, ClientFolderError) as error:
        raise ToolError(str(error)) from None


#: The environment file's setting that sends the pipeline's own Hand-offs through this server.
HANDOFFS_SETTING = "HANDOFFS_THROUGH_MCP_SERVER"


def handoff_opener(env_file: Path) -> HandOffOpener | None:
    """How a run opens its Hand-offs, as the environment file says: through this server when
    HANDOFFS_THROUGH_MCP_SERVER is true; otherwise None, so the run opens them itself, directly
    through the core. No file, or no value, means directly.

    Raises ModelSettingsError naming the setting when its value is neither true nor false.
    """
    if not env_file.is_file():
        return None
    settings = dotenv_values(env_file, interpolate=False, encoding="utf-8")
    value = (settings.get(HANDOFFS_SETTING) or "").strip()
    match value.lower():
        case "" | "false":
            return None
        case "true":
            return McpHandOffs()
    raise ModelSettingsError(env_file, f"{HANDOFFS_SETTING} must be true or false, not {value!r}")


class McpHandOffs:
    """Opens a run's Hand-offs through this server: it starts the server over stdio, as Claude
    does, for the clients folder that holds the Client's folder, and calls ``create_hand_off``
    once for each Hand-off, in order. One server serves the whole run.

    When the server cannot be started, or a call fails, the Hand-offs not yet opened are opened
    directly through the core and a warning says why, so none a run asks for is lost.
    """

    def __init__(self, command: Sequence[str] = SERVER_COMMAND) -> None:
        """``command`` starts the server; ``--clients`` and the folder are added to it."""
        self._command = tuple(command)

    def open(self, client_folder: Path, requests: Sequence[HandOffRequest]) -> None:
        opened: list[HandOffRequest] = []
        try:
            anyio.run(self._open_through_server, client_folder, requests, opened)
        except Exception as error:  # whatever stops the server: the rest are opened directly
            rest = requests[len(opened) :]
            for request in rest:
                outreach.open_handoff(client_folder, request)
            _log.warning(
                "Could not open %s through the MCP server, so opened them directly: %s",
                _handoffs(len(rest)),
                _why(error),
            )
            return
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
                    raise HandOffNotOpenedError(_text(result.content))
                opened.append(request)


class HandOffNotOpenedError(Exception):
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


def main(argv: Sequence[str] | None = None) -> int:
    """Serve over stdio until the client that started the server closes it."""
    parser = argparse.ArgumentParser(
        prog="outreach-mcp", description="The partner outreach MCP server, over stdio."
    )
    parser.add_argument(
        "--clients",
        type=Path,
        default=DEFAULT_CLIENTS_DIR,
        help="the folder holding Client folders (default: the project's clients folder)",
    )
    args = parser.parse_args(argv)
    create_server(args.clients).run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
