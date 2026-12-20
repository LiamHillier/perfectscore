"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from outreach.checks import check_draft
from outreach.client import (
    Client,
    ClientFolderError,
    load_client,
    read_fact_sheet,
    read_inbox,
    require_client_folder,
    write_alert,
)
from outreach.domain import (
    Alert,
    CheckResult,
    Decision,
    Draft,
    DraftStatus,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    Outcome,
    Prospect,
    Run,
    RunStatus,
)
from outreach.memory import Memory, open_memory
from outreach.model import Model
from outreach.roles import decide_prospect, review_draft, write_first_email
from outreach.rules import SystemRule, check_prospects


class RefusedError(Exception):
    """A person asked for something the core will not do. The message says why."""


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
    #: Every check's result, passes included.
    checks: tuple[CheckResult, ...]

    @property
    def failed(self) -> tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if not check.passed)


@dataclass(frozen=True)
class _NewHandOff:
    """A Hand-off a run opens for a Prospect, with the failed first email it carries, if any."""

    prospect: Prospect
    cause: HandOffCause
    summary: str
    email: _FirstEmail | None = None


def run_day(client_folder: Path, run_date: date, model: Model) -> RunResult:
    """Run the pipeline for one Client and one run date, and remember what it decided.

    The Fact sheet is checked first, before anything else. A Fact sheet that is missing,
    empty or unparseable, or a Client file that fails validation, stops the run: an alert
    is written, the run is logged as stopped, and nothing else in memory changes. Raises
    ClientFolderError only when there is no Client folder to stop in.

    Each new Prospect is checked against the Field rules and the Guarantees; the Decider
    judges each one that passes, and the Writer drafts a first email for each it says to.
    A first email that passes the code checks and the Reviewer is queued; one that fails
    either, and a Prospect the Decider is unsure about, goes to a person as a Hand-off.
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
    queued: list[_FirstEmail] = []
    handoffs: list[_NewHandOff] = []
    for index, prospect in enumerate(inbox.prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        decision = decide_prospect(model, prospect, client.rules.judgement_rules)
        if decision.outcome is Outcome.DRAFT:
            email = _first_email(model, client, first_email_facts, prospect)
            if email.failed:
                handoff = _failed_draft(email)
                decision = _handed_off(decision, handoff)
                handoffs.append(handoff)
            else:
                queued.append(email)
        elif decision.outcome is Outcome.HAND_OFF:
            handoffs.append(_NewHandOff(prospect, HandOffCause.DECIDER_UNSURE, decision.reason))
        decisions[index] = decision
    status = RunStatus.COMPLETED
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_prospects(run_date, inbox.prospects)
        memory.add_decisions(run_id, decisions)
        for email in queued:
            _add_first_email(memory, run_id, email, DraftStatus.QUEUED)
        for handoff in handoffs:
            draft_id = None
            if handoff.email is not None:
                draft_id = _add_first_email(memory, run_id, handoff.email, DraftStatus.FAILED)
            memory.add_handoff(
                run_id,
                ItemKind.PROSPECT,
                handoff.prospect.id,
                thread=handoff.prospect.id,
                business=handoff.prospect.business_name,
                cause=handoff.cause,
                summary=handoff.summary,
                draft_id=draft_id,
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
    """The Writer writes the email; code sets the subject, appends the unsubscribe line and
    runs the code checks; the Reviewer then checks it against the Facts it was written from.
    The Reviewer is not asked about an email a code check failed."""
    written = write_first_email(model, client.skill.body, client.identity, facts, prospect)
    text = f"{written.body.rstrip()}\n\n{client.identity.unsubscribe_line}"
    checks = check_draft(
        text,
        client_name=client.identity.name,
        unsubscribe_line=client.identity.unsubscribe_line,
        promise_wording=client.rules.promise_wording,
    )
    if all(check.passed for check in checks):
        checks = (*checks, review_draft(model, client.identity, facts, text))
    return _FirstEmail(
        prospect=prospect,
        subject=client.identity.first_email_subject,
        text=text,
        facts_used=tuple(written.facts_used),
        checks=checks,
    )


def _failed_draft(email: _FirstEmail) -> _NewHandOff:
    """The Hand-off for a first email that failed its checks, with the one-line reason.

    The Reviewer is asked only once every code check has passed, so a failed Reviewer is the
    one failure there is."""
    reviewer_failed = email.failed[0].name == SystemRule.REVIEWER
    return _NewHandOff(
        prospect=email.prospect,
        cause=HandOffCause.REVIEWER if reviewer_failed else HandOffCause.DRAFT_CHECK,
        summary="; ".join(check.reason for check in email.failed),
        email=email,
    )


#: The rule a decision names when an item's Draft failed, for each cause.
_FAILED_DRAFT_RULE = {
    HandOffCause.DRAFT_CHECK: SystemRule.DRAFT_CHECK,
    HandOffCause.REVIEWER: SystemRule.REVIEWER,
}


def _handed_off(decision: Decision, handoff: _NewHandOff) -> Decision:
    """The decision on an item whose Draft failed, so went to a person instead of the queue."""
    return replace(
        decision,
        outcome=Outcome.HAND_OFF,
        rule=str(_FAILED_DRAFT_RULE[handoff.cause]),
        reason=handoff.summary,
    )


def _add_first_email(memory: Memory, run_id: int, email: _FirstEmail, status: DraftStatus) -> int:
    return memory.add_first_email(
        run_id,
        email.prospect,
        email.subject,
        email.text,
        email.facts_used,
        email.checks,
        status,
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


def list_handoffs(client_folder: Path) -> list[HandOff]:
    """The open Hand-offs, oldest first, each with any failed Draft it carries."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.handoffs(HandOffStatus.OPEN)


def resolve_handoff(client_folder: Path, handoff_id: int, note: str) -> HandOff:
    """Close an open Hand-off with a person's note. No email is drafted.

    Raises RefusedError, saying why, for a Hand-off that does not exist or is not open, or for a
    note with nothing in it.
    """
    note = note.strip()
    if not note:
        raise RefusedError(f"Hand-off {handoff_id} needs a note to be resolved")
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        handoff = memory.handoff(handoff_id)
        if handoff is None:
            raise RefusedError(f"There is no Hand-off {handoff_id}")
        if handoff.status is not HandOffStatus.OPEN:
            raise RefusedError(f"Hand-off {handoff_id} is already {handoff.status}")
        memory.resolve_handoff(handoff_id, note)
    return replace(handoff, status=HandOffStatus.RESOLVED, note=note)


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
