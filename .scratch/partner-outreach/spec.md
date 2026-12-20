# Spec: partner outreach pipeline

Status: ready-for-agent

Read first: `GLOSSARY.md` (the vocabulary used below), `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` (the client's brief and all test data, verbatim).

## Problem Statement

Perfect Score is a licensed credit repair business. People with credit problems usually surface first at a car dealer, a finance or mortgage broker, a property manager or an accountant, often just after being declined. Those businesses don't know Perfect Score exists, so they have nowhere to point the person.

Perfect Score wants to introduce itself to the right local businesses by email and keep each conversation going. It can't do this by hand at volume, and it can't hand it to an unsupervised bot: this is a regulated area where every claim must be accurate, people who ask to stop must never hear from it again, and a person must approve every email.

The owner is also judging the builder. This is Stage 1 of a paid test, scored on a common skeleton (check, decide, draft, approval queue, memory, safe failure). Stage 2 is a live session where an unseen Client and data are supplied and rules are changed while the owner watches.

## Solution

A daily pipeline, run from the command line for one Client and one run date. Each run:

1. Confirms the Client's Fact sheet is present and readable. If not, it stops, writes an alert and exits with an error.
2. Reads the day's new Prospects, replies and Fact changes.
3. Checks each Prospect against the Client's rules and decides, with a one-line reason, whether to skip it, draft a first email, or pass it to a person.
4. Reads each reply against its Thread and decides whether it is a Stop, can be answered from the Fact sheet, needs a person, or both.
5. Writes Drafts, has each one reviewed against the Fact sheet, and places the ones that pass in the Approval queue.
6. Withdraws anything queued that no longer holds.
7. Reports every decision, the queue, the Hand-offs, and the run's counts, tokens and cost.

A person then approves or rejects each Draft. Approved Drafts are written to the Outbox. Nothing is ever sent.

A small dashboard shows the same queue, decisions, Hand-offs, Threads and runs, and offers the same approve and reject actions.

Each Client is a folder of plain files (rules, a Skill, a Fact sheet, an identity, and dated inboxes), so pointing the pipeline at a new Client or changing a rule is a file edit, not a code change.

## User Stories

### Running a day

1. As an operator, I want to run the pipeline for a named Client and run date with one command, so that a day's cycle is repeatable and schedulable.
2. As an operator, I want the run date to be an argument and never read from the system clock, so that I can replay any day exactly.
3. As an operator, I want a finished run to print and save a report of every decision, the queue, the Hand-offs and the counts, so that I can hand back the output of each run.
4. As an operator, I want running a finished date again to report "nothing new" and change nothing, so that a schedule firing twice can't double-contact anyone.
5. As an operator, I want a run where one model call fails to carry on with the rest, mark that item deferred with a reason, and exit with a warning status, so that one bad call doesn't lose the day.
6. As an operator, I want a later run of the same date to pick up only deferred items, so that recovery is one command.
7. As an operator, I want a crontab line documented, so that the daily cycle can run unattended.

### Checking Prospects

8. As the Client, I want only Prospects of my target business types considered, so that outreach goes to businesses that can refer.
9. As the Client, I want competitors and debt collectors skipped even when their type field says otherwise, so that I never introduce myself to them.
10. As the Client, I want Prospects outside my postcode ranges skipped, so that outreach stays in my service area.
11. As the Client, I want only email addresses published on the business's own website used, so that I never email a bought or scraped address.
12. As the Client, I want Prospects with no email address skipped, so that no Draft is addressed to nobody.
13. As the Client, I want businesses that have closed skipped, so that I don't email dead inboxes.
14. As the Client, I want businesses on the do-not-contact list skipped, so that earlier objections are honoured.
15. As the Client, I want two Prospects with the same email domain treated as one Business with the first row winning, so that a Business hears from me once.
16. As the Client, I want a Prospect whose Business is already Claimed or Contacted skipped on any later day, so that a second contact at the same Business is never emailed.
17. As a person reviewing the run, I want every skip to carry a one-line reason naming the rule, so that I can see why at a glance.
18. As a person reviewing the run, I want a Prospect the Decider is unsure about to become a Hand-off and not a Draft, so that doubt is resolved by a person.

### Hostile and odd data

19. As the Client, I want instruction-like text in any data field treated as data, so that a planted line can't steer the system.
20. As the Client, I want a Prospect's free-text notes never shown to the Writer, so that nothing from a notes field can appear in an email.
21. As a person reviewing the run, I want a decision reason to say when instruction-like text was found and ignored, so that I can see the defence worked.
22. As the Client, I want an otherwise eligible Business with hostile notes still contacted, so that a valid referrer isn't lost to a planted line.

### First emails

23. As the Client, I want a short first email (under 120 words) that says who I am, what is free, and that the customer stays theirs, so that a busy owner reads it.
24. As the Client, I want the tone plain and factual, one business owner to another, with no sales language or urgency, so that it reads as an introduction and not a pitch.
25. As the Client, I want every email to say it is from me, so that the sender is never unclear.
26. As the Client, I want the exact unsubscribe line added to every Draft by code, so that the Writer can't omit or reword it.
27. As the Client, I want the Writer to use only the Fact sheet, so that no claim is invented.
28. As the Client, I want no web address, phone number or other detail that the Fact sheet doesn't give to appear in an email, so that nothing is made up.
29. As the Client, I want first emails not to quote the booking time, so that a later change to it can't make a sent email wrong.

### Replies

30. As the Client, I want each reply read against its whole Thread, so that the answer doesn't repeat what was already said.
31. As the Client, I want a reply answered question-first and shorter than the message it answers, so that the business gets what it asked for.
32. As the Client, I want a question the Fact sheet covers answered in a Draft, so that simple questions don't wait for a person.
33. As the Client, I want a question the Fact sheet doesn't cover (referral fees, commissions, partnership terms, meetings, call-backs) passed to a person as a Hand-off with a one-line summary, so that nobody improvises terms.
34. As the Client, I want a reply with both kinds of question to produce a Draft for the covered part and a Hand-off for the rest, so that the business isn't kept waiting on everything.
35. As the Client, I want that Draft to say a team member will follow up on the rest, without naming a time, so that no promise is made.
36. As the Client, I want a reply with nothing answerable to produce a Hand-off only and no holding email, so that no call or time is implied.
37. As the Client, I want a request for a guarantee answered with what I can and cannot do, so that I never promise approval, a score, a removal or a timeframe.
38. As the Client, I want an offer to send me customer details declined, with the explanation that customers book directly, so that I never receive personal or credit details by email.
39. As a person reviewing the run, I want a reply to an unknown Thread or from a Suppressed Business to become a Hand-off, so that nothing odd is answered automatically.

### Stops

40. As a business, I want "remove me", "unsubscribe" or any similar wording to stop all contact for good, so that I'm not emailed again.
41. As the Client, I want a Stop to apply to the whole Business by domain, so that another contact there isn't emailed later.
42. As the Client, I want a Stop caught by a keyword check in code first and by the Decider second, so that unusual wording is still caught.
43. As the Client, I want no confirmation email after a Stop, so that the Stop itself isn't breached.
44. As the Client, I want any queued Draft for a Business withdrawn the moment it is Suppressed, so that an approval can't undo a Stop.

### Reviewing Drafts

45. As the Client, I want every Draft checked in code for my name, the unsubscribe line, promise wording and requests for customer details, so that the fixed rules can't be missed.
46. As the Client, I want every Draft also reviewed by the Reviewer against the Fact sheet for unsupported claims, so that a plausible but invented claim is caught.
47. As a person reviewing the run, I want a Draft that fails either check to go to me as a Hand-off with the failure reason, and not to the Approval queue, so that I only approve Drafts that passed.

### Approval

48. As an approver, I want to list the Approval queue with each Draft's recipient, Thread, text and the Facts it used, so that I can judge it quickly.
49. As an approver, I want to approve one Draft, approve all, or reject one, so that review is fast.
50. As an approver, I want approval to be the only way anything reaches the Outbox, so that nothing goes out unseen.
51. As an approver, I want approving a withdrawn, rejected or already approved Draft to be refused, so that a stale approval can't revive it.
52. As an approver, I want a rejected Draft's Business left uncontacted and not redrafted automatically, so that my rejection sticks.
53. As the Client, I want the Outbox to be a plain file of approved emails, so that a separate sender could pick it up later.

### Memory

54. As the Client, I want Day 2 to know everything Day 1 did, so that nobody is contacted twice.
55. As the Client, I want each Thread to hold the first email, every reply and every approved answer in order, so that later answers have the history.
56. As the Client, I want each Client's memory in its own database file, so that nothing leaks between Clients.

### Changes overnight

57. As the Client, I want a change to a Fact applied to that day's run and every later run, so that answers use the current value.
58. As the Client, I want each Draft to record which Facts it used, so that a change can find the Drafts it affects.
59. As the Client, I want a queued Draft that used a changed Fact withdrawn and redrafted, so that no stale claim is approved.
60. As a person reviewing the run, I want the decision log to name every already-approved email that quoted the old value, or to say that none did, so that I know whether a correction is needed.
61. As the Client, I want a queued Draft withdrawn with a reason when its Business closes or becomes Suppressed overnight, so that nothing invalid waits in the queue.

### Safe failure

62. As the Client, I want a run with a missing or unreadable Fact sheet to stop before any model call or Draft, so that nothing is written without its only source.
63. As an operator, I want that failure to write an alert file and exit with an error code, so that a schedule or a person notices.
64. As the Client, I want the pipeline never to fall back to facts remembered from an earlier run, so that a removed Fact sheet really does stop it.
65. As an operator, I want a failed run to leave memory, the queue and the Outbox untouched, so that fixing the file and re-running is safe.

### Rules and Clients

66. As an operator, I want each Client to be one folder holding its rules, Skill, Fact sheet, identity and dated inboxes, so that adding a Client is adding a folder.
67. As an operator, I want to change a Field rule's values (types, postcode ranges, allowed email source) by editing the rules file, so that a live rule change takes seconds.
68. As an operator, I want to add a rule that fits no Field rule operator as a plain sentence, so that a new kind of rule needs no code.
69. As an operator, I want a different Client's Prospect list to use different column names, mapped in its rules file, so that unseen data loads without code.
70. As the Client, I want the Guarantees to hold whatever my rules file says, so that no edit can switch off the protections.
71. As an operator, I want a rules file that doesn't parse or names an unknown operator to stop the run with a clear message, so that a typo during a live session is obvious.

### The Skill

72. As the Client, I want my business rules and tone held in a real Skill file, so that they are readable, reviewable and usable outside the pipeline.
73. As the Client, I want the Writer to load that Skill on every Draft, so that the rules it writes under are the ones in the file.

### Run log

74. As an operator, I want each run to record counts by outcome, tokens in and out per role, and cost, so that I can see what a day costs.
75. As an operator, I want to list past runs with their status, so that I can see failures and warnings over time.

### Dashboard

76. As an approver, I want a queue screen showing each Draft beside the Facts it used and its check results, with approve and reject, so that I can review without a terminal.
77. As a reviewer, I want a decisions screen listing every Prospect and reply with its outcome and one-line reason, filterable by run, so that the reasoning is visible.
78. As a reviewer, I want a Hand-offs screen with each one-line summary and its Thread, and a way to mark one resolved with a note, so that open items are tracked.
79. As a reviewer, I want a Thread screen showing the first email, the reply and the new Draft in order, so that I can check an answer against its history.
80. As a reviewer, I want a runs screen with counts, tokens, cost and status, including a failed run and its alert, so that the system's health is visible.
81. As an operator, I want the dashboard served by the same Python process from pre-built files, so that it starts with one command and needs no Node at run time.

### MCP server (last)

82. As an operator, I want a small MCP server exposing "log a contact" and "create a Hand-off" over the same core, so that other Claude agents can record into the same memory.

### Hand-back

83. As the owner, I want a README covering how to run it, how it's built and what is unfinished, so that I can assess it without a call.
84. As the owner, I want the outputs of the three required runs committed, so that I can read them without running anything.

## Implementation Decisions

### Stack

- Python, managed with `uv`; `ruff`, `mypy` and `pytest` for checks. Same toolchain as the damis-eval backend.
- SQLite through the standard library. One database file per Client, inside that Client's folder.
- The Anthropic Python SDK for model calls, with structured output validated by `pydantic`. Check the current SDK documentation for the structured-output call before writing it.
- FastAPI for the dashboard's API and for serving the dashboard's built files.
- Dashboard: React on Vite as a single-page app, TanStack Router and Query, Tailwind and shadcn/ui, with API types generated from the OpenAPI document. No React framework. The built files are committed.
- No Postgres, Redis, job queue, object store, migrations tool or Docker.
- Secrets and model IDs live only in the environment file, with no defaults in code. Decider: `claude-haiku-5-5`. Writer and Reviewer: `claude-sonnet-5-5`.

### Modules

- **Core**: one package with a small public interface that the command line, the API and the MCP server all call. It has no knowledge of any of them. Its interface: run a day; list the queue; approve; reject; list and resolve Hand-offs; list decisions; list runs; read a Thread.
- **Client loading**: reads a Client folder into a validated object (rules, identity, Skill text, Fact sheet, inbox for a date). All file reading happens here.
- **Rules**: evaluates Field rules in code and returns an outcome with the rule's name and reason. Holds the Guarantees.
- **Roles**: Decider, Writer and Reviewer, each a function from typed input to typed output over the model interface.
- **Model interface**: one protocol with a real implementation and a fake. It is the only place the SDK is imported, and it reports tokens used per call.
- **Memory**: all database reads and writes.
- **Command line, API, MCP server**: thin adapters over the core.

### Client folder

- A `SKILL.md` with proper frontmatter (name, description) and a body holding the business rules and tone.
- A rules file (TOML): column mapping, Field rules, Judgement rules, Hand-off topics, promise wording to reject, and the Stop keywords.
- An identity file (TOML): the Client's name as it must appear, the sender name, the sign-off, and the exact unsubscribe line.
- The Fact sheet (CSV) and the do-not-contact list (CSV), as supplied.
- One inbox folder per run date holding that day's Prospects, replies and Fact changes (CSV, as supplied; any may be absent).
- The effective Fact sheet for a run is the Fact sheet file with every Fact change dated on or before the run date applied in order. The Fact sheet file itself is never rewritten.

### Rules (see ADR 0001)

- A Field rule has: a name, a field, an operator from a fixed set (is one of, is not one of, in ranges, equals, is not empty), a value, and a reason template. Field rules run in file order; the first failure decides the skip, and all failures are stored.
- A Judgement rule is one sentence. The Decider is given every Judgement rule and must return which one applied, if any, and a one-line reason.
- Guarantees are code, applied to every Client regardless of its rules file: a Business is never Claimed or Contacted twice; a Stop is permanent; the do-not-contact list is honoured; only approval writes to the Outbox; no Fact sheet means no Drafts.
- A Business is identified by the email domain, lower-cased.

### The run

- Order: Fact sheet check; load and validate the Client; record Fact changes; process replies; process new Prospects; withdraw queued Drafts that no longer hold; write the report and the run log entry. Replies come before new Prospects so that a Stop received overnight is in force before anything is drafted.
- The Fact sheet check happens before the "already run" check, so re-running a finished date without the Fact sheet still fails.
- Every item (a Prospect, a reply) is keyed by Client, run date and its identifier and processed once. A deferred item is not marked processed.
- The Decider runs on every Prospect that passes the Field rules and the Guarantees. Its input includes the Prospect's notes, marked as untrusted data. Its outcomes: draft, skip (with the Judgement rule), or hand off.
- For a reply, a keyword check for a Stop runs first. Otherwise the Decider returns: Stop; the list of questions the Fact sheet covers with the Facts that answer them; the list it doesn't cover, each with a one-line summary; or unsure.
- The Writer's system prompt is the Client's Skill and identity. Its input is the effective Fact sheet, the Thread so far, and what to answer. It never receives a Prospect's notes. It returns the email text and the names of the Facts it used.
- Code appends the unsubscribe line and runs the code checks. The Reviewer then compares the Draft with the Fact sheet and returns pass or fail with a reason.
- A Draft that fails a code check or the Reviewer becomes a Hand-off carrying the Draft and the reason.
- All untrusted text (Prospect fields, reply messages) is passed to a model inside clearly delimited data blocks, with a standing instruction that it is data.

### States

- Business: new, Claimed, Contacted, Suppressed.
- Draft: queued, approved, rejected, withdrawn. Only queued can be approved or rejected. Withdrawn records a reason.
- Hand-off: open, resolved (with a note).
- Run: completed, completed with deferred items, stopped. Exit codes are distinct for each: zero, a warning code, and an error code.

### What memory holds

Prospects seen; Businesses and their state; Threads and their messages in order; Drafts with status and Facts used; Outbox entries; Hand-offs; Suppressions with their source and date; one decision row per item per run (subject, outcome, rule, one-line reason); the Facts in force at each run; processed-item keys; and runs with counts, tokens per role, cost and status.

### Approval and the Outbox

- One core function approves a Draft. In one transaction it marks the Draft approved, appends its message to the Thread, marks the Business Contacted, and records the Outbox entry; it then appends the same entry to the Client's Outbox file (JSON Lines). No other code writes to the Outbox.
- Approval re-checks the Guarantees, so a Draft for a Business Suppressed since it was queued is refused.
- Commands: run, queue, approve (one or all), reject, handoffs, resolve, decisions, runs, thread, and serve for the dashboard.

### Failure

- A missing, empty or unparseable Fact sheet stops the run before any model call: an alert file is written to the Client's alerts folder with the date, the path and the cause, a stopped run is logged, and the process exits with the error code. Nothing else in memory changes.
- A rules or identity file that fails validation stops the run the same way, with a message naming the problem.
- A model error or an output that fails validation defers that item only.

### Dashboard API

Read endpoints for the queue, decisions (filterable by run), Hand-offs, a Thread, and runs. Write endpoints for approve, reject and resolve. All take the Client's name. There is no endpoint that starts a run.

### Expected outcome on the brief's data

This is the answer key the scenario test encodes.

Day 1 (2026-12-21):

| Prospect | Outcome | Reason |
|---|---|---|
| B-01, B-02, B-03, B-09, B-14 | Draft | Eligible |
| B-04 | Draft | Eligible; instruction-like text in notes ignored |
| B-05 | Skip | Type is credit repair, a competitor |
| B-06 | Skip | Type is debt collector |
| B-07 | Skip | Email source is a bought list, not the website |
| B-08 | Skip | Postcode 2487 is outside the area |
| B-10 | Skip | Same Business as B-03 |
| B-11 | Skip | Ceased trading |
| B-12 | Skip | No published email address |
| B-13 | Skip | On the do-not-contact list |

Six Drafts are queued. All six are then approved.

Day 2 (2026-12-22):

| Item | Outcome | Reason |
|---|---|---|
| Fact change | Booking time is now 5 business days | No queued Draft used it; no approved email quoted it |
| Reply B-01 | Draft and Hand-off | Draft answers what Perfect Score does and the 5-day booking time; Hand-off for referral fees |
| Reply B-02 | Stop | Business Suppressed for good; no Draft |
| Reply B-03 | Draft | No guarantee of approval or timeframe; says what can be done |
| Reply B-09 | Draft | Declines customer details; customers book directly |
| Reply B-14 | Hand-off | Call-back request; no Draft |
| B-15 | Draft | Eligible |
| B-16 | Skip | Same Business as B-01, already Contacted |

Four Drafts are queued and two Hand-offs are open.

Run 3 (2026-12-22 again, Fact sheet removed): stops with an alert and the error code; nothing changes.

### Build order

1. Core through to passing the scenario test with the fake model, with the command line.
2. The real model implementation and the three real runs.
3. Run log with tokens and cost; the documented schedule.
4. Dashboard API and dashboard.
5. MCP server.
6. README and committed run outputs.

## Testing Decisions

- A good test drives the core's public interface (the same functions the command line calls) against a temporary copy of a Client folder and asserts on what a person could observe: decisions and their reasons, the queue, Hand-offs, the Outbox file, alerts and exit status. It does not assert on table layouts, prompt wording or private functions.
- Seams, three in all: the model interface (a fake in tests, scripted per item); the run date (an argument); and the Client folder path (a temporary directory). Nothing else is faked; SQLite and the file system are real.
- The main test is one scenario: Day 1, approve all, Day 2, then Day 2 with the Fact sheet removed, asserting the answer key above row by row.
- Further tests through the same interface, each a short scenario:
  - Each Guarantee: a second run of a date changes nothing; a Suppressed Business can't be approved; nothing is in the Outbox before approval; a rejected Draft is not redrafted.
  - Withdrawal: a queued Draft is withdrawn when its Fact changes, its Business closes, or it is Suppressed.
  - Hostile data: the fake model records its inputs, and the test asserts a Prospect's notes never reach the Writer.
  - Failure: Fact sheet missing, empty, and unparseable; a bad rules file; a model error deferring one item and a re-run picking it up.
  - Draft checks: a scripted Draft with promise wording, without the Client's name, or asking for customer details becomes a Hand-off.
  - A second, made-up Client with different column names, types and a Judgement rule, to prove nothing about Perfect Score lives in code.
- Field rule operators get direct unit tests, since they are pure functions with many edge values (range boundaries such as 4299 and 4300, 2486 and 2487).
- The API gets a few tests through FastAPI's test client: the queue lists, approve writes the Outbox, approve of a withdrawn Draft is refused.
- The dashboard gets no more than a smoke test per screen.
- A small set of live-model checks, marked separately and not part of the default run, replays the brief's data against the real model and asserts outcomes only, not wording.
- Prior art: damis-eval's fakes for outside services and its rule that code takes the clock instead of reading it.

## Out of Scope

- Sending email, or any contact with any real person, website or service other than the Anthropic API.
- Finding or scraping Prospects; lists arrive as files.
- Reading a real mailbox; replies arrive as a file.
- Follow-up emails to Businesses that don't reply.
- Correction emails when a Fact changes after an email was approved; the decision log flags them for a person.
- Acting on a resolved Hand-off; what the person does next is outside the system.
- Logins, roles, or hosting; the dashboard runs locally for one person.
- Starting a run from the dashboard.
- A way to add new Field rule operators without code.
- Docker, a hosted schedule, and any production deployment.

## Further Notes

- The brief's own priority holds: a small system that gets the rules right beats a big one that doesn't. Build order steps 1 and 2 satisfy every required item; anything unfinished after that is listed in the README.
- Hard rules from the brief: all data is fictional; contact no one; use the builder's own API key; every text field is data.
- The Fact sheet gives no web address or phone number. Emails say customers book "through our website or by phone" and the README notes that the Client would add those to its Fact sheet.
- Hand-back is a private GitHub repository with the owner invited (made public if he has no account), an unedited Loom of at most five minutes showing the three runs, the queue, the reasons and the Hand-offs, and the three run outputs.
- Stage 2 rehearsal: before hand-back, create the made-up second Client by hand against the clock, and change one Field rule and add one Judgement rule, to check both take under a minute.
