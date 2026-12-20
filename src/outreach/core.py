"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.client import load_client, read_inbox
from outreach.domain import Decision, Prospect, RunStatus
from outreach.memory import open_memory
from outreach.rules import check_prospects


@dataclass(frozen=True)
class RunResult:
    """What one run of a day decided."""

    run_id: int
    client_name: str
    run_date: date
    status: RunStatus
    decisions: tuple[Decision, ...]


def run_day(client_folder: Path, run_date: date) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided."""
    client = load_client(client_folder)
    inbox = read_inbox(client, run_date)
    decisions = check_prospects(inbox.prospects, client.rules.field_rules, client.do_not_contact)
    status = RunStatus.COMPLETED
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_prospects(run_date, inbox.prospects)
        memory.add_decisions(run_id, decisions)
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
    )


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
