"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.client import (
    Client,
    load_client,
    read_fact_sheet,
    read_inbox,
    require_client_folder,
)
from outreach.domain import Decision, Draft, Fact, Outcome, Prospect, RunStatus
from outreach.memory import open_memory
from outreach.model import Model
from outreach.roles import decide_prospect, write_first_email
from outreach.rules import check_prospects


@dataclass(frozen=True)
class RunResult:
    """What one run of a day decided."""

    run_id: int
    client_name: str
    run_date: date
    status: RunStatus
    decisions: tuple[Decision, ...]


@dataclass(frozen=True)
class _FirstEmail:
    prospect: Prospect
    subject: str
    text: str
    facts_used: tuple[str, ...]


def run_day(client_folder: Path, run_date: date, model: Model) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    Each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    """
    client = load_client(client_folder)
    facts = read_fact_sheet(client)
    first_email_facts = [f for f in facts if f.name not in client.rules.first_email_leaves_out]
    inbox = read_inbox(client, run_date)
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
    model: Model, client: Client, facts: Sequence[Fact], prospect: Prospect
) -> _FirstEmail:
    """The Writer writes the email; code sets the subject and appends the unsubscribe line."""
    written = write_first_email(model, client.skill.body, client.identity, facts, prospect)
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=f"{written.body.rstrip()}\n\n{client.identity.unsubscribe_line}",
        facts_used=tuple(written.facts_used),
    )


def list_queue(client_folder: Path) -> list[Draft]:
    """The Approval queue: every queued Draft, oldest first."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.queue()


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
