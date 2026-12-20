"""The core's operations. The command line, the API and the MCP server call only these.

Each takes the Client's folder. Nothing here reads the clock: a run date, and later the
time of an approval, is always passed in. Nothing here builds a model either: the caller
passes one in, the real one or a fake.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import BaseModel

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
    Decision,
    Draft,
    ItemKind,
    Outcome,
    Prospect,
    RoleUsage,
    Run,
    RunStatus,
)
from outreach.memory import open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest, Role, Usage
from outreach.roles import decide_prospect, write_first_email
from outreach.rules import SystemRule, check_prospects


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
    #: For each role the run asked, in role order: calls, tokens and cost.
    usage: tuple[RoleUsage, ...] = ()


class _Meter:
    """Passes each question on to a model, and keeps what every call cost by role."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._calls: list[tuple[Role, Usage]] = []

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        try:
            reply = self._model.ask(request)
        except ModelError as error:
            if error.usage is not None:
                self._calls.append((request.role, error.usage))
            raise
        self._calls.append((request.role, reply.usage))
        return reply

    def usage(self) -> tuple[RoleUsage, ...]:
        """Calls, tokens and cost for each role and the model that answered, in role order."""
        totals: dict[tuple[Role, str], RoleUsage] = {}
        for role, call in sorted(self._calls, key=lambda c: list(Role).index(c[0])):
            total = totals.get((role, call.model), RoleUsage(role, call.model, 0, 0, 0, 0.0))
            totals[role, call.model] = RoleUsage(
                role=role,
                model=call.model,
                calls=total.calls + 1,
                input_tokens=total.input_tokens + call.input_tokens,
                output_tokens=total.output_tokens + call.output_tokens,
                cost_usd=total.cost_usd + call.cost_usd,
            )
        return tuple(totals.values())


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

    A Prospect a model gives no usable answer about is deferred: it gets no Draft, the rest
    of the run carries on, and the run completes with deferred items. Every other Prospect
    is processed once, so a later run of the same date takes up only the deferred ones.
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
        processed = memory.processed(run_date, ItemKind.PROSPECT)
    prospects = [prospect for prospect in inbox.prospects if prospect.id not in processed]
    decisions = check_prospects(
        prospects, client.rules.field_rules, client.do_not_contact, businesses
    )
    meter = _Meter(model)
    first_emails = []
    for index, prospect in enumerate(prospects):
        if decisions[index].outcome is not Outcome.ELIGIBLE:
            continue
        try:
            decision = decide_prospect(meter, prospect, client.rules.judgement_rules)
            if decision.outcome is Outcome.DRAFT:
                first_emails.append(_first_email(meter, client, first_email_facts, prospect))
        except ModelError as error:
            decision = _deferred(prospect, error)
        decisions[index] = decision
    deferred = any(decision.outcome is Outcome.DEFERRED for decision in decisions)
    status = RunStatus.COMPLETED_WITH_DEFERRED if deferred else RunStatus.COMPLETED
    usage = meter.usage()
    with open_memory(client_folder) as memory, memory.transaction():
        run_id = memory.add_run(run_date, status)
        memory.add_usage(run_id, usage)
        memory.add_prospects(run_date, prospects)
        memory.add_decisions(run_id, decisions)
        memory.mark_processed(
            run_id, run_date, [d for d in decisions if d.outcome is not Outcome.DEFERRED]
        )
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
        usage=usage,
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


def _deferred(prospect: Prospect, error: ModelError) -> Decision:
    """A Prospect a model gave no usable answer about: no Draft, and the error as the reason."""
    return Decision(
        item_kind=ItemKind.PROSPECT,
        item_id=prospect.id,
        subject=prospect.business_name,
        outcome=Outcome.DEFERRED,
        rule=SystemRule.MODEL_ERROR,
        reason=" ".join(str(error).split()),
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
    """Every run of the Client, oldest first: its status, any alert, the Prospects and replies
    it read, its counts by outcome, and each role's calls, tokens and cost."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.runs()


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
