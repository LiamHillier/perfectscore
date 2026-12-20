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
``HANDOFFS_THROUGH_MCP_SERVER=true`` (see ``outreach.McpHandOffs``); otherwise a run opens them
itself, directly through the core.
"""

import argparse
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

import outreach
from outreach import (
    CLIENTS_DIR,
    ClientFolderError,
    HandOff,
    HandOffCause,
    HandOffRequest,
    ItemKind,
    LoggedContact,
    NotFoundError,
    Question,
    RefusedError,
    now,
)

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


def create_server(clients_dir: Path = CLIENTS_DIR, clock: Clock = now) -> MCPServer:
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


def main(argv: Sequence[str] | None = None) -> int:
    """Serve over stdio until the client that started the server closes it."""
    parser = argparse.ArgumentParser(
        prog="outreach-mcp", description="The partner outreach MCP server, over stdio."
    )
    parser.add_argument(
        "--clients",
        type=Path,
        default=CLIENTS_DIR,
        help="the folder holding Client folders (default: the project's clients folder)",
    )
    args = parser.parse_args(argv)
    create_server(args.clients).run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
