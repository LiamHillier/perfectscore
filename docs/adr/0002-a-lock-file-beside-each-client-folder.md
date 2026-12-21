# One at a time across processes: an operating-system lock on a file beside each Client folder

A Client must be held for one run, one start-over or one change to its files at a time, or a run reads files half-changed and two runs decide the same items. The dashboard's server and `outreach run` from a terminal or a schedule are separate processes, so the hold must work between processes, not only inside the server. We hold a Client with an operating-system lock, taken without waiting, on a lock file beside its folder in the clients folder, `.<client>.lock`: `msvcrt.locking` on Windows, `flock` elsewhere, from the standard library. The operating system lets go of it when the holding process ends, even by a crash, so a Client is never left held. While held, the file records what is going (a run and its date, starting over, or a change to its files), so a refusal and the dashboard can name it; when nothing holds the lock, nothing is going, whatever the file still records.

## Considered Options

- **A lock inside the server's process.** What we had. Rejected: it can't see `outreach run`, so a run from the command line and the dashboard's saves or runs went at the same time.
- **The lock file inside the Client folder.** Rejected: New Client must hold a folder before it exists, and every reader and copier of a Client folder (Setup, the candidate folder a change is checked in, Start over, the tests' copies) would have to learn to leave the file out.
- **A file whose existence is the lock, or one naming the holder's process id.** Rejected: a crash leaves it behind, and telling a dead holder from a live one differs on each operating system and is fooled by a reused process id.
- **A third-party file-lock package.** Rejected: the standard library covers both platforms in a few lines, and the record of what is going must stay readable while held, which Windows prevents for any bytes a lock covers. The lock is on a byte well past the record.
- **SQLite's own locking on the Client's memory.** Rejected: Start over deletes memory while holding the Client, and a save holds a Client that may have no memory yet.

## Consequences

A Client is held only as far as the operating system's file locks reach: on one machine, or on a network share that honours them. A second request is refused at once, never queued, so a scheduled `outreach run` that meets a run from the dashboard exits with code 1 and must be run again. The clients folder gains one hidden `.<client>.lock` per Client that has been held; it is never deleted, because deleting a lock file while another process opens it can leave two holders, and git ignores it.
