"""What the core reads back from a Client's memory: Threads, Drafts, the queue, the Outbox,
runs and their decisions, Suppressions, Facts in force and Prospects."""

from datetime import date
from pathlib import Path

from outreach.domain import (
    Decision,
    Draft,
    Fact,
    NotFoundError,
    OutboxEntry,
    Prospect,
    RoleUsage,
    Run,
    RunDecision,
    Suppression,
    Thread,
    ThreadSummary,
)
from outreach.identity_file import Identity
from outreach.identity_file import read_identity as read_identity_file
from outreach.memory import open_memory
from outreach.own_files import require_client_folder


def read_identity(client_folder: Path) -> Identity:
    """How the Client appears: its identity file, read fresh. Raises ClientFolderError naming
    the problem when the file is missing or invalid."""
    return read_identity_file(require_client_folder(client_folder))


def list_threads(client_folder: Path) -> list[ThreadSummary]:
    """One row per Business with at least one message or a queued Draft, each saying whether a
    Draft waits on its Thread, in the order the Businesses were first drafted for."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.threads()


def read_draft(client_folder: Path, draft_id: int) -> Draft:
    """A Draft, whatever its status; a withdrawn one with the reason it was withdrawn.

    Raises NotFoundError when there is no such Draft.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.draft(draft_id)
    if found is None:
        raise NotFoundError(f"there is no Draft {draft_id}")
    return found


def read_thread(client_folder: Path, thread: str) -> Thread:
    """A Business's Thread, named as replies name it: its messages in order, every Draft written
    for it whatever its status with its body apart from the Client's unsubscribe line, and each
    of the Business's Prospects with its decision.

    Raises NotFoundError when no Business has that Thread.
    """
    unsubscribe_line = read_identity_file(require_client_folder(client_folder)).unsubscribe_line
    with open_memory(client_folder) as memory:
        found = memory.thread(thread, unsubscribe_line)
    if found is None:
        raise NotFoundError(f"there is no Thread {thread}")
    return found


def list_outbox(client_folder: Path) -> list[OutboxEntry]:
    """The Outbox: every approved Draft, in the order approved."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.outbox()


def list_queue(client_folder: Path) -> list[Draft]:
    """The Approval queue: every queued Draft, oldest first."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.queue()


def list_decisions(client_folder: Path, run_id: int) -> list[Decision]:
    """One run's decisions, in the order they were made."""
    with open_memory(client_folder) as memory:
        return memory.decisions(run_id)


def list_run_decisions(client_folder: Path, run_id: int) -> list[RunDecision]:
    """One run's decisions, in the order they were made, each with the Thread its item's Business
    has now (where a person reads it), the Prospect it was about, and when a reply was received.

    Raises NotFoundError when there is no such run.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.run_decisions(run_id)
    if found is None:
        raise NotFoundError(f"there is no run {run_id}")
    return found


def list_suppressions(client_folder: Path) -> list[Suppression]:
    """Every Business Suppressed by a Stop, in the order Suppressed, with the reply that asked
    and the run date. The do-not-contact list is read from the Client's folder, not here."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.suppressions()


def list_runs(client_folder: Path) -> list[Run]:
    """Every run of the Client, oldest first: its status, any alert, the Prospects and replies
    it read, its counts by outcome, and each role's calls, tokens and cost."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.runs()


def usage_outside_runs(client_folder: Path) -> tuple[RoleUsage, ...]:
    """The calls, tokens and cost of every Draft written outside a run (from Guidance), totalled
    for each role and the model that answered, in role order. A model error saves no Draft, so
    what its calls cost is not counted."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return tuple(memory.usage_outside_runs())


def list_facts_in_force(client_folder: Path, run_id: int) -> list[Fact]:
    """The Facts a run worked from, in Fact sheet order, each changed one with the date of
    its change and its detail before. A stopped run has none."""
    with open_memory(client_folder) as memory:
        return memory.facts_in_force(run_id)


def list_prospects(client_folder: Path, run_date: date) -> list[Prospect]:
    """The Prospects read for a run date, in list order."""
    with open_memory(client_folder) as memory:
        return memory.prospects(run_date)
