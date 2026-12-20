"""The command line: a thin adapter over the core.

    outreach run <client> <run date> [--clients DIR]
    outreach queue <client> [--clients DIR]
    outreach runs <client> [--clients DIR]

A Client is named by its folder under the clients folder. A run asks the real model, set up
from the project's environment file (.env; see .env.example).
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from enum import IntEnum
from pathlib import Path
from typing import assert_never

from outreach import (
    AnthropicModel,
    ClientFolderError,
    Model,
    ModelSettingsError,
    RunStatus,
    list_queue,
    list_runs,
    read_model_settings,
    render_queue,
    render_run_report,
    render_runs,
    run_day,
)

_PROJECT = Path(__file__).resolve().parents[2]

#: The project's clients folder, wherever the command is run from.
DEFAULT_CLIENTS_DIR = _PROJECT / "clients"

#: The project's environment file: the API key, and each role's model and prices.
DEFAULT_ENV_FILE = _PROJECT / ".env"


class ExitCode(IntEnum):
    """How the command ends, so a schedule can tell the three kinds of run apart.

    2 is left to argparse, which exits with it for a command line it cannot read.
    """

    COMPLETED = 0
    #: The run stopped, or could not start. Nothing was drafted; an alert says why.
    ERROR = 1
    #: The run completed with deferred items.
    WARNING = 3


def main(
    argv: Sequence[str] | None = None,
    *,
    model: Model | None = None,
    env_file: Path = DEFAULT_ENV_FILE,
) -> int:
    """Run one command. ``model`` is the model a run asks; tests pass a fake.

    Without one, a run asks the real model, set up from ``env_file``. A missing or
    incomplete environment file stops the command before the run starts.
    """
    args = _parser().parse_args(argv)
    folder: Path = args.clients / args.client
    try:
        if args.command == "queue":
            sys.stdout.write(render_queue(list_queue(folder)))
            return ExitCode.COMPLETED
        if args.command == "runs":
            sys.stdout.write(render_runs(list_runs(folder)))
            return ExitCode.COMPLETED
        result = run_day(folder, args.run_date, model or _real_model(env_file))
    except (ClientFolderError, ModelSettingsError) as error:
        sys.stderr.write(f"error: {error}\n")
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


def _real_model(env_file: Path) -> Model:
    return AnthropicModel(read_model_settings(env_file))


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
    commands.add_parser(
        "runs",
        parents=[client],
        help="list past runs with their status, counts, tokens and cost",
    )
    return parser


def _run_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date in the form YYYY-MM-DD") from None


if __name__ == "__main__":
    sys.exit(main())
