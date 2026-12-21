"""One thing at a time for each Client: one run, one start-over or one change to its files.

Whatever holds a Client holds it for the length of a block, and anything else asked for meanwhile
is refused with what is going ("The run of 2026-12-22 is still going; wait until it ends"),
whichever process asks: ``outreach run`` on the command line, and the dashboard's server with its
runs and saves, hold the same lock. This module is beneath everything that runs a Client or
changes its files, and depends on none of it.

The lock is the operating system's, on a lock file beside the Client folder in its clients
folder, named ``.<client>.lock`` (see docs/adr/0002-a-lock-file-beside-each-client-folder.md).
It is taken without waiting, let go when the block ends however it ends, and let go by the
operating system when the process holding it dies, so a crash never leaves a Client held. While
held, the file records what is going, so a refusal, and the dashboard, can name it; when nothing
holds the lock, nothing is going, whatever the file still records. The file is never removed,
and nothing inside the Client folder is touched, so a Client folder not made yet can be held
too, as New Client holds the folder it makes.
"""

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from outreach.domain import RefusedError

if sys.platform == "win32":
    import msvcrt

    #: Windows stops every other handle reading the bytes a lock covers, so the byte locked is
    #: one well past the record, which stays readable.
    _LOCKED_BYTE = 1 << 20
    _OPEN = os.O_RDWR | os.O_BINARY

    def _try_lock(fd: int) -> bool:
        os.lseek(fd, _LOCKED_BYTE, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, _LOCKED_BYTE, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    _OPEN = os.O_RDWR

    # flock, not lockf: its lock belongs to the open file, so a second open in the same process
    # is refused too, and closing it never lets go of the first.
    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class Holding(StrEnum):
    """What holds a Client while it lasts."""

    RUN = "run"
    START_OVER = "start over"
    CHANGE = "change to its files"


@dataclass(frozen=True)
class Going:
    """What holds a Client: a run, with its date once known; starting over; or a change to its
    files. As text, it names it as a refusal does."""

    holding: Holding
    run_date: date | None = None

    def __str__(self) -> str:
        if self.holding is Holding.START_OVER:
            return "Starting over"
        if self.holding is Holding.CHANGE:
            return "Saving a change to the Client's files"
        return "A run" if self.run_date is None else f"The run of {self.run_date.isoformat()}"


class Held:
    """A Client held, for the length of a block."""

    def __init__(self, fd: int, going: Going) -> None:
        self._fd = fd
        _record(fd, going)

    def run(self, run_date: date) -> None:
        """Name the date of the run holding the Client, once it is known."""
        _record(self._fd, Going(Holding.RUN, run_date))


@contextmanager
def hold(client_folder: Path, holding: Holding) -> Iterator[Held]:
    """Hold the Client for one run, one start-over or one change to its files while the block
    lasts, and let go when it ends, however it ends.

    Refused, with what is going, while anything else holds the Client, from this process or
    another. The Client folder need not be there yet; the folder it would be in must be.
    """
    fd = os.open(_lock_file(client_folder), _OPEN | os.O_CREAT, 0o644)
    try:
        if not _try_lock(fd):
            named = _recorded(fd) or "A run or a change to the Client's files"
            raise RefusedError(f"{named} is still going; wait until it ends")
        try:
            yield Held(fd, Going(holding))
        finally:
            try:
                _record(fd, None)
            finally:
                _unlock(fd)
    finally:
        os.close(fd)


@contextmanager
def changing_files(client_folder: Path) -> Iterator[None]:
    """Hold the Client while its own files change, so a run never reads them half-changed:
    refused, with what is going, while a run, starting over or another change holds it, and
    each of those asked for meanwhile is refused in turn."""
    with hold(client_folder, Holding.CHANGE):
        yield


def going(client_folder: Path) -> Going | None:
    """What holds the Client now, from this process or another; None when nothing does. A
    holder whose process died holds nothing, whatever it recorded."""
    try:
        fd = os.open(_lock_file(client_folder), _OPEN)
    except FileNotFoundError:
        return None
    try:
        recorded = _recorded(fd)
        if recorded is None or not _try_lock(fd):
            return recorded
        # What recorded it has died: clear the record, so the next look need not lock.
        try:
            _record(fd, None)
        finally:
            _unlock(fd)
        return None
    finally:
        os.close(fd)


def _lock_file(client_folder: Path) -> Path:
    """The Client's lock file: beside its folder, in the folder that holds it."""
    folder = client_folder.resolve()
    return folder.with_name(f".{folder.name}.lock")


def _record(fd: int, going: Going | None) -> None:
    """Record what is going in the lock file, or clear it. Only the holder writes it."""
    text = b""
    if going is not None:
        run_date = None if going.run_date is None else going.run_date.isoformat()
        text = json.dumps({"holding": going.holding, "run_date": run_date}).encode()
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, text)
    os.ftruncate(fd, len(text))


#: More than any record is long.
_LONGEST_RECORD = 4096


def _recorded(fd: int) -> Going | None:
    """What the lock file records as going; None when it records nothing, or nothing it can
    name."""
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        record = json.loads(os.read(fd, _LONGEST_RECORD))
        run_date = None if record["run_date"] is None else date.fromisoformat(record["run_date"])
        return Going(Holding(record["holding"]), run_date)
    except ValueError, TypeError, KeyError:
        return None
