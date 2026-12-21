"""The command line: a thin adapter over the core.

    outreach run <client> <run date> [--clients DIR]
    outreach queue <client> [--clients DIR]
    outreach approve <client> (<draft> | --all) [--clients DIR]
    outreach edit <client> <draft> [--file FILE] [--clients DIR]
    outreach reject <client> <draft> [--clients DIR]
    outreach outbox <client> [--clients DIR]
    outreach thread <client> <thread> [--clients DIR]
    outreach handoffs <client> [--clients DIR]
    outreach resolve <client> <hand-off> --note TEXT [--clients DIR]
    outreach draft <client> <hand-off> --guidance TEXT [--clients DIR]
    outreach runs <client> [--clients DIR]
    outreach decisions <client> [--run N] [--clients DIR]
    outreach serve [client] [--clients DIR] [--host HOST] [--port PORT] [--public-hosts NAMES]

A Client is named by its folder under the clients folder. ``serve`` serves every Client in it; a
Client named there is only the one the dashboard opens on. It serves the MCP server for them
too, over HTTP at /mcp, which answers requests made to this machine and to the host names
``--public-hosts`` gives, comma-separated, such as the name a proxy serves it under. Without the
option they are read from the environment variable OUTREACH_PUBLIC_HOSTS, in the same form, so
a container can set them without changing its command.

Approval, editing and drafting from a Hand-off read the clock and pass the time to the core,
which never reads it. A run, and drafting from a Hand-off, ask the real model, set up from the
project's environment file (.env; see .env.example). The same file says whether a run opens its
Hand-offs through the MCP server (outreach-mcp) or directly. A run holds its Client while it
lasts, as the dashboard's runs and saves do, so it is refused while one of those is going, and
they are refused while it is.
"""

import argparse
import os
import re
import sys
from collections.abc import Callable, Sequence
from datetime import date, datetime
from enum import IntEnum
from pathlib import Path
from typing import assert_never

import uvicorn

from outreach import (
    CLIENTS_DIR,
    ENV_FILE,
    ClientFolderError,
    DraftStatus,
    Model,
    ModelError,
    NotFoundError,
    RefusedError,
    RunStatus,
    SettingsError,
    approve,
    approve_all,
    draft_from_handoff,
    edit_draft,
    find_client,
    list_decisions,
    list_handoffs,
    list_outbox,
    list_queue,
    list_runs,
    now,
    read_settings,
    read_thread,
    reject,
    render_handoffs,
    render_queue,
    render_runs,
    require_clients_folder,
    resolve_handoff,
    run_and_report,
    shown_path,
    usage_outside_runs,
)
from outreach.api import create_app
from outreach.cli_text import (
    render_approved,
    render_edited,
    render_guidance_draft,
    render_outbox,
    render_run_decisions,
    render_thread,
)


class ExitCode(IntEnum):
    """How the command ends, so a schedule can tell the three kinds of run apart.

    2 is left to argparse, which exits with it for a command line it cannot read.
    """

    COMPLETED = 0
    #: The run stopped, or could not start, or a person's action was refused. Nothing was
    #: drafted; an alert or the refusal says why.
    ERROR = 1
    #: The run completed with deferred items, or a Draft written from Guidance failed its
    #: checks and was not queued.
    WARNING = 3


def main(
    argv: Sequence[str] | None = None,
    *,
    model: Model | None = None,
    env_file: Path = ENV_FILE,
    clock: Callable[[], datetime] = now,
) -> int:
    """Run one command. ``model`` is the model a run asks, and ``clock`` reads the time of a
    person's action; tests pass a fake and stop the clock.

    Without a model, a run asks the real model, set up from ``env_file``. A missing or
    incomplete environment file stops the command before the run starts.
    """
    args = _parser().parse_args(argv)
    if args.command == "serve":
        try:
            return _serve(_server_config(args, env_file))
        except (ClientFolderError, NotFoundError) as error:
            sys.stderr.write(f"error: {error}\n")
            return ExitCode.ERROR
    folder: Path = args.clients / args.client
    try:
        match args.command:
            case "queue":
                sys.stdout.write(render_queue(list_queue(folder)))
                return ExitCode.COMPLETED
            case "approve":
                if args.all:
                    return _approve_all(folder, clock())
                return _approve(folder, args.draft, clock())
            case "edit":
                return _edit(folder, args.draft, args.file, clock)
            case "reject":
                reject(folder, args.draft)
                sys.stdout.write(
                    f"Rejected Draft {args.draft}. Nothing was written to the Outbox.\n"
                )
                return ExitCode.COMPLETED
            case "outbox":
                sys.stdout.write(render_outbox(list_outbox(folder)))
                return ExitCode.COMPLETED
            case "thread":
                sys.stdout.write(render_thread(read_thread(folder, args.thread)))
                return ExitCode.COMPLETED
            case "handoffs":
                sys.stdout.write(render_handoffs(list_handoffs(folder)))
                return ExitCode.COMPLETED
            case "resolve":
                resolved = resolve_handoff(folder, args.handoff, args.note)
                sys.stdout.write(f"Hand-off {resolved.id} resolved: {resolved.note}\n")
                return ExitCode.COMPLETED
            case "draft":
                writer = model or read_settings(env_file).real_model()
                return _draft(folder, args.handoff, args.guidance, clock(), writer)
            case "runs":
                sys.stdout.write(render_runs(list_runs(folder), usage_outside_runs(folder)))
                return ExitCode.COMPLETED
            case "decisions":
                return _decisions(folder, args.run)
        settings = read_settings(env_file)
        opener = settings.handoff_opener()
        report = run_and_report(folder, args.run_date, model or settings.real_model(), opener)
    except (ClientFolderError, SettingsError, NotFoundError) as error:
        sys.stderr.write(f"error: {error}\n")
        return ExitCode.ERROR
    except RefusedError as refusal:
        sys.stderr.write(f"refused: {refusal.reason}\n")
        return ExitCode.ERROR
    except ModelError as error:
        sys.stderr.write(
            f"error: the model gave no usable answer, so nothing was changed: {error}\n"
        )
        return ExitCode.ERROR
    result = report.result
    if result.alert is not None:
        sys.stderr.write(
            f"error: run of {result.run_date.isoformat()} stopped: "
            f"{shown_path(result.alert.path)}: {result.alert.cause}\n"
            f"alert written to {shown_path(result.alert.file)}\n"
            f"Report saved to {_shown(report.file)}\n"
        )
    else:
        sys.stdout.write(report.text)
        if report.file is not None:
            sys.stdout.write(f"\nReport saved to {shown_path(report.file)}\n")
    return _exit_code(result.status)


def _shown(file: Path | None) -> str:
    return "nowhere" if file is None else shown_path(file)


def _decisions(folder: Path, run_id: int | None) -> ExitCode:
    """One run's decisions, the latest run's unless ``run_id`` names another."""
    runs = list_runs(folder)
    if not runs:
        sys.stdout.write("There are no runs yet.\n")
        return ExitCode.COMPLETED
    run = runs[-1] if run_id is None else next((r for r in runs if r.run_id == run_id), None)
    if run is None:
        sys.stderr.write(f"error: there is no run {run_id}\n")
        return ExitCode.ERROR
    sys.stdout.write(render_run_decisions(run, list_decisions(folder, run.run_id)))
    return ExitCode.COMPLETED


def _approve(folder: Path, draft_id: int, at: datetime) -> ExitCode:
    """Approve one Draft at the time on the clock: approval is a person's action."""
    entry = approve(folder, draft_id, at)
    sys.stdout.write(render_approved([entry]))
    return ExitCode.COMPLETED


def _approve_all(folder: Path, at: datetime) -> ExitCode:
    """Approve every queued Draft at the time on the clock. Any refusal is an error."""
    result = approve_all(folder, at)
    if not result.approved and not result.refused:
        sys.stdout.write("The Approval queue is empty; nothing was approved.\n")
    sys.stdout.write(render_approved(result.approved))
    for draft_id, reason in result.refused.items():
        sys.stderr.write(f"refused: Draft {draft_id}: {reason}\n")
    return ExitCode.ERROR if result.refused else ExitCode.COMPLETED


def _edit(
    folder: Path, draft_id: int, body_file: Path | None, clock: Callable[[], datetime]
) -> ExitCode:
    """Edit a queued Draft's body, read from a file or else standard input, at the time on the
    clock once it is read: editing is a person's action."""
    try:
        body = sys.stdin.read() if body_file is None else body_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"error: cannot read the new body: {error}\n")
        return ExitCode.ERROR
    sys.stdout.write(render_edited(edit_draft(folder, draft_id, body, clock())))
    return ExitCode.COMPLETED


def _draft(folder: Path, handoff_id: int, guidance: str, at: datetime, model: Model) -> ExitCode:
    """Draft from a Hand-off's Guidance at the time on the clock: a person's action. A Draft
    that fails its checks is not queued, and ends with the warning code."""
    result = draft_from_handoff(folder, handoff_id, guidance, at, model)
    sys.stdout.write(render_guidance_draft(handoff_id, result))
    return ExitCode.WARNING if result.draft.status is DraftStatus.FAILED else ExitCode.COMPLETED


def server_config(argv: Sequence[str], *, env_file: Path = ENV_FILE) -> uvicorn.Config:
    """The server ``outreach serve`` starts for the command line ``argv``: the API, the MCP
    server at /mcp and the built dashboard for every Client in the clients folder, opening on the
    Client it names, on the host and port it names, the MCP server answering the public host
    names it gives (or else OUTREACH_PUBLIC_HOSTS gives). Built, not started. Raises
    ClientFolderError when there is no clients folder, and NotFoundError when it holds no Client
    by the name given."""
    args = _parser().parse_args(argv)
    if args.command != "serve":
        raise ValueError(f"not a serve command line: {' '.join(argv)}")
    return _server_config(args, env_file)


def _server_config(args: argparse.Namespace, env_file: Path) -> uvicorn.Config:
    clients_dir = require_clients_folder(args.clients)
    if args.client is not None:
        find_client(clients_dir, args.client)
    app = create_app(
        clients_dir, env_file=env_file, opens_on=args.client, public_hosts=args.public_hosts
    )
    return uvicorn.Config(app, host=args.host, port=args.port, log_level="warning")


def _serve(config: uvicorn.Config) -> ExitCode:
    """Serve the API, the MCP server and the built dashboard for every Client in the clients
    folder until stopped. No Node is needed. Drafting from a Hand-off through it asks the real
    model, set up from the environment file when asked."""
    sys.stdout.write(
        f"Serving the dashboard at http://{config.host}:{config.port}/\n"
        f"and the MCP server at http://{config.host}:{config.port}/mcp\n"
        "Nothing is sent from here. Press Ctrl+C to stop.\n"
    )
    sys.stdout.flush()
    uvicorn.Server(config).run()
    return ExitCode.COMPLETED


def _exit_code(status: RunStatus) -> ExitCode:
    match status:
        case RunStatus.COMPLETED:
            return ExitCode.COMPLETED
        case RunStatus.COMPLETED_WITH_DEFERRED:
            return ExitCode.WARNING
        case RunStatus.STOPPED:
            return ExitCode.ERROR
    assert_never(status)


def _parser() -> argparse.ArgumentParser:
    clients = argparse.ArgumentParser(add_help=False)
    clients.add_argument(
        "--clients",
        type=Path,
        default=CLIENTS_DIR,
        help="the folder holding Client folders (default: the project's clients folder)",
    )
    client = argparse.ArgumentParser(add_help=False, parents=[clients])
    client.add_argument("client", help="the Client's name: its folder under the clients folder")

    parser = argparse.ArgumentParser(prog="outreach", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", parents=[client], help="run the pipeline for one Client and one run date"
    )
    run.add_argument("run_date", type=_run_date, help="the day to run, as YYYY-MM-DD")
    commands.add_parser(
        "queue", parents=[client], help="list the Drafts waiting in the Approval queue"
    )
    approve_ = commands.add_parser(
        "approve", parents=[client], help="approve a queued Draft, writing it to the Outbox"
    )
    which = approve_.add_mutually_exclusive_group(required=True)
    which.add_argument("draft", nargs="?", type=int, help="the Draft's number, as `queue` shows it")
    which.add_argument("--all", action="store_true", help="approve every queued Draft")
    edit = commands.add_parser(
        "edit",
        parents=[client],
        help="replace a queued Draft's body; code keeps the subject and unsubscribe line",
    )
    edit.add_argument("draft", type=int, help="the Draft's number, as `queue` shows it")
    edit.add_argument(
        "--file",
        type=Path,
        help="a UTF-8 text file holding the new body (default: read it from standard input)",
    )
    reject_ = commands.add_parser(
        "reject", parents=[client], help="reject a queued Draft; its Business is not redrafted"
    )
    reject_.add_argument("draft", type=int, help="the Draft's number, as `queue` shows it")
    commands.add_parser(
        "outbox", parents=[client], help="list every approved email, in the order approved"
    )
    thread = commands.add_parser(
        "thread", parents=[client], help="show a Business's Thread, its messages in order"
    )
    thread.add_argument("thread", help="the Thread, named as `queue` shows it")
    commands.add_parser(
        "handoffs", parents=[client], help="list the open Hand-offs with their summaries"
    )
    resolve = commands.add_parser(
        "resolve", parents=[client], help="close a Hand-off with a note; no email is drafted"
    )
    resolve.add_argument("handoff", type=int, help="the Hand-off's number, as handoffs lists it")
    resolve.add_argument("--note", required=True, help="what was done about it")
    draft = commands.add_parser(
        "draft",
        parents=[client],
        help="answer an open Hand-off: the Writer drafts an email from your Guidance",
    )
    draft.add_argument("handoff", type=int, help="the Hand-off's number, as handoffs lists it")
    draft.add_argument(
        "--guidance",
        required=True,
        help="what the email should say, in your words; used for this Draft only",
    )
    commands.add_parser(
        "runs",
        parents=[client],
        help="list past runs with their status, counts, tokens and cost",
    )
    decisions = commands.add_parser(
        "decisions",
        parents=[client],
        help="list a run's decisions with each item's outcome, rule and reason",
    )
    decisions.add_argument(
        "--run", type=int, help="the run's number, as `runs` shows it (default: the latest run)"
    )
    serve = commands.add_parser(
        "serve", parents=[clients], help="serve the dashboard and its API for every Client"
    )
    serve.add_argument(
        "client",
        nargs="?",
        help="the Client the dashboard opens on (default: the first by name)",
    )
    serve.add_argument("--host", default="127.0.0.1", help="where to listen (default: %(default)s)")
    serve.add_argument("--port", type=int, default=8000, help="the port (default: %(default)s)")
    serve.add_argument(
        "--public-hosts",
        metavar="NAMES",
        type=_host_names,
        default=os.environ.get(PUBLIC_HOSTS_VARIABLE, ""),
        help="the host names this server is also reached at, comma-separated, such as the name a "
        "proxy serves it under: the MCP server at /mcp answers requests made to them as well as "
        f"to this machine (default: the environment variable {PUBLIC_HOSTS_VARIABLE}, or none)",
    )
    return parser


#: The process environment's variable naming the host names ``serve`` is also reached at, as
#: ``--public-hosts`` takes them, when the option is not given.
PUBLIC_HOSTS_VARIABLE = "OUTREACH_PUBLIC_HOSTS"

_HOST_NAME = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*")


def _host_names(text: str) -> list[str]:
    """Host names, comma-separated, such as ``outreach.example.com,www.example.com``: each name
    alone, without a scheme, port or path. Spaces and empty entries are ignored."""
    names = [name.strip() for name in text.split(",") if name.strip()]
    for name in names:
        if not _HOST_NAME.fullmatch(name):
            raise argparse.ArgumentTypeError(
                f"{name!r} is not a host name, such as outreach.example.com: give the name alone, "
                f"without a scheme, port or path (from --public-hosts, or else "
                f"{PUBLIC_HOSTS_VARIABLE})"
            )
    return names


def _run_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date in the form YYYY-MM-DD") from None


if __name__ == "__main__":
    sys.exit(main())
