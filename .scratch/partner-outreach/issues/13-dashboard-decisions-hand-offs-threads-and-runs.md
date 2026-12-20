# 13: Dashboard: Hand-offs in Threads, and the Runs screen

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

Design: follow the Threads and Runs boards and their state boards in the linked design (`docs/reference/dashboard-design.md`): a Hand-off answered with Guidance, a Hand-off with no Draft, a Draft that failed a check, a run that stopped, and a run completed with deferred items. Read the live version; it may have changed.

**What to build:** Two things. Hand-offs appear inside their Thread on the Threads screen from ticket 12, where a person answers one with Guidance or closes it. And the Runs screen: every run, and for the run picked, what it decided and why and what it cost.

**Blocked by:** 06, 08, 12, 15

**Status:** resolved

Hand-offs in Threads:

- [x] An open Hand-off is shown in its Thread, after the reply it came from and above any waiting Draft, with its one-line summary, what caused it (its Hand-off topic where there is one, stored in tickets 04 and 08) and a sentence saying why it came to a person
- [x] The list gains the Hand-offs filter and its count, and a pill on each row naming the topic. Hand-offs counts every Thread with an open Hand-off that no waiting Draft was written from; Needs you now counts a Draft waiting or such a Hand-off
- [x] The uncovered question is highlighted inside the reply, using the quoted words stored on the Hand-off (ticket 08), only when they are found in the reply word for word; otherwise nothing is highlighted
- [x] An open Hand-off has one text box and two actions. The first sends the text as Guidance to the core function from ticket 15: it reads "Draft a reply from this", "Rewrite the Draft with this" when a Draft is already waiting on the Thread, or "Draft again from this" under a failed Draft. The second, "Close without an email", resolves the Hand-off with the text as its note. Both need text in the box
- [x] The line above the actions says what will happen: when a Draft is already waiting for the Thread, that it is rewritten to include the answer so the Business gets one email; otherwise, that a reply is drafted, checked like any Draft, and waits for approval
- [x] After a Draft is written from Guidance, the Thread follows the board "Threads: a Hand-off answered with Guidance": the Guidance is shown above the Draft as the person's own words, the Draft's "written from" line names the Guidance, and no box is offered until that Draft is approved or rejected. Approving it resolves the Hand-off; rejecting it brings the box back
- [x] A Draft that failed a check is shown in full in its Thread with the check that failed and the reason, marked as not approvable, with its Hand-off beneath it, following the board "Threads: a Draft that failed a check". A second failure after Guidance shows its reason on the same Hand-off, and the Guidance can be changed and tried again
- [x] A refusal (Suppressed Business, missing Fact sheet) or a model error shows its reason beside the actions
- [x] A Suppressed Business's Thread shows the Stop after the reply that caused it and offers no action
- [x] States no board draws use the design's neutral pill and existing layouts: a withdrawn Draft and a rejected Draft inside a Thread, a Hand-off for a Prospect (no reply shown; the first action reads "Draft the first email from this"), and a resolved Hand-off with its note
- [x] API: the Threads list and the Thread read carry each open Hand-off; write endpoints for resolve and for draft from a Hand-off (which reads the clock and passes the time to the core), all over the core's public interface

Runs:

- [x] A list of every run: its date, status, the Prospects and replies it read, its counts by outcome, tokens and cost. The line under each date is composed from stored counts (for example "14 Prospects, 0 replies"), and a repeat run of a date says which run of that date it is; no label is stored
- [x] The latest run is picked on arrival; picking another shows it below the list
- [x] For the run picked: a figure per outcome, and one row per Prospect, reply or Fact change with its outcome, rule and one-line reason. Selecting a figure shows only that outcome
- [x] A Business name in a decision row opens its Thread, where it has one
- [x] For the run picked: calls, tokens in and out, and cost for each role, with the model used (stored in ticket 06)
- [x] A stopped run shows its alert with the alert file's path, and says that it made no decisions, following the board "Runs: a run that stopped"
- [x] A run that completed with deferred items shows that status, its deferred count, and each deferred item with its role and reason, following the board "Runs: completed with deferred items"
- [x] A withdrawn Draft appears as a decision using the design's neutral pill
- [x] The shell from ticket 12 gains the link to Runs, and the latest run's date and status in the top bar of every screen
- [x] API read endpoints for runs and for one run's decisions, over the core's public interface

Both:

- [x] A field the Client's Prospect list does not have is left out, not invented; nothing on these screens is specific to Perfect Score
- [x] Each screen has a smoke test
- [x] The built files are rebuilt and committed

## Comments

**2026-12-20, design check.** The Decisions, Hand-offs, Thread and Runs boards (as they stood on this date) were read against this ticket and the spec. The points below are places where the design shows something the spec does not provide, or the spec has something the design does not draw. None is decided here; each needs an answer from Liam. The subject line, approval dates, fonts and sidebar questions under ticket 12 apply to these boards too.

1. **Highlighted question.** The Hand-offs board highlights the uncovered question inside the reply's own text. The Decider returns a one-line summary of each uncovered question, not the words it was asked in. Should it also return the quoted words, or does the highlight come off?
2. **States the boards do not draw.** The spec has all of these and no board shows them: a deferred item and the run status "completed with deferred items"; a withdrawn Draft, both as a decision and inside a Thread; a rejected Draft inside a Thread; a Hand-off that carries a failed Draft and its reason; a Hand-off for a Prospect, which has no reply; and a resolved Hand-off with its note.
3. **Links from a decision.** This ticket asks for a decision to link to its Draft, Hand-off or Thread. The Decisions board's rows have no links.
4. **Run labels.** Each run on the Runs board has a line under its date ("Day 1: first list", "Second run of this date"). Nothing stores such a label. What goes there?
5. **Which Businesses have a Thread.** The Thread board lists "6 Businesses contacted". B-15 is Claimed with a first email in the queue, and the queue board gives it an "Open thread" link, but it is not in the list. Does a Claimed Business have a Thread yet?
6. **Latest run in the top bar.** The Runs board says "Latest run stopped" while the other four say "Run of 22 Dec 2026 completed". They were drawn at different moments. This ticket assumes the top bar always shows the latest run; say if that is wrong.

**2026-12-20, answers.** Liam took the recommendation on every point. The spec and the criteria above now say the same.

1. **Highlighted question.** The Decider also returns the words each uncovered question was asked in (ticket 08). The screen highlights them only when they are found in the reply word for word.
2. **States the boards do not draw.** The design gained two boards the same day: "Hand-offs: a Draft that failed a check" and "Runs: completed with deferred items". The others reuse the neutral pill and existing layouts.
3. **Links from a decision.** Kept, on the Business name in each row.
4. **Run labels.** Composed from stored counts; a repeat run says which run of that date it is. No label is stored.
5. **Which Businesses have a Thread.** The list holds every Business with at least one message or a queued Draft, so a Claimed Business is in it as "Draft waiting".
6. **Latest run in the top bar.** Every screen shows the latest run.

**2026-12-20, answering a Hand-off.** Liam asked for a way to resolve a Hand-off from inside it by having a reply drafted from extra text he supplies. That text is now called Guidance (see `GLOSSARY.md`). The core and the `draft` command are ticket 15; this ticket builds the box on the Hand-offs screen. The spec's out-of-scope line about acting on a resolved Hand-off was narrowed to match. Decisions taken without asking, to be overruled if wrong: closing with a note stays as the second choice; a reply typed wholly by hand is out of scope; the reply is a separate email and does not replace a Draft already queued from the same reply; a Draft that fails a check stays on the same Hand-off instead of opening another.

**2026-12-20, one email back per Thread.** This replaces one decision in the entry above. Liam asked for the system to be unified and easy to understand, so a Thread never has two Drafts waiting. Answering a Hand-off while a Draft is already waiting for the same Thread rewrites that Draft to include the answer; the earlier one is withdrawn. If the earlier Draft was already approved, the answer goes as a follow-up. The same rule holds inside a run (ticket 08).

**2026-12-20, three screens.** Liam asked for the dashboard to be simpler while still meeting the brief, and took all six changes offered. The design was redrawn the same day and the spec's Dashboard section now describes it.

1. One list for everything that needs a person. The Approval queue and the Hand-offs are filters on one Threads list, one row per Business. The filters keep the brief's words.
2. One detail view. The Thread holds its waiting Draft and its open Hand-off, each with its action beneath it. The separate queue, Hand-offs and Thread screens are gone.
3. Decisions moved into Runs. Pick a run to see what it decided and why.
4. One text box on a Hand-off with two actions: draft from it, or close without an email.
5. Setup no longer shows the column mapping or the models. The model each role used is on the Runs screen.
6. "How this draft was made" went from seven steps to three lines beside the Draft: why it was drafted, what it was checked against, and what it was written from. A failed check is still shown in full.

The first screen is called Threads, not Inbox as first offered, because the spec already uses "inbox" for the dated input folders. The earlier six boards are kept on the design's second page, marked superseded; do not build from them.

For this ticket that means: there is no Decisions, Hand-offs or Thread screen to build. Hand-offs are built into the Threads screen, decisions into Runs. The list of the Client's Hand-off topics that the old Hand-offs screen carried is on Setup (ticket 16). "Mark resolved" with a second note box became "Close without an email" on the one box. The design also gained a board for a Hand-off answered with Guidance, which the earlier design did not draw.

Resolved on the `partner-outreach` integration branch: merged in `29834cc`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
