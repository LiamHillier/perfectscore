"""The command line: a thin adapter over the core.

    outreach run <client> <run date> [--clients DIR]
    outreach queue <client> [--clients DIR]
    outreach approve <client> (<draft> | --all) [--clients DIR]
    outreach reject <client> <draft> [--clients DIR]
    outreach outbox <client> [--clients DIR]
    outreach thread <client> <thread> [--clients DIR]
    outreach serve <client> [--clients DIR] [--host HOST] [--port PORT]

A Client is named by its folder under the clients folder. Approval reads the clock here, or in
the API `serve` starts, and passes the time to the core.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date, datetime
from enum import IntEnum
from pathlib import Path
from typing import assert_never

import uvicorn

from outreach import (
    ClientFolderError,
    Model,
    ModelError,
    NoModel,
    NotFoundError,
    RefusedError,
    RunStatus,
    approve,
    approve_all,
    list_outbox,
    list_queue,
    read_identity,
    read_thread,
    reject,
    render_approved,
    render_outbox,
    render_queue,
    render_run_report,
    render_thread,
    run_day,
)
from outreach.api import create_app

#: The project's clients folder, wherever the command is run from.
DEFAULT_CLIENTS_DIR = Path(__file__).resolve().parents[2] / "clients"


class ExitCode(IntEnum):
    """How the command ends, so a schedule can tell the three kinds of run apart.

    2 is left to argparse, which exits with it for a command line it cannot read.
    """

    COMPLETED = 0
    #: The run stopped, or could not start. Nothing was drafted; an alert says why.
    ERROR = 1
    #: The run completed with deferred items.
    WARNING = 3


def main(argv: Sequence[str] | None = None, *, model: Model | None = None) -> int:
    """Run one command. ``model`` is the model a run asks; tests pass a fake.

    Without one, a run still checks the Client's files, and stops with an error at the
    first item that needs a model.
    """
    args = _parser().parse_args(argv)
    folder: Path = args.clients / args.client
    try:
        if args.command == "queue":
            sys.stdout.write(render_queue(list_queue(folder)))
            return ExitCode.COMPLETED
        if args.command == "approve":
            return _approve_all(folder) if args.all else _approve(folder, args.draft)
        if args.command == "reject":
            reject(folder, args.draft)
            sys.stdout.write(f"Rejected Draft {args.draft}. Nothing was written to the Outbox.\n")
            return ExitCode.COMPLETED
        if args.command == "outbox":
            sys.stdout.write(render_outbox(list_outbox(folder)))
            return ExitCode.COMPLETED
        if args.command == "thread":
            sys.stdout.write(render_thread(read_thread(folder, args.thread)))
            return ExitCode.COMPLETED
        if args.command == "serve":
            return _serve(folder, args.host, args.port)
        result = run_day(folder, args.run_date, model or NoModel())
    except (ClientFolderError, ModelError, NotFoundError) as error:
        sys.stderr.write(f"error: {error}\n")
        return ExitCode.ERROR
    except RefusedError as refusal:
        sys.stderr.write(f"refused: {refusal.reason}\n")
        return ExitCode.ERROR
    if result.alert is not None:
        sys.stderr.write(
            f"error: run of {result.run_date.isoformat()} stopped: "
            f"{result.alert.path}: {result.alert.cause}\n"
            f"alert written to {result.alert.file}\n"
        )
    else:
        sys.stdout.write(render_run_report(result))
    return _exit_code(result.status)


def _approve(folder: Path, draft_id: int) -> ExitCode:
    """Approve one Draft at the time on the clock now: approval is a person's action."""
    entry = approve(folder, draft_id, _now())
    sys.stdout.write(render_approved([entry]))
    return ExitCode.COMPLETED


def _approve_all(folder: Path) -> ExitCode:
    """Approve every queued Draft at the time on the clock now. Any refusal is an error."""
    result = approve_all(folder, _now())
    if not result.approved and not result.refused:
        sys.stdout.write("The Approval queue is empty; nothing was approved.\n")
    sys.stdout.write(render_approved(result.approved))
    for draft_id, reason in result.refused.items():
        sys.stderr.write(f"refused: Draft {draft_id}: {reason}\n")
    return ExitCode.ERROR if result.refused else ExitCode.COMPLETED


def _serve(folder: Path, host: str, port: int) -> ExitCode:
    """Serve the API and the built dashboard for one Client until stopped. No Node is needed."""
    identity = read_identity(folder)
    sys.stdout.write(
        f"Serving the dashboard for {identity.name} at http://{host}:{port}/\n"
        "Nothing is sent from here. Press Ctrl+C to stop.\n"
    )
    sys.stdout.flush()
    uvicorn.run(create_app(folder), host=host, port=port, log_level="warning")
    return ExitCode.COMPLETED


def _now() -> datetime:
    """The time now, with this machine's offset from UTC. Only the command line reads it."""
    return datetime.now().astimezone()


def _exit_code(status: RunStatus) -> ExitCode:
    match status:
        case RunStatus.COMPLETED:
            return ExitCode.COMPLETED
        case RunStatus.STOPPED:
            return ExitCode.ERROR
    assert_never(status)


def _parser() -> argparse.ArgumentParser:
    client = argparse.ArgumentParser(add_help=False)
    client.add_argument("client", help="the Client's name: its folder under the clients folder")
    client.add_argument(
        "--clients",
        type=Path,
        default=DEFAULT_CLIENTS_DIR,
        help="the folder holding Client folders (default: the project's clients folder)",
    )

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
    thread.add_argument("thread", help="the Thread, named as `queue` shows it (such as B-01)")
    serve = commands.add_parser(
        "serve", parents=[client], help="serve the dashboard and its API for one Client"
    )
    serve.add_argument("--host", default="127.0.0.1", help="where to listen (default: %(default)s)")
    serve.add_argument("--port", type=int, default=8000, help="the port (default: %(default)s)")
    return parser


def _run_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date in the form YYYY-MM-DD") from None


if __name__ == "__main__":
    sys.exit(main())
