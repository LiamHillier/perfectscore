"""The Client as a run loads it: its identity, rules, Skill and do-not-contact list, read and
checked from its folder, and the day's inbox. Each file is read by the module of its kind (see
``own_files``).

It also writes the files runs leave in a Client folder: a stopped run's alert, each run's report,
and the Outbox file, which only approval appends to.
"""

import json
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.checks import DraftStandard
from outreach.csv_files import (
    read_business_list,
    read_do_not_contact,
    read_replies,
)

# Imported from here by the run, drafting from Guidance and the simulation.
from outreach.csv_files import read_fact_sheet_in_force as read_fact_sheet_in_force
from outreach.domain import Alert, OutboxEntry, Prospect, RefusedError, Reply
from outreach.identity_file import Identity, read_identity
from outreach.own_files import FACT_SHEET_FILE
from outreach.own_files import ClientFolderError as ClientFolderError
from outreach.own_files import read_inbox_dates as read_inbox_dates
from outreach.own_files import require_client_folder as require_client_folder
from outreach.paths import shown_path
from outreach.rules_file import Rules, read_rules
from outreach.skill_file import Skill, read_skill

ALERTS_DIR = "alerts"  # written by a stopped run, one file each
REPORTS_DIR = "reports"  # one file per run: what it decided, and the queue it left
OUTBOX_FILE = "outbox.jsonl"  # appended to by approval, and by nothing else
#: What runs and approvals write into a Client folder; the Client's own files are the rest.
WRITTEN_BY_RUNS = (OUTBOX_FILE, ALERTS_DIR, REPORTS_DIR)

#: Where the Fact sheet file waits, beside itself, while a run goes without it.
MOVED_ASIDE = f"{FACT_SHEET_FILE}.moved-aside"


@dataclass(frozen=True)
class Client:
    folder: Path
    identity: Identity
    rules: Rules
    skill: Skill
    #: Lower-cased email domains of the Businesses never to contact.
    do_not_contact: frozenset[str]

    @property
    def draft_standard(self) -> DraftStandard:
        """What code holds every Draft of the Client to."""
        return DraftStandard(
            client_name=self.identity.name,
            unsubscribe_line=self.identity.unsubscribe_line,
            promise_wording=self.rules.promise_wording,
        )


@dataclass(frozen=True)
class Inbox:
    """What arrived for one run date."""

    prospects: tuple[Prospect, ...]
    replies: tuple[Reply, ...] = ()


def load_client(folder: Path) -> Client:
    """Read and validate a Client folder. Raises ClientFolderError naming the problem."""
    require_client_folder(folder)
    return Client(
        folder=folder,
        identity=read_identity(folder),
        rules=read_rules(folder),
        skill=read_skill(folder),
        do_not_contact=read_do_not_contact(folder),
    )


def write_alert(folder: Path, run_id: int, run_date: date, error: ClientFolderError) -> Alert:
    """Write the alert for a stopped run to the Client's alerts folder."""
    return _write_alert(
        folder,
        f"run-{run_id}",
        f"Run of {run_date.isoformat()} stopped before drafting anything.",
        run_date,
        error,
    )


def write_refusal_alert(
    folder: Path, request: str, run_date: date, error: ClientFolderError
) -> Alert:
    """Write the alert for a person's request refused on a Client file, such as drafting from a
    Hand-off without a Fact sheet, to the Client's alerts folder: the same alert a run that
    stopped on the file writes. ``request`` names it, such as ``hand-off-7``; ``run_date`` is
    the run date the file was read as at."""
    return _write_alert(
        folder, request, f"Request {request} refused before drafting anything.", run_date, error
    )


def _write_alert(
    folder: Path, name: str, heading: str, run_date: date, error: ClientFolderError
) -> Alert:
    alerts = folder / ALERTS_DIR
    alerts.mkdir(exist_ok=True)
    file = alerts / f"{run_date.isoformat()}-{name}.txt"
    file.write_text(
        f"{heading}\nRun date: {run_date.isoformat()}\nPath: {shown_path(error.path)}\n"
        f"Cause: {error.cause}\n",
        encoding="utf-8",
    )
    return Alert(path=error.path, cause=error.cause, file=file)


def write_report(folder: Path, run_id: int, run_date: date, text: str) -> Path:
    """Write a run's report to the Client's reports folder, named by the run and its date."""
    reports = folder / REPORTS_DIR
    reports.mkdir(exist_ok=True)
    file = reports / f"run-{run_id}-{run_date.isoformat()}.txt"
    file.write_text(text, encoding="utf-8", newline="\n")
    return file


@contextmanager
def fact_sheet_moved_aside(folder: Path) -> Iterator[None]:
    """Move the Client's Fact sheet file aside, beside itself, for the length of the block, and
    put it back afterwards, whatever happens. A Fact sheet that is missing already has nothing
    to move aside or put back."""
    fact_sheet = folder / FACT_SHEET_FILE
    aside = folder / MOVED_ASIDE
    moved = fact_sheet.exists()
    if moved:
        fact_sheet.rename(aside)
    try:
        yield
    finally:
        if moved:
            aside.replace(fact_sheet)


def put_back_fact_sheet(folder: Path) -> None:
    """Put back a Fact sheet that a block of ``fact_sheet_moved_aside`` left aside, as a crash in
    it would. With another Fact sheet in its place, which to keep is a person's call: refused."""
    aside = folder / MOVED_ASIDE
    if not aside.exists():
        return
    fact_sheet = folder / FACT_SHEET_FILE
    if fact_sheet.exists():
        raise RefusedError(
            f"A Fact sheet moved aside by an earlier run is still at {aside}, and there is "
            f"another at {fact_sheet}: keep the right one, delete the other, and try again"
        )
    aside.rename(fact_sheet)


def erase_written_files(folder: Path) -> None:
    """Delete what runs and approvals wrote into the Client folder: its Outbox file, its alerts
    and its run reports. The Client's own files are never touched."""
    for name in WRITTEN_BY_RUNS:
        written = folder / name
        if written.is_dir():
            shutil.rmtree(written, ignore_errors=True)
        else:
            written.unlink(missing_ok=True)


def append_to_outbox_file(folder: Path, entry: OutboxEntry) -> None:
    """Append an approved Draft to the Client's Outbox file: one JSON object per line.

    The file is for a separate sender to pick up later. Nothing here sends anything.
    """
    line = json.dumps(
        {
            "draft_id": entry.draft_id,
            "thread": entry.thread,
            "business": entry.business,
            "recipient": entry.recipient,
            "subject": entry.subject,
            "text": entry.text,
            "approved_at": entry.approved_at.isoformat(),
        },
        ensure_ascii=False,
    )
    with (folder / OUTBOX_FILE).open("a", encoding="utf-8", newline="\n") as file:
        file.write(line + "\n")


def read_inbox(client: Client, run_date: date) -> Inbox:
    """The Prospects and replies that arrived for a run date. Either file may be absent.

    Raises ClientFolderError, naming the file and the problem, for a file a run cannot use.
    """
    return Inbox(
        prospects=read_business_list(client.folder, client.rules.columns, run_date),
        replies=read_replies(client.folder, run_date),
    )
