"""Another process holding a Client, for a test of what holds across processes.

    python -m tests.fakes.holder <client folder> <run date>

It holds the Client for a run of that date and says ``held`` on its standard output. It lets go
when its standard input ends; told ``die``, it dies at once without letting go, as a process that
crashes or is killed does.
"""

import os
import sys
from datetime import date
from pathlib import Path

from outreach.lock import Holding, hold


def main(client_folder: str, run_date: str) -> None:
    with hold(Path(client_folder), Holding.RUN) as held:
        held.run(date.fromisoformat(run_date))
        sys.stdout.write("held\n")
        sys.stdout.flush()
        if sys.stdin.readline() == "die\n":
            os._exit(1)  # no block ends, no file is closed: the operating system lets go


if __name__ == "__main__":
    main(*sys.argv[1:])
