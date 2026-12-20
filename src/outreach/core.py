"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.client import (
    ClientFolderError,
    load_client,
    read_fact_sheet,
    read_inbox,
    write_alert,
)
from outreach.domain import Alert, Decision, Prospect, Run, RunStatus
from outreach.memory import open_memory
from outreach.rules import check_prospects


@dataclass(frozen=True)
class RunResult:
    """What one run of a day decided."""

    run_id: int
    #: The name in the identity file. A stopped run may never read it, so it gives the
    #: Client folder's name instead.
    client_name: str
    run_date: date
    status: RunStatus
    decisions: tuple[Decision, ...]
    #: Why the run stopped. Only a stopped run has one.
    alert: Alert | None = None


def run_day(client_folder: Path, run_date: date) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.
    """
    if not client_folder.is_dir():
        raise ClientFolderError(client_folder, "there is no Client folder here")
    try:
        read_fact_sheet(client_folder)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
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


def _stop(client_folder: Path, run_date: date, error: ClientFolderError) -> RunResult:
    """Log a stopped run and write its alert. Nothing else is read or remembered."""
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, RunStatus.STOPPED)
        alert = write_alert(client_folder, run_id, run_date, error)
        memory.add_alert(run_id, alert)
    return RunResult(
        run_id=run_id,
        client_name=client_folder.name,
        run_date=run_date,
        status=RunStatus.STOPPED,
        decisions=(),
        alert=alert,
    )


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first, with its status and any alert."""
    with open_memory(client_folder) as memory:
        return memory.runs()


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
