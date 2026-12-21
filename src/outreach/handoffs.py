"""Hand-offs: opening one, as a run or another agent asks, reading and listing them, and a
person closing one with a note."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from outreach.domain import (
    HandOff,
    HandOffRequest,
    HandOffStatus,
    NotFoundError,
    RefusedError,
)
from outreach.memory import Memory, open_memory
from outreach.own_files import require_client_folder

_log = logging.getLogger(__name__)


class HandOffOpener(Protocol):
    """Opens the Hand-offs a run asks for, in order, once the run's other changes are saved, such
    as through the MCP server. Each it opens is as the core's ``open_handoff`` opens it.

    One that cannot open them all raises HandOffsNotOpenedError saying how many it did open; the
    run then opens the rest directly and logs a warning saying why, so none is lost."""

    def open(self, client_folder: Path, requests: Sequence[HandOffRequest]) -> None: ...


class HandOffsNotOpenedError(Exception):
    """A Hand-off opener opened only the first ``opened`` of the Hand-offs it was given, through
    ``through`` (such as "the MCP server"); ``cause`` says why, in one line."""

    def __init__(self, opened: int, through: str, cause: str) -> None:
        super().__init__(f"opened {opened} through {through}: {cause}")
        self.opened = opened
        self.through = through
        self.cause = cause


def list_handoffs(client_folder: Path) -> list[HandOff]:
    """The open Hand-offs, oldest first, each with any failed Draft it carries, and any Guidance
    given on it with the latest Draft written from it."""
    with open_memory(require_client_folder(client_folder)) as memory:
        return memory.handoffs(HandOffStatus.OPEN)


def read_handoff(client_folder: Path, handoff_id: int) -> HandOff:
    """A Hand-off, open or resolved: a resolved one with its note.

    Raises NotFoundError when there is no such Hand-off.
    """
    with open_memory(require_client_folder(client_folder)) as memory:
        found = memory.handoff(handoff_id)
    if found is None:
        raise NotFoundError(f"there is no Hand-off {handoff_id}")
    return found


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


def open_handoff(client_folder: Path, request: HandOffRequest) -> HandOff:
    """Open a Hand-off: pass something to a person with a one-line summary. It contacts no one
    and changes nothing else: no Business, no Draft, and nothing reaches the Outbox.

    The Hand-off belongs to the Business that has ``request.thread``, and takes its name; on a
    Thread no Business has yet, such as a Prospect's not yet drafted for, it takes
    ``request.business``. Returns the Hand-off as opened.

    Raises RefusedError, opening nothing, for a Hand-off with no summary, or on a Thread no
    Business has with no name for it; NotFoundError for a run or Draft memory does not hold.
    """
    with open_memory(require_client_folder(client_folder)) as memory, memory.transaction():
        opened = memory.handoff(open_in_memory(memory, request))
    assert opened is not None
    return opened


def open_in_memory(memory: Memory, request: HandOffRequest) -> int:
    """Open a Hand-off in memory, as :func:`open_handoff` describes, and return its number. A run
    that opens its own Hand-offs opens them here, so they are opened as the server opens them."""
    if not request.summary.strip():
        raise RefusedError("A Hand-off needs a summary")
    known = next((b for b in memory.businesses().values() if b.thread == request.thread), None)
    name = (request.business or "").strip() if known is None else known.name
    if not name:
        raise RefusedError(
            f"No Business has Thread {request.thread} yet, so a Hand-off on it needs the "
            "Business's name"
        )
    if request.run_id is not None and not memory.has_run(request.run_id):
        raise NotFoundError(f"there is no run {request.run_id}")
    if request.draft_id is not None and memory.draft(request.draft_id) is None:
        raise NotFoundError(f"there is no Draft {request.draft_id}")
    return memory.add_handoff(
        request.run_id,
        request.item_kind,
        request.item_id,
        thread=request.thread,
        business=name,
        cause=request.cause,
        summary=request.summary,
        draft_id=request.draft_id,
        question=request.question,
    )


def completed(request: HandOffRequest) -> HandOffRequest:
    """A Hand-off a run asks for, with nothing left blank that :func:`open_handoff` needs, so the
    server never refuses one: a blank reason, from a model, and a blank name, from a list or a
    reply naming no Thread, say so."""
    name = (request.business or "").strip() or request.thread.strip() or "Unknown"
    if request.summary.strip():
        return replace(request, business=name)
    return replace(request, business=name, summary=f"No reason given ({request.cause})")


def open_through(
    opener: HandOffOpener, client_folder: Path, requests: Sequence[HandOffRequest]
) -> None:
    """Open a run's Hand-offs through the opener. Those it cannot open are opened directly, with
    a warning saying why, so none the run asks for is lost."""
    try:
        opener.open(client_folder, requests)
    except HandOffsNotOpenedError as error:
        rest = requests[error.opened :]
        for request in rest:
            open_handoff(client_folder, request)
        count = f"{len(rest)} Hand-off{'' if len(rest) == 1 else 's'}"
        _log.warning(
            "Could not open %s through %s, so opened them directly: %s",
            count,
            error.through,
            error.cause,
        )
