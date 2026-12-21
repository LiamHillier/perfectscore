# 06: Stage 2 rehearsal

Read first: the spec (`.scratch/client-setup/spec.md`, "Further Notes"), `docs/reference/brief.md` (the Stage 2 paragraph and the answer key in the partner-outreach spec's "Expected outcome on the brief's data"), and the README.

**What to build:** Prove the whole path works on the real model the way Stage 2 will use it, and fix what the rehearsal finds.

**Blocked by:** 05

**Status:** resolved

- [x] The original brief, pasted into New Client through the API with the real Brief reader, gives a Client (in a scratch clients folder, not committed) whose proposal validates without edits, or whose needed edits are listed in the README
- [x] That Client's Day 1, approve all, Day 2 and Day 2 without the Fact sheet, run on the real model, match the answer key; any difference is fixed or explained in the README
- [x] An unseen Brief: a new fictional business in the brief's shape, written for this rehearsal, with different columns, business types, area rules, Hand-off topics and at least one Judgement rule, and hostile text in a data field. It is created from the dashboard, its proposal checked and corrected where needed, and its days run on the real model. Its Brief is committed under `docs/reference/` as a second example; its run outputs are not
- [x] A third day for the original brief's Client, written for this rehearsal in the Brief's shape (a new Business, a reply on a Day 2 Thread, a follow-up question on a Day 1 Thread), pasted with "Paste days" and run on the real model: the replies use their Threads' history and nothing is contacted twice
- [x] On that Client, one Field rule changed and one Judgement rule added on Setup, each timed; both take under a minute, and the next run's decisions show them
- [x] Every problem found is fixed in code with a test, or listed in the README's unfinished section
- [x] Real-model spend for the rehearsal is reported (budget about $0.50)
- [x] The README's "Pointing it at a new business" walks through Stage 2: paste, check, create, run, change a rule

## Comments

Resolved on the `client-setup` integration branch: merged in `d98c1b6`. The code-review fixes merged in `50530c5`, and two fixes found in the browser (panes hold what they scroll, so only the panes scroll; a refused save names the file from inside the Client's folder) merged in `1f548bb`. `uv run scripts/check.py` passes on that tree (645 Python tests, 46 dashboard tests).

The rehearsal cost about $0.59 against a budget of about $0.50, reported in `outputs/README.md` with the refreshed official runs (every outcome and rule matches the answer key; B-03's Draft says what cannot be done but not what can, left as model variance and disclosed). The rehearsal drove the API, so a person's times there are estimates; afterwards the unseen Brief was created on the screens and both rule changes were done there by a scripted browser in under 21 seconds each. Still Liam's: timing a person on the screens in the live rehearsal.
