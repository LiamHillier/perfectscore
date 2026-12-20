# Dashboard design

The dashboard follows this design:

**[Partner outreach dashboard](https://claude.ai/artifact/Dwbc58TNxiXNooi4eh7oHw#page-dcb81aee8d83)**

The link is the source of truth. The design may change, so always open the live version; do not copy its files or screenshots into this repo.

## What it covers

One canvas with two pages (as of 2026-12-20). Build from the first page, **Dashboard**. It has a board for each of the three screens, and six boards showing other states of two of them:

| Board | File in the artifact | Built in |
|---|---|---|
| Threads | `project/Main.dc.html` | Issues 12 and 13 |
| Runs | `project/Runs.dc.html` | Issue 13 |
| Setup | `project/Setup.dc.html` | Issue 16 |
| Threads: a Hand-off answered with Guidance | `project/ThreadsAnswered.dc.html` | Issue 13 |
| Threads: a Hand-off with no Draft | `project/ThreadsHandOffOnly.dc.html` | Issue 13 |
| Threads: the Outbox | `project/ThreadsOutbox.dc.html` | Issue 12 |
| Threads: a Draft that failed a check | `project/ThreadsFailedDraft.dc.html` | Issue 13 |
| Runs: a run that stopped | `project/RunsStopped.dc.html` | Issue 13 |
| Runs: completed with deferred items | `project/RunsDeferred.dc.html` | Issue 13 |

The Threads and Runs boards are clickable: press Play, then use the filters, pick a row, approve or reject a Draft, close a Hand-off, or pick a run. Drafting from a Hand-off is not wired up; its result is the "answered with Guidance" board. The other six boards are fixed pictures of one state each.

The Approval queue, the Hand-offs and the Outbox are filters on the Threads list, not screens. A decision is a row on the Runs screen.

Some example data is made up or left open, and none of it is in the brief's answer key: the failed check, the deferred item, the Guidance and the reply written from it, every approval time, and the bracketed placeholders (tokens, cost, the Skill's name, the promise wording).

The second page, **Earlier six-screen version**, holds the five boards the three screens replaced (Approval queue, Decisions, Hand-offs, Thread, Runs). They are superseded and kept only for reference. Do not build from them.

The design sets layout and look. The spec (`.scratch/partner-outreach/spec.md`) still sets behaviour and stack. If the two disagree, raise it instead of picking one.

## Reading it

- The artifact is private to its owner, so the link only opens when signed in as them.
- Agents: read it with the claude-artifacts tools (`list_files`, then `read_file` on the board files above), not a web fetch. `project/canvas.json` lists every board and the page it is on. Read it fresh at the start of dashboard work.
