"""The command line: a thin adapter over the core.

    outreach run <client> <run date> [--clients DIR]

A Client is named by its folder under the clients folder.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from outreach import ClientFolderError, render_run_report, run_day

#: The project's clients folder, wherever the command is run from.
DEFAULT_CLIENTS_DIR = Path(__file__).resolve().parents[2] / "clients"


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    folder: Path = args.clients / args.client
    try:
        result = run_day(folder, args.run_date)
    except ClientFolderError as error:
        sys.stderr.write(f"error: {error}\n")
        return 1
    sys.stdout.write(render_run_report(result))
    return 0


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
    return parser


def _run_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date in the form YYYY-MM-DD") from None


if __name__ == "__main__":
    sys.exit(main())
