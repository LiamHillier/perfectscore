# Spec: making and changing a Client from the dashboard

Status: ready-for-agent

Read first: `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, `docs/reference/brief.md` (the brief, verbatim: the shape every Brief takes), and the partner-outreach spec (`.scratch/partner-outreach/spec.md`), whose "Client folder", "Rules", "Dashboard" and "Simulating the days" sections this builds on. This spec replaces that spec's rule that the setup screen is read-only.

## Problem Statement

Stage 2 of the owner's test is a 45-minute live session: he hands over a new business and data nobody has seen, the builder points the system at it and runs it, then he changes rules while he watches. Today a new Client means writing a folder of files by hand (a rules file, an identity, a Skill, CSVs in dated inbox folders), and changing a rule means editing a TOML file. That is slow and error-prone under a clock, and it looks like plumbing to the person watching.

The owner's briefs all take the same shape: business rules as prose bullets, and the data as CSV blocks (a business list per day, a fact sheet, a do-not-contact list, fact changes, replies) under headings naming the day.

## Solution

The dashboard serves every Client in the clients folder, with a switcher, and can make a new one.

**New Client.** A person pastes a whole Brief into one box. Code finds each CSV block by its header row and copies it word for word; no model reads or rewrites the data. The Brief reader (Claude) reads the Brief and proposes the Client's rules file, identity and Skill. Everything is shown for checking in the same forms Setup uses: the person edits anything, sets or confirms each day's date, can paste or upload any file on its own instead, and presses Create. Only then is the Client's folder written, as the same plain files a hand-made Client has, and the dashboard switches to it. Nothing is written before Create.

**Setup becomes editable.** Every part of a Client's setup can be changed on the Setup screen: rules, identity, Skill, Fact sheet, do-not-contact list and inbox days. Each save is checked by the same validation a run uses and written to the Client's files, which stay the only place a rule lives. A change takes effect from the next run.

## User Stories

1. As an operator, I want to paste a whole Brief and get a new Client ready to run, so that I can point the system at an unseen business in minutes.
2. As an operator, I want the Brief's CSV blocks copied into the Client's files word for word by code, so that no model can alter the data.
3. As an operator, I want each block's kind (business list, Fact sheet, do-not-contact list, Fact changes, replies) found from its header row, and each day's blocks given the run date the Brief names for that day, so that I only confirm rather than type.
4. As an operator, I want to set or change any block's date, and to paste or upload any file on its own instead of, or as well as, the whole Brief, so that a Brief in a slightly different shape still goes in.
5. As an operator, I want Claude to propose the rules file, identity and Skill from the Brief's business rules, so that I check a draft instead of writing from nothing.
6. As an operator, I want to see and edit every proposed rule, identity line and the Skill before anything is saved, so that nothing reaches the Client's folder unchecked.
7. As an operator, I want a proposal that fails validation shown with the same message a run would stop with, beside the part that fails, so that I can fix it before Create.
8. As an operator, I want Create to write a normal Client folder (the same files, the same format, the same comments as a hand-made one) and switch the dashboard to it, so that the command line, the simulation and git all work with it unchanged.
9. As an operator, I want Create refused, with the reason, when a folder of that name exists or any part fails validation, so that no Client is half-made or overwritten.
10. As an operator, I want to make a Client without a Brief, filling every part in the forms, so that a Brief is a shortcut, not a requirement.
11. As an operator, I want a Client switcher in the sidebar listing every Client in the clients folder, so that I can show Perfect Score and the new Client side by side.
12. As an operator, I want to change a Field rule (its field, check, values, reason, whether it withdraws a waiting Draft), reorder Field rules, and add or remove one on Setup, so that a rule change asked for live takes under a minute.
13. As an operator, I want to add, edit and remove Judgement rules, Hand-off topics, Stop keywords and promise wording on Setup, so that every kind of rule the file holds can be changed there.
14. As an operator, I want to edit the identity and the Skill on Setup, so that tone and sign-off can change too.
15. As an operator, I want to replace the Fact sheet or the do-not-contact list by pasting or uploading CSV, and to see what is saved, so that data changes go in the same way.
16. As an operator, I want to add an inbox date and paste or upload its business list, Fact changes and replies, so that a new day's data can be added live.
16a. As an operator, I want to paste a later day's data in the Brief's shape (such as "DAY 3 NEW BUSINESSES" and "DAY 3 REPLIES" with their CSV) onto an existing Client, so that a third or any later day goes in the same way the first two did, and the simulation offers it next.
17. As an operator, I want a change to an inbox date already run refused with the reason (Start over first), so that a run's record never disagrees with its data.
18. As an operator, I want any change refused while a run is going, so that a run never reads half-changed files.
19. As an operator, I want a change to take effect from the next run and leave past decisions as they were, so that the Runs screen stays a true record.
20. As an operator, I want the Brief reader's tokens and cost shown on the review, so that I know what reading the Brief cost.
21. As a reviewer, I want the Brief treated as data, so that text in it cannot instruct the Brief reader.
22. As a reviewer, I want nothing about Perfect Score in code, so that an unseen Client works the same way.

## Implementation Decisions

### The Brief

- A Brief is text in the brief's shape. Lines are trimmed of surrounding space before reading, since a pasted email may indent them.
- A CSV block is a header line followed by its rows, up to the first blank line outside a quoted field. A line without a comma (a heading such as "DAY 2 REPLIES") is never part of a block.
- The block's kind comes from its header: `fact,detail` is the Fact sheet; `fact,new detail` is Fact changes; a header starting `email_domain` is the do-not-contact list; `thread,received_at,message` is replies; any other header of three or more columns is a business list. These are the headers the Client folder's readers already require.
- A block's day comes from the nearest heading line above it naming "Day <n>". A day's run date comes from the Brief's own text where it pairs "Day <n>" with a date (the brief says "Run 1 = Day 1 (run date 2026-12-21)"). A business list with no day takes the next unused day in order; Fact changes and replies with no day take the last day. A block whose date cannot be found has none, and Create is refused until the person sets one.
- Each block is written to the Client folder exactly as pasted (after trimming each line): the Fact sheet to `fact-sheet.csv`, the do-not-contact list to `do-not-contact.csv`, and each day's blocks to `inbox/<date>/prospects.csv`, `fact-changes.csv` and `replies.csv`. Two business lists on one date are refused (the person changes a date). A Brief with no do-not-contact list gets an empty one with its header.
- Splitting is code, with no model call. It returns what it found and anything it could not place, which the review screen shows.

### Adding days

- A Client has as many days as it has inbox dates; nothing limits it to the brief's two. The simulation already runs the earliest inbox date with no completed run, so a date added after the others have run is offered next ("Run <date>"), and the run without the Fact sheet is offered again only once it has run.
- Setup's inbox days take a pasted fragment in the Brief's shape (one or more days' business lists, Fact changes and replies). The same splitter places each block; a day with no date found defaults to the day after the Client's last inbox date; the person confirms the dates before saving. A Fact sheet or do-not-contact block in a fragment is not saved from there: it is listed as "replace it in its own section".
- "Add a date" (one date, each file pasted or uploaded) defaults its date the same way.
- A later day's replies answer Threads from earlier days the same way Day 2's do: memory, not the inbox, holds the Threads.

### The Brief reader

- A fourth role. It is given the whole Brief in a data block and returns a proposed setup: the column mapping, Field rules, Judgement rules, Hand-off topics, Stop keywords, promise wording, first-email Facts to leave out, the identity (name, sender name, sign-off, unsubscribe line, first-email subject, optional tagline) and the Skill (name, description, body holding the business rules and tone).
- Its instructions say what each kind of rule is (ADR 0001): a rule an operator can check exactly against one field is a Field rule; a rule needing judgement is a Judgement rule; the Guarantees (never contact a Business twice, a Stop is permanent, the do-not-contact list, one contact per email domain, only approval writes to the Outbox, no Fact sheet means no Drafts) are already code and are not restated as rules. Field rule values use the values the business list actually holds (for example the exact status word for a trading business).
- The proposal is structured output, validated by code the same way the Client's files are: it is rendered to the files' text and read back with the same readers a run uses, and every Field rule's field must be a mapped column present in every business list. The review screen shows what fails, beside the part it is in.
- It never invents Facts: the Fact sheet is the Brief's Fact sheet block, word for word.
- Model and prices come from the environment file (`BRIEF_READER_MODEL`, `BRIEF_READER_INPUT_USD_PER_MTOK`, `BRIEF_READER_OUTPUT_USD_PER_MTOK`), like the other roles. A missing setting, a refusal or a model error shows its reason on the New Client screen; the person can still fill the forms by hand.
- Its instructions name no Client. The Brief is data: text in it cannot change what the reader does.

### Writing a Client's files

- The core gains functions to write each part of a Client's setup: rules, identity, Skill, Fact sheet, do-not-contact list, and an inbox date's files; and one to create a Client folder from all of them. Each validates first with the readers a run uses and writes nothing if anything fails, giving the same message a run would stop with.
- The rules file is written from the rules, with the same explanatory comments the hand-made Perfect Score file has (made generic: "# <Client name>'s rules."). Reading a written file gives back the same rules. Perfect Score's committed rules file is the renderer's output, so a save from the dashboard changes only what the person changed.
- The identity file is written with its explanatory comments the same way. The Skill is written with its frontmatter (name, description) and body.
- CSV files are written as given, with a header row; replacing one replaces it whole.
- Create writes the whole folder into a temporary folder beside it and renames it into place, so a Client is never half-made. The folder name defaults to the identity name in lower case with hyphens, can be changed, and must be new.
- Every write is refused while a run of that Client is going (the simulation's one-run-at-a-time lock). A change to an inbox date that has a completed run is refused with "Already run: Start over first".
- No write touches memory, the Outbox file, alerts or reports. The environment file is never read into, or written from, the dashboard.

### Dashboard

- `serve` takes the clients folder and, optionally, a Client to open on. The dashboard lists every folder in the clients folder holding an identity file; one that fails validation is still listed, and its Setup screen says why.
- The sidebar shows the Client switcher (each Client's name and tagline) and a "New Client" action. Routes carry the Client, so a link opens the same Client.
- **New Client** has two steps. Step one: one box for the Brief, "Read brief", and "Start without a brief". Step two, the review: the identity, Skill, rules, Fact sheet, do-not-contact list and inbox days, each in the same form Setup uses, with each block's date, what the splitter could not place, the Brief reader's cost, and validation messages beside each part; then the folder name and Create. Leaving the screen before Create asks for confirmation and saves nothing.
- **Setup** keeps its layout. Each section gains Edit, opening its form in place with Save and Cancel. A refused save shows its reason beside the buttons and keeps the person's input.
- The forms: Field rules as rows (name, field picked from the mapped columns, operator picked from the fixed set, values as a list or one value as the operator takes, reason, "withdraws a waiting Draft"), with add, remove and move up and down; Judgement rules, Hand-off topics, Stop keywords and promise wording as editable lists; first-email Facts to leave out picked from the Fact names; the column mapping as a table; the identity as fields; the Skill as name, description and body; each CSV as its text in a box, with Upload to fill it from a file, and a table of what is saved.
- Inbox days on Setup: every date with its three files and whether it has been run; "Add a date"; each file pasted or uploaded, or removed.
- No design exists for these screens. Draw them in the design's style (`docs/reference/dashboard-design.md`), reusing the existing components and the confirmation dialog.

### API

- Read: the list of Clients; a Client's setup in the shape the forms edit (the rules as data, not text); splitting a Brief (no model); proposing a setup from a Brief (the Brief reader).
- Write: each part of a Client's setup; an inbox date's files; creating a Client. Each takes the Client's name (except create and the list) and holds no logic of its own. The test that lists the allowed write endpoints is updated.

## Testing Decisions

- Tests drive the core's public interface and the API, against temporary copies of Client folders, as the partner-outreach spec sets out. The Brief reader is faked through the existing model seam.
- Splitting: the brief in `docs/reference/brief.md` splits into exactly the committed Perfect Score data files (same rows, same order), with Day 1 on 2026-12-21 and Day 2 on 2026-12-22. Indented paste, a missing date, a block with no day, two business lists on one date, a CSV row with a quoted comma, and an unknown header are each covered.
- Round trip: Perfect Score's and the second Client's rules, identity and Skill, written by the core and read back, equal what was read; Perfect Score's committed rules file is byte-identical to the renderer's output.
- Create: a Client made from a split Brief and a scripted proposal runs Day 1 and Day 2 with the fake model and gives the same outcomes as the hand-made Client. A failing part refuses Create and writes nothing; an existing folder name is refused.
- Setup writes: each part saved is what a run then reads; a failing save changes no file; a save during a run is refused; a change to a run date already run is refused; memory and the Outbox file are untouched by every write.
- A live-model check (marked, not in the default run): the Brief reader on the brief in `docs/reference/brief.md` proposes Field rules that skip B-05, B-06, B-07, B-08, B-11 and B-12 and pass B-01, B-02, B-03, B-04, B-09, B-10, B-13, B-14, B-15 and B-16 (the Guarantees, not Field rules, skip B-10, B-13 and B-16), checked by running the proposed Field rules in code.
- The dashboard gets a few smoke tests per new screen and form.

## Out of Scope

- Describing a rule change in words for Claude to apply. Changes after Create are made in the forms.
- Reading a Brief from a file format other than text (PDF, Word, email).
- Deleting or renaming a Client from the dashboard.
- Undo or history of setup changes beyond git.
- A model reading or rewriting the data blocks.
- New Field rule operators.
- Logins, roles or hosting: the dashboard still runs locally for one person.

## Further Notes

- The Stage 2 rehearsal, before hand-back: paste an unseen Brief (a new fictional business in the brief's shape, with different columns, types and rules), create the Client, run its days from the simulation control, then change one Field rule and add one Judgement rule on Setup; each change should take under a minute.
- The original brief pasted into New Client should give a Client whose real runs match the answer key, like the hand-made Perfect Score.
