"""One thing at a time for each Client: a Client held for one run, one start-over or one change
to its files refuses anything else, naming what is going, whichever process asks; and lets go
when the block ends, or when the process holding it dies. Through the lock's own interface, on a
temporary copy of the Client folder; the other process is a real one."""

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest

from outreach import RefusedError
from outreach.lock import Going, Holding, going, hold
from tests.conftest import REPO

DAY_2 = date(2026, 12, 22)

#: How long a test waits for the other process, in seconds.
PATIENCE = 60.0


def test_while_a_client_is_held_anything_else_is_refused_naming_what_is_going(
    perfect_score: Path,
) -> None:
    for holding, named in (
        (Holding.RUN, "A run"),
        (Holding.START_OVER, "Starting over"),
        (Holding.CHANGE, "Saving a change to the Client's files"),
    ):
        with hold(perfect_score, holding):
            assert going(perfect_score) == Going(holding)
            for other in Holding:
                with pytest.raises(RefusedError) as refused, hold(perfect_score, other):
                    pass
                assert refused.value.reason == f"{named} is still going; wait until it ends"

        assert going(perfect_score) is None


def test_a_run_names_its_date_once_it_is_known(perfect_score: Path) -> None:
    with hold(perfect_score, Holding.RUN) as held:
        held.run(DAY_2)

        assert going(perfect_score) == Going(Holding.RUN, DAY_2)
        with pytest.raises(RefusedError) as refused, hold(perfect_score, Holding.CHANGE):
            pass
        assert refused.value.reason == "The run of 2026-12-22 is still going; wait until it ends"


def test_the_client_is_let_go_when_the_block_ends_however_it_ends(perfect_score: Path) -> None:
    with pytest.raises(OSError), hold(perfect_score, Holding.RUN):
        raise OSError("the run failed")

    assert going(perfect_score) is None
    with hold(perfect_score, Holding.START_OVER):
        assert going(perfect_score) == Going(Holding.START_OVER)


def test_holding_writes_nothing_in_the_client_folder_which_need_not_be_made_yet(
    clients_dir: Path, perfect_score: Path
) -> None:
    before = every_file(perfect_score)
    with hold(perfect_score, Holding.RUN) as held:
        held.run(DAY_2)
        assert every_file(perfect_score) == before

    # New Client holds the folder it is about to make.
    not_made = clients_dir / "not-made-yet"
    with hold(not_made, Holding.CHANGE):
        with pytest.raises(RefusedError), hold(not_made, Holding.CHANGE):
            pass
        assert not not_made.exists()


def test_a_client_held_by_another_process_is_refused_here_until_that_process_dies(
    perfect_score: Path,
) -> None:
    with held_elsewhere(perfect_score, DAY_2) as holder:
        assert going(perfect_score) == Going(Holding.RUN, DAY_2)
        with pytest.raises(RefusedError) as refused, hold(perfect_score, Holding.CHANGE):
            pass
        assert refused.value.reason == "The run of 2026-12-22 is still going; wait until it ends"

        holder.die()

        assert going(perfect_score) is None
        with hold(perfect_score, Holding.START_OVER):
            assert going(perfect_score) == Going(Holding.START_OVER)


class Holder:
    """Another process, holding the Client for a run."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self._process = process

    def die(self) -> None:
        """Make it die at once without letting go, and wait until it has."""
        assert self._process.stdin is not None
        self._process.stdin.write("die\n")
        self._process.stdin.flush()
        self._process.wait(PATIENCE)


@contextmanager
def held_elsewhere(client_folder: Path, run_date: date) -> Iterator[Holder]:
    """Another process holding the Client for a run of ``run_date`` while the block lasts."""
    process = subprocess.Popen(  # noqa: S603 (a fixed command)
        [sys.executable, "-m", "tests.fakes.holder", str(client_folder), run_date.isoformat()],
        cwd=REPO,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        if process.stdout.readline() != "held\n":
            raise AssertionError(f"the other process never held it:\n{process.communicate()[1]}")
        yield Holder(process)
    finally:
        # Its standard input ends: it lets go, if it is still there to.
        try:
            process.communicate(timeout=PATIENCE)
        except subprocess.TimeoutExpired:
            process.kill()
            raise


def every_file(client_folder: Path) -> dict[str, bytes]:
    """Every file in the Client folder, by path, with its bytes."""
    return {
        path.relative_to(client_folder).as_posix(): path.read_bytes()
        for path in sorted(client_folder.rglob("*"))
        if path.is_file()
    }
