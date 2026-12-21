"""Running a Client's dates: the one way a date is run, from the command line or the dashboard,
and the dashboard's walk-through of the inbox dates.

A run holds its Client (see ``outreach.lock``) from before it reads anything until its report is
saved, so no other run, no start-over and no change to the Client's files goes meanwhile,
whichever process asks: ``outreach run`` is refused while the dashboard runs the Client, and the
dashboard while ``outreach run`` does. Holding it, the run puts back a Fact sheet that a run
without it left aside when its process died, runs the date through ``run_day``, and saves its
report in the Client's reports folder.

On the dashboard the owner runs the Client's inbox dates in order, then the last date again
without the Fact sheet, then starts the walk-through over. Its run date is always an inbox
folder's date, never the clock.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from outreach.client import erase_written_files, fact_sheet_moved_aside, put_back_fact_sheet
from outreach.domain import RefusedError, RunStatus
from outreach.handoffs import HandOffOpener
from outreach.lock import Holding, going, hold
from outreach.memory import erase_memory, open_memory
from outreach.model import Model, ModelError, ModelReply, ModelRequest
from outreach.own_files import read_inbox_dates, require_client_folder
from outreach.report import RunReport, write_run_report
from outreach.run import RunResult, run_day


@dataclass(frozen=True)
class Simulation:
    """Where the walk-through of a Client's inbox dates stands."""

    #: The date of every inbox folder the Client has, oldest first.
    dates: tuple[date, ...]
    #: The earliest inbox date with no completed run. None when every one has been run.
    next_date: date | None
    #: The date of the run going, if one is, whether the dashboard or the command line started
    #: it.
    running: date | None = None


def read_simulation(client_folder: Path) -> Simulation:
    """The Client's inbox dates, which is next, and the date of any run going."""
    now_going = going(client_folder)
    running = None if now_going is None else now_going.run_date
    return replace(_walk_through(client_folder), running=running)


def run_and_report(
    client_folder: Path,
    run_date: date,
    model: Model,
    handoff_opener: HandOffOpener | None = None,
) -> RunReport:
    """Run the Client's ``run_date`` through ``run_day`` and save its report in the Client's
    reports folder, holding the Client while it lasts: what ``outreach run`` does, and the
    dashboard's runs too. A Fact sheet that a run without it left aside is put back first.

    Raises ClientFolderError when there is no Client folder. Refused, with what is going, while
    another run, starting over or a change to the Client's files is going, from this process or
    another; then nothing is run.
    """
    return _run(client_folder, lambda: run_date, model, handoff_opener)


def run_next_date(
    client_folder: Path, model: Model, handoff_opener: HandOffOpener | None = None
) -> RunResult:
    """Run the Client's next inbox date, as ``run_and_report`` runs a date.

    Refused, with the reason, when every inbox date has been run, or while a run, starting over
    or a change to the Client's files is going.
    """

    def next_date() -> date:
        simulation = _walk_through(client_folder)
        if simulation.next_date is None:
            raise RefusedError(_every_date_run(simulation))
        return simulation.next_date

    return _run(client_folder, next_date, model, handoff_opener).result


def run_again_without_fact_sheet(client_folder: Path) -> RunResult:
    """Run the Client's last inbox date again with its Fact sheet file moved aside, for that
    run only: the brief's Run 3. The run stops with its alert and the error status before any
    model call, so none is needed, and memory, the queue and the Outbox are unchanged apart from
    the stopped run, exactly as from the command line. The file is put back afterwards, whatever
    happens.

    Refused, with the reason, until every inbox date has been run, or while a run, starting
    over or a change to the Client's files is going.
    """

    def last_date() -> date:
        simulation = _walk_through(client_folder)
        if not simulation.dates:
            raise RefusedError(_every_date_run(simulation))
        if simulation.next_date is not None:
            raise RefusedError(
                f"Run every inbox date first; {simulation.next_date.isoformat()} is next"
            )
        return simulation.dates[-1]

    return _run(client_folder, last_date, _NO_MODEL, None, without_fact_sheet=True).result


def start_over(client_folder: Path) -> None:
    """Clear what the runs wrote into the Client folder, so the walk-through can be shown again:
    its memory, its Outbox file, its alerts and its run reports. The Client's input files (rules,
    identity, Skill, Fact sheet, do-not-contact list, inboxes) are never changed.

    Refused, with the reason, while a run or a change to the Client's files is going, or when
    memory cannot be cleared, such as while another program has it open; then nothing is
    cleared.
    """
    with hold(client_folder, Holding.START_OVER):
        put_back_fact_sheet(client_folder)
        # Memory first: if it cannot go, nothing else has gone either.
        try:
            erase_memory(client_folder)
        except OSError as error:
            raise RefusedError(
                f"Memory could not be cleared ({error.strerror}); try again"
            ) from None
        erase_written_files(client_folder)


class _NoModel:
    """The model of a run without its Fact sheet: it stops before asking one."""

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        raise ModelError("a run without its Fact sheet asks no model", role=request.role)


_NO_MODEL = _NoModel()


def _run(
    client_folder: Path,
    run_date: Callable[[], date],
    model: Model,
    handoff_opener: HandOffOpener | None,
    *,
    without_fact_sheet: bool = False,
) -> RunReport:
    """Hold the Client for a run; put back a Fact sheet left aside; run the date ``run_date``
    gives once the Client is held, with the Fact sheet moved aside for the run when
    ``without_fact_sheet``; and save its report."""
    folder = require_client_folder(client_folder)
    with hold(folder, Holding.RUN) as held:
        put_back_fact_sheet(folder)
        chosen = run_date()
        held.run(chosen)
        aside: AbstractContextManager[None] = (
            fact_sheet_moved_aside(folder) if without_fact_sheet else nullcontext()
        )
        with aside:
            result = run_day(folder, chosen, model, handoff_opener)
            return write_run_report(folder, result)


def _walk_through(client_folder: Path) -> Simulation:
    """The Client's inbox dates and which is next."""
    dates = read_inbox_dates(client_folder)
    with open_memory(client_folder) as memory:
        completed = {run.run_date for run in memory.runs() if run.status is RunStatus.COMPLETED}
    next_date = next((day for day in dates if day not in completed), None)
    return Simulation(dates=dates, next_date=next_date)


def _every_date_run(simulation: Simulation) -> str:
    if not simulation.dates:
        return "The Client has no inbox dates to run"
    return f"Every inbox date has been run; the last was {simulation.dates[-1].isoformat()}"
