# 19: Simulating the days from the dashboard

Read first: the spec (`.scratch/partner-outreach/spec.md`, the section "Simulating the days", and "Failure"), `GLOSSARY.md`, and `docs/reference/brief.md` (the three runs).

Design: the design has no simulation control. Draw it in the top bar in the design's style, next to the latest run's date and status.

**What to build:** The owner walks the client through the brief's three runs from the dashboard. A control in the top bar runs the Client's next inbox date with the real model, shows Run 3 with the Fact sheet moved aside, and starts the walk-through over.

**Blocked by:** 13, 18

**Status:** resolved

- [x] One core function lists the Client's inbox dates and says which is next: the earliest date with no completed run
- [x] "Run <date>" runs the next date through the same core function as the command line, with the real model from the environment file; the run date is the inbox folder's date, never the clock
- [x] When every inbox date has been run, the control offers "Run <last date> again without the Fact sheet": the Fact sheet file is moved aside for that run only and put back afterwards whatever happens; the run stops with its alert and the error status, and memory, the queue and the Outbox are unchanged apart from the stopped run, exactly as from the command line
- [x] "Start over" asks for confirmation (the confirmation dialog from ticket 18), then clears the Client's memory, its Outbox file and its alerts; the Client's input files (rules, identity, Skill, Fact sheet, do-not-contact list, inboxes) are never changed
- [x] One run at a time: a second run or start-over while a run is going is refused with a reason
- [x] While a run is going the control says which date is running and the other actions wait; when it ends the Runs screen opens on that run, and every screen's data is refreshed
- [x] A missing API key or model setting, or any run failure, shows its reason beside the control; nothing else changes
- [x] API: write endpoints for run-next, run-again-without-the-Fact-sheet and start-over, each for a named Client; they call the core's public interface and hold no logic of their own; the test that lists the allowed write endpoints is updated to include them
- [x] Nothing is specific to Perfect Score: the control works from whatever inbox dates the Client folder holds; the second Client's two days run the same way
- [x] Tests with the fake model through the core and the API: the next date advances Day 1, Day 2, then offers the run without the Fact sheet; that run stops with its alert and the Fact sheet file is back afterwards, even when the run raises; start-over clears memory and the Outbox file and leaves every input file byte-identical; a second run while one is going is refused; the screen's smoke test covers the control
- [x] The built files are rebuilt and committed
- [x] The README says how to walk a client through the three runs from the dashboard

## Comments

**2026-12-20, from Liam.** "In the demo when I show it to the client, we need to manually run Day 1 via a button simulation and so on, so he can see what's happening." Asked whether this should be a separate demo mode or part of the dashboard, he said "This whole thing is a trial/demo so yes add a simulation button", and chose the real model over the scripted fake. The spec's rule that no endpoint starts a run was replaced by the section "Simulating the days". Decisions taken without asking, to be overruled if wrong: the control is on every screen of `serve`, not a separate command; it offers Run 3 (the Fact sheet moved aside) and "Start over"; the person still approves between days on the Threads screen; there is no live progress per item, only "Running <date>" until the run ends.

Resolved on the `partner-outreach` integration branch: merged in `818ec10`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
