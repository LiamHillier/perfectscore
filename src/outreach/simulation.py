"""Simulating the days: walking a client through the brief's runs from the dashboard.

The owner runs the Client's inbox dates in order, each through the same ``run_day`` as the
command line, with its report saved as the command line saves it, then the last date again without
the Fact sheet, then starts the walk-through over. The run date is always an inbox folder's date,
never the clock.
"""

import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from outreach.client import (
    ALERTS_DIR,
    FACT_SHEET_FILE,
    OUTBOX_FILE,
    REPORTS_DIR,
    read_inbox_dates,
)
from outreach.core import HandOffOpener, RunResult, run_day
from outreach.domain import RefusedError, RunStatus
from outreach.memory import DATABASE_FILE, open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest
from outreach.report import write_run_report

#: Where the Fact sheet file waits, beside itself in the Client folder, while the last date is
#: run again without it. Found there at the start of a run or of starting over, it is put back.
MOVED_ASIDE = f"{FACT_SHEET_FILE}.moved-aside"


@dataclass(frozen=True)
class Simulation:
    """Where the walk-through of a Client's inbox dates stands."""

    #: The date of every inbox folder the Client has, oldest first.
    dates: tuple[date, ...]
    #: The earliest inbox date with no completed run. None when every one has been run.
    next_date: date | None
    #: The date a run started here is going for, if one is.
    running: date | None = None


def read_simulation(client_folder: Path) -> Simulation:
    """The Client's inbox dates, which is next, and the date of any run going."""
    dates = read_inbox_dates(client_folder)
    with open_memory(client_folder) as memory:
        completed = {run.run_date for run in memory.runs() if run.status is RunStatus.COMPLETED}
    next_date = next((day for day in dates if day not in completed), None)
    with _guard:
        going = _going.get(client_folder.resolve())
    return Simulation(dates=dates, next_date=next_date, running=going.run_date if going else None)


def run_next_date(
    client_folder: Path, model: Model, handoff_opener: HandOffOpener | None = None
) -> RunResult:
    """Run the Client's next inbox date through ``run_day``, as the command line runs a date.

    Refused, with the reason, when every inbox date has been run, or while a run or starting
    over is going.
    """
    with _one_at_a_time(client_folder) as going:
        _put_back_fact_sheet(client_folder)
        simulation = read_simulation(client_folder)
        if simulation.next_date is None:
            raise RefusedError(_every_date_run(simulation))
        going.run(simulation.next_date)
        return _run_and_report(client_folder, simulation.next_date, model, handoff_opener)


def run_again_without_fact_sheet(client_folder: Path) -> RunResult:
    """Run the Client's last inbox date again with its Fact sheet file moved aside, for that
    run only: the brief's Run 3. The run stops with its alert and the error status before any
    model call, so none is needed, and memory, the queue and the Outbox are unchanged apart from
    the stopped run, exactly as from the command line. The file is put back afterwards, whatever
    happens.

    Refused, with the reason, until every inbox date has been run, or while a run or starting
    over is going.
    """
    with _one_at_a_time(client_folder) as going:
        _put_back_fact_sheet(client_folder)
        simulation = read_simulation(client_folder)
        if not simulation.dates:
            raise RefusedError(_every_date_run(simulation))
        if simulation.next_date is not None:
            raise RefusedError(
                f"Run every inbox date first; {simulation.next_date.isoformat()} is next"
            )
        last = simulation.dates[-1]
        going.run(last)
        fact_sheet = client_folder / FACT_SHEET_FILE
        aside = client_folder / MOVED_ASIDE
        # A Fact sheet that is missing already has nothing to move aside or put back.
        moved = fact_sheet.exists()
        if moved:
            fact_sheet.rename(aside)
        try:
            return _run_and_report(client_folder, last, _NO_MODEL, None)
        finally:
            if moved:
                aside.replace(fact_sheet)


def start_over(client_folder: Path) -> None:
    """Clear what the runs wrote into the Client folder, so the walk-through can be shown again:
    its memory, its Outbox file, its alerts and its run reports. The Client's input files (rules,
    identity, Skill, Fact sheet, do-not-contact list, inboxes) are never changed.

    Refused, with the reason, while a run is going, or when memory cannot be cleared, such as
    while another program has it open; then nothing is cleared.
    """
    with _one_at_a_time(client_folder, starting_over=True):
        _put_back_fact_sheet(client_folder)
        database = client_folder / DATABASE_FILE
        # Memory first: if it cannot go, nothing else has gone either.
        try:
            database.unlink(missing_ok=True)
        except OSError as error:
            raise RefusedError(
                f"Memory could not be cleared ({error.strerror}); try again"
            ) from None
        for leftover in client_folder.glob(f"{DATABASE_FILE}-*"):
            leftover.unlink(missing_ok=True)
        (client_folder / OUTBOX_FILE).unlink(missing_ok=True)
        shutil.rmtree(client_folder / ALERTS_DIR, ignore_errors=True)
        shutil.rmtree(client_folder / REPORTS_DIR, ignore_errors=True)


class _NoModel:
    """The model of a run without its Fact sheet: it stops before asking one."""

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        raise ModelError("a run without its Fact sheet asks no model", role=request.role)


_NO_MODEL = _NoModel()


def _run_and_report(
    client_folder: Path, run_date: date, model: Model, handoff_opener: HandOffOpener | None
) -> RunResult:
    """Run a date through ``run_day`` and save its report in the Client's reports folder."""
    result = run_day(client_folder, run_date, model, handoff_opener)
    write_run_report(client_folder, result)
    return result


@dataclass
class _Going:
    """What is going for a Client: a run, with its date once known, or starting over."""

    starting_over: bool
    run_date: date | None = None

    def run(self, run_date: date) -> None:
        self.run_date = run_date

    def __str__(self) -> str:
        if self.starting_over:
            return "Starting over"
        if self.run_date is None:
            return "A run"
        return f"The run of {self.run_date.isoformat()}"


#: What is going for each Client folder in this process, by its resolved path.
_going: dict[Path, _Going] = {}
_guard = threading.Lock()


@contextmanager
def _one_at_a_time(client_folder: Path, *, starting_over: bool = False) -> Iterator[_Going]:
    """Hold the Client for one run or one start-over, refusing any other while it lasts."""
    key = client_folder.resolve()
    with _guard:
        if (going := _going.get(key)) is not None:
            raise RefusedError(f"{going} is still going; wait until it ends")
        going = _going[key] = _Going(starting_over)
    try:
        yield going
    finally:
        with _guard:
            del _going[key]


def _put_back_fact_sheet(client_folder: Path) -> None:
    """Put back a Fact sheet that a run without it left moved aside, as a crash in that run
    would. With another Fact sheet in its place, which to keep is a person's call: refused."""
    aside = client_folder / MOVED_ASIDE
    if not aside.exists():
        return
    fact_sheet = client_folder / FACT_SHEET_FILE
    if fact_sheet.exists():
        raise RefusedError(
            f"A Fact sheet moved aside by an earlier run is still at {aside}, and there is "
            f"another at {fact_sheet}: keep the right one, delete the other, and try again"
        )
    aside.rename(fact_sheet)


def _every_date_run(simulation: Simulation) -> str:
    if not simulation.dates:
        return "The Client has no inbox dates to run"
    return f"Every inbox date has been run; the last was {simulation.dates[-1].isoformat()}"
