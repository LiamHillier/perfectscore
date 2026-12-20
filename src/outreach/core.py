"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.client import (
    Client,
    ClientFolderError,
    load_client,
    read_fact_sheet,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.domain import Alert, Decision, Draft, Outcome, Prospect, Run, RunStatus
from outreach.memory import open_memory
from outreach.model import Model
from outreach.roles import decide_prospect, write_first_email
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


@dataclass(frozen=True)
class _FirstEmail:
    prospect: Prospect
    subject: str
    text: str
    facts_used: tuple[str, ...]


def run_day(client_folder: Path, run_date: date, model: Model) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.

    Each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    """
    require_client_folder(client_folder)
    try:
        facts = read_fact_sheet(client_folder)
        client = load_client(client_folder)
        inbox = read_inbox(client, run_date)
    except ClientFolderError as error:
        return _stop(client_folder, run_date, error)
    first_email_facts = {
        name: detail
        for name, detail in facts.items()
        if name not in client.rules.first_email_leaves_out
    }
    with open_memory(client_folder) as memory:
        businesses = memory.businesses()
    decisions = check_prospects(
        inbox.prospects, client.rules.field_rules, client.do_not_contact, businesses
    )
    first_emails = []
    for index, prospect in enumerate(inbox.prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        decisions[index] = decide_prospect(model, prospect, client.rules.judgement_rules)
        if decisions[index].outcome is Outcome.DRAFT:
            first_emails.append(_first_email(model, client, first_email_facts, prospect))
    status = RunStatus.COMPLETED
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_prospects(run_date, inbox.prospects)
        memory.add_decisions(run_id, decisions)
        for email in first_emails:
            memory.add_first_email(
                run_id, email.prospect, email.subject, email.text, email.facts_used
            )
    return RunResult(
        run_id=run_id,
        client_name=client.identity.name,
        run_date=run_date,
        status=status,
        decisions=tuple(decisions),
    )


def _first_email(
    model: Model, client: Client, facts: Mapping[str, str], prospect: Prospect
) -> _FirstEmail:
    """The Writer writes the email; code sets the subject and appends the unsubscribe line."""
    written = write_first_email(model, client.skill.body, client.identity, facts, prospect)
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=f"{written.body.rstrip()}\n\n{client.identity.unsubscribe_line}",
        facts_used=tuple(written.facts_used),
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


def list_queue(client_folder: Path) -> list[Draft]:
    """The Approval queue: every queued Draft, oldest first."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.queue()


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
