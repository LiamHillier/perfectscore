"""The MCP server: a thin adapter over the core, so that another Claude agent can read a Client's
memory and record into it. It is reached two ways:

    outreach serve [--public-hosts NAMES]   over HTTP, at /mcp beside the dashboard
    outreach-mcp [--clients DIR]            over stdio, started by the agent itself

``outreach serve`` serves it over MCP's Streamable HTTP transport at ``/mcp``, on the dashboard's
host and port, for the same clients folder (see ``over_http``): this is how an agent reaches a
hosted server. It answers requests made to this machine's own names, and to the host names
``--public-hosts`` (or ``OUTREACH_PUBLIC_HOSTS``) gives, such as the name a proxy serves it
under; any other Host is refused. It has no login of its own: a hosted server is put behind one.

``outreach-mcp`` speaks MCP over standard input and output (stdio), so nothing else is ever
written to standard output: for an agent on the machine that holds the clients folder.

Either way its tools name a Client by its folder under the clients folder. Eight read what the
dashboard shows, as the core reads it, and change nothing; each says so (``readOnlyHint``):

- ``list_clients``: the Clients, by folder name;
- ``list_threads`` and ``read_thread``: the Threads, and one Thread whole;
- ``list_approval_queue``, ``list_hand_offs`` and ``list_outbox``: the Drafts waiting for
  approval, the open Hand-offs, and the approved emails;
- ``list_runs`` and ``list_run_decisions``: the run log, and one run's decisions.

A list comes back as one object naming it, such as ``{"threads": [...]}``, so an empty one still
reads as a list. Two tools record:

- ``log_contact``: record a contact with a Business made outside the pipeline, so that the
  pipeline never contacts that Business again;
- ``create_hand_off``: pass something to a person, with a one-line summary.

Each calls the core's public interface, so the Guarantees hold, and a refusal reaches the agent
as a tool error carrying its one-line reason. No tool approves a Draft or writes to the Outbox.
The time of a logged contact is read from the clock here and passed to the core.

The pipeline opens its own Hand-offs through this server, started over stdio, when the
environment file sets ``HANDOFFS_THROUGH_MCP_SERVER=true`` (see ``outreach.McpHandOffs``);
otherwise a run opens them itself, directly through the core.
"""

import argparse
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.applications import Starlette

import outreach
from outreach import (
    CLIENTS_DIR,
    ClientFolderError,
    Draft,
    HandOff,
    HandOffCause,
    HandOffRequest,
    ItemKind,
    ListedClient,
    LoggedContact,
    NotFoundError,
    OutboxEntry,
    Question,
    RefusedError,
    RoleUsage,
    Run,
    RunDecision,
    Thread,
    ThreadSummary,
    now,
)

#: Reads the time now, with its offset from UTC.
type Clock = Callable[[], datetime]

INSTRUCTIONS = (
    "Reads and records a partner outreach pipeline's memory for a named Client: list_clients "
    "gives each Client's name, its folder. The list_ and read_thread tools read what the "
    "dashboard shows (Threads, the Approval queue, open Hand-offs, the Outbox, runs and their "
    "decisions) and change nothing. log_contact records that a Business was contacted outside "
    "the pipeline, so the pipeline never contacts it again; create_hand_off passes something to "
    "a person with a one-line summary. No tool sends anything, approves an email or writes to "
    "the Outbox. A refusal says why in one line."
)

#: What the read tools say of themselves: they change nothing.
READ_ONLY = ToolAnnotations(read_only_hint=True)

#: Where ``outreach serve`` serves the server over HTTP, beside the dashboard.
HTTP_PATH = "/mcp"

#: This machine's own names: the server over HTTP always answers requests made to them.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")

type _ClientName = Annotated[
    str, Field(description="The Client's name: its folder under the clients folder.")
]


# What the read tools answer. A list comes back as one object naming it, so an empty one still
# reads as a list to an agent that reads only a tool's text.


@dataclass(frozen=True)
class Clients:
    clients: list[ListedClient]


@dataclass(frozen=True)
class Threads:
    threads: list[ThreadSummary]


@dataclass(frozen=True)
class ApprovalQueue:
    drafts: list[Draft]


@dataclass(frozen=True)
class OpenHandOffs:
    hand_offs: list[HandOff]


@dataclass(frozen=True)
class Outbox:
    emails: list[OutboxEntry]


@dataclass(frozen=True)
class RunLog:
    runs: list[Run]
    #: What drafting from Guidance, outside the runs, cost: by role and the model that answered.
    outside_runs: tuple[RoleUsage, ...]


@dataclass(frozen=True)
class RunDecisions:
    decisions: list[RunDecision]


def create_server(clients_dir: Path = CLIENTS_DIR, clock: Clock = now) -> MCPServer:
    """The server for the Clients under ``clients_dir``. ``clock`` reads the time of a logged
    contact; tests stop it."""
    server = MCPServer("partner-outreach", instructions=INSTRUCTIONS, log_level=None)

    @server.tool(name="list_clients", annotations=READ_ONLY)
    def list_clients_tool() -> Clients:
        """Every Client: its folder name, which every other tool takes as `client`, with the
        name and short line its identity file gives, or why that file fails, if it does."""
        with _refusals():
            return Clients(outreach.list_clients(clients_dir))

    @server.tool(name="list_threads", annotations=READ_ONLY)
    def list_threads_tool(client: _ClientName) -> Threads:
        """One row per Business with a message, or a Draft waiting, in its Thread, in the order
        first drafted for: the Business and where it stands (claimed, contacted or suppressed),
        the Draft waiting for approval, its message count and latest message, and its open
        Hand-offs. A Business whose contact was only logged has no row: read_thread reads it by
        its email domain."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return Threads(outreach.list_threads(folder))

    @server.tool(name="read_thread", annotations=READ_ONLY)
    def read_thread_tool(
        client: _ClientName,
        thread: Annotated[
            str,
            Field(
                description="The Thread, named as list_threads and replies name it; a logged "
                "contact's Thread is its email domain."
            ),
        ],
    ) -> Thread:
        """A Thread whole: its Business and where it stands; its messages in order (emails
        approved to the Outbox, and replies); every Draft written for it, whatever its status,
        with why it was drafted; each of the Business's Prospects with what a run decided about
        it and why; its Hand-offs, open and resolved; and the Stop that Suppressed it, if one
        did."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return outreach.read_thread(folder, thread)

    @server.tool(name="list_approval_queue", annotations=READ_ONLY)
    def list_approval_queue_tool(client: _ClientName) -> ApprovalQueue:
        """The Approval queue: every Draft waiting for a person's approval, oldest first, with
        its recipient, subject, text, the Facts it used and every check it was put through.
        Only a person approves one, on the dashboard or the command line."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return ApprovalQueue(outreach.list_queue(folder))

    @server.tool(name="list_hand_offs", annotations=READ_ONLY)
    def list_hand_offs_tool(client: _ClientName) -> OpenHandOffs:
        """The open Hand-offs, oldest first: what waits on a person, each with its Thread, why
        it came to a person, the failed Draft or the reply's question it carries, if any, and
        any Guidance given on it. read_thread shows a Thread's resolved ones too."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return OpenHandOffs(outreach.list_handoffs(folder))

    @server.tool(name="list_outbox", annotations=READ_ONLY)
    def list_outbox_tool(client: _ClientName) -> Outbox:
        """The Outbox: every approved email, in the order approved, with its recipient,
        subject, text and when it was approved. Nothing is sent from it."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return Outbox(outreach.list_outbox(folder))

    @server.tool(name="list_runs", annotations=READ_ONLY)
    def list_runs_tool(client: _ClientName) -> RunLog:
        """Every run, oldest first: its number, date and status, the alert it stopped with,
        if it stopped, how many Prospects and replies it read, how many decisions had each
        outcome, and each role's calls, tokens and cost in US dollars. And, apart, what
        drafting from Guidance outside the runs cost."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return RunLog(outreach.list_runs(folder), outreach.usage_outside_runs(folder))

    @server.tool(name="list_run_decisions", annotations=READ_ONLY)
    def list_run_decisions_tool(
        client: _ClientName,
        run_id: Annotated[int, Field(description="The run's number, as list_runs gives it.")],
    ) -> RunDecisions:
        """One run's decisions, in the order made: for each Prospect, reply, Fact change or
        Draft it took up, the outcome, the rule that decided it and why in one line, with the
        Thread its Business has now."""
        folder = _client_folder(clients_dir, client)
        with _refusals():
            return RunDecisions(outreach.list_run_decisions(folder, run_id))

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


def over_http(server: MCPServer, public_hosts: Sequence[str] = ()) -> Starlette:
    """``server`` over MCP's Streamable HTTP transport at ``HTTP_PATH``, as the MCP SDK makes it.

    It is stateless, so each request is answered on its own and no session outlives it, as suits
    a server behind a proxy; and each answer is plain JSON, not an event stream. It answers a
    request made to this machine's own names (``LOCAL_HOSTS``), or to one of ``public_hosts``,
    on any port; any other Host header is refused (421), and so is an Origin header from a page
    on any other host (403), so that no web page can reach the server by pointing its own name
    at this machine. While it serves, ``server.session_manager.run()`` must be running: the
    returned app's lifespan runs it, or else the lifespan of the app its routes are added to.
    """
    hosts = [*LOCAL_HOSTS, *public_hosts]
    return server.streamable_http_app(
        streamable_http_path=HTTP_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[name for host in hosts for name in (host, f"{host}:*")],
            allowed_origins=[
                origin
                for host in hosts
                for scheme in ("http", "https")
                for origin in (f"{scheme}://{host}", f"{scheme}://{host}:*")
            ],
        ),
    )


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
    """Serve over stdio until the client that started the server closes it. Over HTTP, it is
    ``outreach serve`` that serves it."""
    parser = argparse.ArgumentParser(
        prog="outreach-mcp",
        description="The partner outreach MCP server, over stdio. `outreach serve` serves it "
        "over HTTP, at /mcp.",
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
