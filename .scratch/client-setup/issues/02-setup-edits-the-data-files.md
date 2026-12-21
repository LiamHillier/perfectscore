# 02: Setup edits the data files

Read first: the spec (`.scratch/client-setup/spec.md`, the sections "Writing a Client's files" and "Dashboard"), `GLOSSARY.md`, and `src/outreach/client.py` (the readers a run uses).

Design: the Setup board in the design is read-only. Add Edit to its Fact sheet and never-contact sections, and an inbox days section, in the design's style.

**What to build:** On Setup, a person replaces the Fact sheet or the do-not-contact list by pasting or uploading CSV, and adds an inbox date with its business list, Fact changes and replies. Each save is checked by the readers a run uses and written to the Client's folder.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Core functions write the Fact sheet, the do-not-contact list, and one inbox date's files (any of business list, Fact changes, replies; each can be replaced or removed). Each validates the text with the readers a run uses (the business list with the Client's column mapping) and writes nothing if it fails, giving the same message a run would stop with
- [x] Every write is refused while a run of that Client is going, with the reason
- [x] A change to an inbox date with a completed run is refused with "Already run: Start over first"; a date with no completed run (including one added now) can be changed
- [x] No write touches memory, the Outbox file, alerts or reports
- [x] Setup's Fact sheet and never-contact sections gain Edit: the file's text in a box with Upload to fill it from a file, Save and Cancel; a refused save shows its reason beside the buttons and keeps the text. The Fact sheet in force (with changes applied) still shows as now
- [x] An inbox days section on Setup lists every date with its three files, row counts and whether it has been run; "Add a date" takes a date and the three files (each pasted or uploaded, each optional); each file of a date not yet run can be replaced or removed
- [x] "Add a date" defaults its date to the day after the Client's last inbox date. Nothing limits a Client to two days
- [x] After a save, every screen's data is refreshed, and the simulation control offers a newly added date in date order: a third date added after Day 2 (and after the run without the Fact sheet) is offered as "Run <date>", runs, and its replies answer Threads from Day 1 and Day 2
- [x] API: write endpoints for each, taking the Client's name, holding no logic of their own; the test listing the allowed write endpoints is updated
- [x] Nothing is specific to Perfect Score
- [x] Tests through the core and the API: a saved Fact sheet is what the next run reads; a bad CSV (missing column, more fields than the header, unparseable date in replies) changes no file and gives the run's message; a save during a run is refused; a change to a run date already run is refused; memory and the Outbox file are byte-identical after every write. A Day 3 scenario with the fake model: Day 1, approve all, Day 2, approve all, add Day 3 (a new Prospect, a reply on a Day 2 Thread, a Stop) through the API, run it from the simulation, and its decisions use the Threads' history. Smoke tests for the forms
- [x] The built files are rebuilt and committed; the README's "add a Client or change a rule" section covers it

## Comments

Resolved on the `client-setup` integration branch: merged in `08042f3`. The code-review fixes merged in `50530c5`, and two fixes found in the browser (panes hold what they scroll, so only the panes scroll; a refused save names the file from inside the Client's folder) merged in `1f548bb`. `uv run scripts/check.py` passes on that tree (645 Python tests, 46 dashboard tests).

After the code review: every CSV box (Fact sheet, do-not-contact list, each inbox file) has a table of the rows it saves; a part whose file fails has **Edit as text**; saving the rules also checks the column mapping against every business list on a date not yet run; every save goes through one checked write (a temporary copy read back with the run's readers, then replaced).
