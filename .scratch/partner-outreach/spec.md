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

A person then approves, edits or rejects each Draft. An edit is checked by the same code checks before it is saved. Approved Drafts are written to the Outbox. Nothing is ever sent.

A person can also answer a Hand-off from inside it: they type Guidance, the Writer drafts an email from it, and that Draft goes through the same checks and the same Approval queue.

A small dashboard has three screens. Threads is the one place a person works: every Business that needs them in one list, and each Thread with its waiting Draft and open Hand-off inside it, where they approve, edit, reject, answer or close. Runs shows what each run decided and why, and what it cost. Setup shows the Client's identity, Skill, rules, Fact sheet and never-contact list, read-only.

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

74. As an operator, I want each run to record the Prospects and replies read, counts by outcome, calls and tokens in and out per role, and cost per role and in total, so that I can see what a day costs.
75. As an operator, I want to list past runs with their status, so that I can see failures and warnings over time.

### Dashboard

76. As an approver, I want one Threads screen listing every Business that needs me, with filters for the Approval queue, Hand-offs, the Outbox and all Businesses, so that I have one place to look and can review without a terminal.
77. As a reviewer, I want the runs screen to show, for the run I pick, every Prospect, reply and Fact change with its outcome, rule and one-line reason, filterable by outcome, so that the reasoning is visible.
78. As a person handling a Hand-off, I want it shown inside its Thread with its one-line summary, what caused it, and one box to answer it or close it, so that I act on it where I read it.
79. As an approver, I want the Thread I pick to show the first email, the reply, any Hand-off and the waiting Draft in order, with approve and reject under the Draft and the Facts it used and its check result beside it, so that I can check an answer against its history.
80. As a reviewer, I want the runs screen to show each run's counts, status, and calls, tokens and cost by role with the model used, including a failed run and its alert, so that the system's health is visible.
81. As an operator, I want the dashboard served by the same Python process from pre-built files, so that it starts with one command and needs no Node at run time.

### MCP server (last)

82. As an operator, I want a small MCP server exposing "log a contact" and "create a Hand-off" over the same core, so that other Claude agents can record into the same memory.

### Hand-back

83. As the owner, I want a README covering how to run it, how it's built and what is unfinished, so that I can assess it without a call.
84. As the owner, I want the outputs of the three required runs committed, so that I can read them without running anything.

### Answering a Hand-off

85. As a person handling a Hand-off, I want to type Guidance and have the Writer draft the email from it, so that I can answer what the Fact sheet doesn't cover without leaving the Hand-off.
86. As the Client, I want that Draft to pass the same code checks and the Reviewer, with my Guidance counted as a source beside the Fact sheet, so that it holds only what the Fact sheet or I said.
87. As the Client, I want Guidance never to switch off a Guarantee or a code check, so that no wording of mine produces a promise, a request for customer details or an email to a Suppressed Business.
88. As an approver, I want a Draft written from Guidance to wait in the Approval queue with the Guidance shown beside it, so that I can see what did not come from the Fact sheet before I approve.
89. As a person handling a Hand-off, I want the Hand-off resolved when its Draft is approved, and left open when the Draft is rejected or fails a check, so that the open list stays true.
90. As a person handling a Hand-off for a failed Draft, I want to say what to change and get a new Draft, so that a near miss isn't lost.
91. As a person handling a Hand-off, I want still to be able to close one with a note and no email, so that a matter handled by phone is recorded.

### Dashboard: Outbox and setup

92. As an approver, I want an Outbox filter on the Threads screen listing every approved email in the order approved, with its time, recipient and subject, so that I can see exactly what would go out.
93. As a reviewer, I want a setup screen showing the Client's identity, Skill, three kinds of rule, Hand-off topics, Fact sheet in force and never-contact list (the do-not-contact list and the Suppressions together), so that I can see what the pipeline is working from and check that a rule change took.
94. As an operator, I want the setup screen to be read-only and never to show a secret, so that the Client's files stay the only place a rule changes.

### Editing a Draft

95. As an approver, I want to edit a waiting Draft's text before I approve it, so that I can fix a word without asking the Writer.
96. As the Client, I want an edited Draft to pass the same code checks, with the subject and unsubscribe line kept by code, so that no edit can drop my name or the unsubscribe line, make a promise, or ask for customer details.
97. As an approver, I want an edited Draft marked as edited by a person, with the Writer's original kept, so that I can see what came from the Writer and what came from a person.

### Simulating the days

98. As the owner showing the system to the client, I want to run each day from the dashboard with one button, so that the client can watch the brief's three runs happen.
99. As the owner, I want the simulation to run the Client's inbox dates in order with the real model, so that what the client sees is the real system.
100. As the owner, I want to show Run 3 (the Fact sheet removed) from the dashboard without moving files by hand, so that the safe failure is part of the walk-through.
101. As the owner, I want to start the walk-through over, so that I can show it again.

## Implementation Decisions

### Stack

- Python, managed with `uv`; `ruff`, `mypy` and `pytest` for checks. Same toolchain as the damis-eval backend.
- SQLite through the standard library. One database file per Client, inside that Client's folder.
- The Anthropic Python SDK for model calls, with structured output validated by `pydantic`. Check the current SDK documentation for the structured-output call before writing it.
- FastAPI for the dashboard's API and for serving the dashboard's built files.
- Dashboard: React on Vite as a single-page app, TanStack Router and Query, Tailwind and shadcn/ui, with API types generated from the OpenAPI document. No React framework. The built files are committed.
- Dashboard design: the screens follow the linked design in `docs/reference/dashboard-design.md`. It is a live link and may change; read it fresh. The design sets layout and look; this spec sets behaviour and stack. Where the two disagree, raise it instead of picking one. The disagreements found on 2026-12-20 were settled the same day, and the design was then cut from six screens to three (Threads, Runs, Setup). The answers are in this spec and under Comments in issues 12, 13 and 16.
- The dashboard's fonts are bundled in the built files. Nothing is loaded from another site at run time.
- No Postgres, Redis, job queue, object store, migrations tool or Docker.
- Secrets and model IDs live only in the environment file, with no defaults in code. Decider: `claude-haiku-5-5`. Writer and Reviewer: `claude-sonnet-5-5`.

### Modules

- **Core**: one package with a small public interface that the command line, the API and the MCP server all call. It has no knowledge of any of them. Its interface: run a day; list the queue; approve; edit a Draft; reject; list the Outbox; list and resolve Hand-offs; draft from a Hand-off; list decisions; list runs; list Threads; read a Thread; read the Client's setup.
- **Client loading**: reads a Client folder into a validated object (rules, identity, Skill text, Fact sheet, inbox for a date). All file reading happens here.
- **Rules**: evaluates Field rules in code and returns an outcome with the rule's name and reason. Holds the Guarantees.
- **Roles**: Decider, Writer and Reviewer, each a function from typed input to typed output over the model interface.
- **Model interface**: one protocol with a real implementation and a fake. It is the only place the SDK is imported, and it reports tokens used per call.
- **Memory**: all database reads and writes.
- **Command line, API, MCP server**: thin adapters over the core.

### Client folder

- A `SKILL.md` with proper frontmatter (name, description) and a body holding the business rules and tone.
- A rules file (TOML): column mapping, Field rules, Judgement rules, Hand-off topics, promise wording to reject, and the Stop keywords.
- An identity file (TOML): the Client's name as it must appear, the sender name, the sign-off, the exact unsubscribe line, the subject of the first email, and an optional short line the dashboard shows under the Client's name (for Perfect Score, its licence number).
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
- For a reply, a keyword check for a Stop runs first. Otherwise the Decider returns: Stop; the list of questions the Fact sheet covers with the Facts that answer them; the list it doesn't cover, each with a one-line summary and the words it was asked in, quoted from the reply; or unsure.
- The Writer's system prompt is the Client's Skill and identity. Its input is the effective Fact sheet, the Thread so far, and what to answer. It never receives a Prospect's notes. It returns the email text and the names of the Facts it used.
- Code sets the subject: the identity file's subject for a first email, and "Re: " plus the Thread's subject for a reply. The Writer never writes a subject.
- Code appends the unsubscribe line and runs the code checks. The Reviewer then compares the Draft with the Fact sheet and returns pass or fail with a reason.
- A Draft that fails a code check or the Reviewer becomes a Hand-off carrying the Draft and the reason.
- A Thread never has two Drafts waiting. When a run drafts for a Thread that already has one (a new reply arrives before the last Draft was approved), the new Draft answers everything the waiting one did as well, keeps any Guidance it was written from, and the waiting one is withdrawn with a reason.
- All untrusted text (Prospect fields, reply messages) is passed to a model inside clearly delimited data blocks, with a standing instruction that it is data.

### States

- Business: new, Claimed, Contacted, Suppressed.
- Draft: queued, approved, rejected, withdrawn. Only queued can be approved or rejected. Withdrawn records a reason. A Thread has at most one queued Draft.
- Hand-off: open, resolved (with a note).
- Run: completed, completed with deferred items, stopped. Exit codes are distinct for each: zero, a warning code, and an error code.

### What memory holds

Prospects seen; Businesses and their state; Threads and their messages in order; Drafts with subject, status, Facts used, the result of each code check, the Reviewer's verdict and reason, any Guidance it was written from, the Writer's original text and the time of any edit by a person, and the time of approval; Outbox entries; Hand-offs with what caused each (a Hand-off topic, a failed check, an unsure Decider, or an unknown or Suppressed sender), the Guidance given on each and the Draft written from it; Suppressions with their source and date; one decision row per item per run (subject, outcome, rule, one-line reason), where an item is a Prospect, a reply or a Fact change; the Facts in force at each run; processed-item keys; and runs with the Prospects and replies read, counts by outcome, calls, tokens and cost per role with the model used, total cost and status.

The dashboard's design shows all of the above, so each is stored when it happens and not worked out later.

### Approval and the Outbox

- One core function approves a Draft. In one transaction it marks the Draft approved, appends its message to the Thread, marks the Business Contacted, and records the Outbox entry; it then appends the same entry to the Client's Outbox file (JSON Lines). No other code writes to the Outbox.
- Approval re-checks the Guarantees, so a Draft for a Business Suppressed since it was queued is refused.
- Approval records the real time it happened, and the Outbox entry carries that time and the subject. Approval is a person's action and not part of a run, so replaying a run date is still exact. The core takes the time as an argument; the command line and the API read the clock and pass it in.
- Commands: run, queue, approve (one or all), edit, reject, outbox, handoffs, resolve, draft (from a Hand-off, with Guidance), decisions, runs, thread, and serve for the dashboard. `serve` takes the Client's name, and the dashboard shows that one Client.

### Answering a Hand-off

- Guidance is what a person types on an open Hand-off to tell the Writer what to say. It is the person's own answer, used for that one Draft. It never becomes a Fact and no later Draft sees it.
- One core function drafts from a Hand-off. It takes the Hand-off, the Guidance and the time (passed in, as for approval). Before any model call it re-checks the Guarantees and reads the Fact sheet fresh from the Client's files as at the Client's latest run date. A missing or unreadable Fact sheet refuses the request with the same alert as a run; a Suppressed Business refuses it with a reason.
- One email back per Thread: a Thread never has two Drafts waiting. If a Draft is already waiting for the Thread, the new Draft answers everything that one did as well as the Hand-off, and the waiting one is withdrawn with a reason once the new one has passed its checks. So a reply that was split into a Draft and a Hand-off goes back as one email once the Hand-off is answered. If the earlier Draft was already approved, the new one is a follow-up and does not repeat it.
- The Writer gets the Skill and identity, the effective Fact sheet, the Thread so far, everything in it still unanswered (what the waiting Draft was answering, and what the Hand-off carries), and the Guidance in its own block, together with any Guidance the waiting Draft was written from. It still never gets a Prospect's notes.
- Code sets the subject and appends the unsubscribe line, and the code checks run unchanged. Guidance cannot switch one off: promise wording or a request for customer details still fails. The Reviewer passes a claim only if the Fact sheet or the Guidance supports it.
- A Draft that passes is queued, linked to every Hand-off whose Guidance it used, with the Facts used and the Guidance recorded on it. Those Hand-offs stay open while the Draft waits. Approving the Draft resolves each of them with its Guidance as the note; rejecting it leaves them open.
- A Draft that fails a check opens no second Hand-off and replaces nothing: a Draft already waiting stays as it was. The failure reason is stored on the same Hand-off, and the person can change the Guidance and try again. A model error changes nothing and is reported.
- What is drafted depends on what the Hand-off carries: a reply for a question the Fact sheet doesn't cover; a new Draft in place of a failed one; a first email for a Prospect the Decider was unsure about, which makes the Business Claimed.
- The calls, tokens and cost are recorded on the Draft, and `runs` reports the total made outside runs on its own line.
- Resolving with a note and no email works as before.
- The brief says to answer only from the Fact sheet and hand the rest to a person. This keeps to it: the person supplies the answer, the Writer only words it, the queue shows which part came from the person, and a person approves it. The README says so.

### Editing a Draft

- A person can edit the text of a queued Draft before approving it. Only a queued Draft can be edited; any other is refused with a reason, as is a Draft whose Business is Suppressed.
- One core function edits a Draft. It takes the Draft, the new body and the time (passed in, as for approval).
- Only the body is edited. Code keeps the subject and appends the exact unsubscribe line, so neither can be edited away.
- Every code check runs on the edited text. A failed check refuses the edit with the check and its reason, and the Draft stays as it was. The Reviewer is not re-run: the person who approves wrote the change. The Draft keeps the Reviewer's verdict, shown as applying to the Writer's version.
- The Writer's original text is kept, with the edited text and the time of the edit. Editing again replaces the edited text and keeps the original. The Facts used and any Guidance stay recorded as the Writer's.
- Approving an edited Draft writes the edited text to the Thread and the Outbox.
- An edited Draft that is replaced (a Fact change, a new reply on its Thread, or Guidance on its Thread's Hand-off) is withdrawn like any other, and the new Draft is the Writer's: the edits are not carried over, and the withdrawal reason says so.
- This keeps to the brief's rule to answer only from the Fact sheet in the same way as Guidance: the person who changed the words approves them, code still enforces the Guarantees and the fixed checks, and the Draft shows which version came from the Writer. The README says so.

### Failure

- A missing, empty or unparseable Fact sheet stops the run before any model call: an alert file is written to the Client's alerts folder with the date, the path and the cause, a stopped run is logged, and the process exits with the error code. Nothing else in memory changes.
- A rules or identity file that fails validation stops the run the same way, with a message naming the problem.
- A model error or an output that fails validation defers that item only.

### Dashboard

Three screens: Threads, Runs and Setup. The top bar of each shows the latest run's date and status, and the simulation control (see "Simulating the days").

**Threads** is the one place a person works.

- A list has one row per Business. Picking a row shows that Thread: its messages in order under date markers, then, under "Waiting for you", any open Hand-off, then any waiting Draft, each with its action beneath it. A date marker is shown only when the date moves forward: a Hand-off is dated by its run, an email by when it was approved. Beside the Thread are the Business's details and, for a Draft, three lines: why it was drafted, what it was checked against, and what it was written from (the Facts by name, and any Guidance).
- The list has five filters, each with a count. Needs you (a Draft waiting or a Hand-off to answer) is the default. Approval queue is every Thread with a Draft waiting. Hand-offs is every Thread with an open Hand-off that no waiting Draft was written from. Outbox is every approved email, one row per email in the order approved, with its recipient, subject and time; picking one opens its Thread. All is every Business with at least one message or a queued Draft, so a Claimed Business whose first email is still waiting is in it.
- Approve, Edit and Reject sit under a waiting Draft. "Approve all" approves every waiting Draft. Edit opens the body in a text box with Save and Cancel; the subject and unsubscribe line are shown but cannot be edited. A refused edit shows its reason beside the buttons. An edited Draft says so in its "written from" line.
- An open Hand-off has one text box and two actions. The first sends the text as Guidance: it reads "Draft a reply from this", or "Rewrite the Draft with this" when a Draft is already waiting on the Thread, or "Draft again from this" under a failed Draft. The second, "Close without an email", resolves the Hand-off with the text as its note. Both need text in the box.
- A Hand-off that has been answered shows its Guidance above the Draft written from it, and offers no box until that Draft is approved or rejected.
- A waiting reply that leaves out a question on an open Hand-off says so: answering the Hand-off first rewrites it to answer that question too, or it can be approved now and the question followed up separately. Once a reply is approved, an open Hand-off on a question from a reply it answered is a follow-up owed, shown as "Follow-up owed" in its Thread and in the list: that email told the Business a member of the team would follow up. It stays in Needs you until a follow-up drafted from it is approved, or it is closed with a note.
- A Draft that failed a check is shown in full in its Thread with the check that failed and the reason. It cannot be approved. Its Hand-off sits beneath it.
- A Suppressed Business's Thread shows the Stop and offers no action.

**Runs** shows what the pipeline did.

- A list of every run with its status and counts. The latest run is picked on arrival.
- For the run picked: one row per Prospect, reply or Fact change with its outcome, rule and one-line reason, filterable by outcome, where a Business name opens its Thread; and the calls, tokens and cost by role with the model used.
- A stopped run shows its alert and the path of the alert file. A run with deferred items shows which item and why.

**Setup** shows what the pipeline works from, read-only. (Replaced on 2026-12-21: `.scratch/client-setup/spec.md` makes it editable.)

- It shows the identity, the Skill, the Field rules, Judgement rules and Guarantees, the Hand-off topics, Stop keywords and promise wording, the Fact sheet in force with each change applied to it, and the never-contact list (the do-not-contact list and the Suppressions together). It is read from the Client's folder each time it is asked for.
- No endpoint changes a rule, the Skill, the Fact sheet or any setting; the Client's files stay the only place those change. No secret is ever returned or shown.
- A rules or identity file that fails validation is reported on the setup screen with the same message a run would stop with.

**API.** Read endpoints for the list of Threads (each row carrying whether a Draft is waiting and any open Hand-off, so one request fills the list and its counts), a Thread, the Outbox, runs, one run's decisions, and the Client's setup. Write endpoints for approve (one or all), edit, reject, resolve and draft from a Hand-off, and the simulation's run and start-over. All take the Client's name.

### Simulating the days

This whole build is a trial, shown to the client by walking through the brief's three runs from the dashboard.

- The top bar of every screen has a simulation control. "Run <date>" runs the next inbox date the Client has not yet run, in date order. The run date is the inbox folder's date, never the clock. It calls the same core function as the command line, with the real model from the environment file, so the same rules, Guarantees and safe failure apply.
- After the last inbox date has been run, "Run <last date> again without the Fact sheet" runs it with the Fact sheet file moved aside for that run only, so the brief's Run 3 can be shown: the run stops with its alert. The file is put back afterwards, whatever happens.
- "Start over" clears the Client's memory, its Outbox file and its alerts, after a confirmation, so the walk-through can be shown again. The Client's input files are never changed.
- One run at a time: a request while a run is going is refused with a reason.
- While a run is going the control says so; when it ends, the Runs screen opens on that run.
- Between days the person approves on the Threads screen, as the brief assumes every Day 1 Draft is approved before Day 2.

- Short wording the design shows but nothing stores (the line under each row of the Threads list, the three lines beside a Draft, the line under each run's date) is composed by the dashboard from stored fields. No role returns text only for display.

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
4. Answering a Hand-off with Guidance.
5. Dashboard API and dashboard, with editing a Draft and simulating the days.
6. MCP server.
7. README and committed run outputs.

## Testing Decisions

- A good test drives the core's public interface (the same functions the command line calls) against a temporary copy of a Client folder and asserts on what a person could observe: decisions and their reasons, the queue, Hand-offs, the Outbox file, alerts and exit status. It does not assert on table layouts, prompt wording or private functions.
- Seams, four in all: the model interface (a fake in tests, scripted per item); the run date (an argument); the time of an approval or of a draft from a Hand-off (an argument); and the Client folder path (a temporary directory). Nothing else is faked; SQLite and the file system are real.
- The main test is one scenario: Day 1, approve all, Day 2, then Day 2 with the Fact sheet removed, asserting the answer key above row by row.
- Further tests through the same interface, each a short scenario:
  - Each Guarantee: a second run of a date changes nothing; a Suppressed Business can't be approved; nothing is in the Outbox before approval; a rejected Draft is not redrafted.
  - Withdrawal: a queued Draft is withdrawn when its Fact changes, its Business closes, or it is Suppressed.
  - Hostile data: the fake model records its inputs, and the test asserts a Prospect's notes never reach the Writer.
  - Failure: Fact sheet missing, empty, and unparseable; a bad rules file; a model error deferring one item and a re-run picking it up.
  - Draft checks: a scripted Draft with promise wording, without the Client's name, or asking for customer details becomes a Hand-off.
  - Answering a Hand-off: a Draft from Guidance is queued and approving it resolves the Hand-off; a Draft with promise wording fails and leaves the Hand-off open with the reason; a Suppressed Business and a missing Fact sheet are each refused before any model call; the fake's recorded inputs show the Guidance reached the Writer and the Reviewer and a Prospect's notes did not.
  - Editing a Draft: an edit that passes is saved and approving it writes the edited text to the Outbox; an edit that adds promise wording, removes the Client's name or asks for customer details is refused and the Draft is unchanged; editing a Draft that is not queued is refused.
  - A second, made-up Client with different column names, types and a Judgement rule, to prove nothing about Perfect Score lives in code.
- Field rule operators get direct unit tests, since they are pure functions with many edge values (range boundaries such as 4299 and 4300, 2486 and 2487).
- The API gets a few tests through FastAPI's test client: the queue lists, approve writes the Outbox, approve of a withdrawn Draft is refused.
- The dashboard gets a few smoke tests per screen, covering what a person does there.
- A small set of live-model checks, marked separately and not part of the default run, replays the brief's data against the real model and asserts outcomes only, not wording.
- Prior art: damis-eval's fakes for outside services and its rule that code takes the clock instead of reading it.

## Out of Scope

- Sending email, or any contact with any real person, website or service other than the Anthropic API.
- Finding or scraping Prospects; lists arrive as files.
- Reading a real mailbox; replies arrive as a file.
- Follow-up emails to Businesses that don't reply.
- Correction emails when a Fact changes after an email was approved; the decision log flags them for a person.
- Acting on a Hand-off closed with a note only; what the person does next is outside the system.
- An email written wholly by hand. Every email starts as a Writer's Draft; a person steers the Writer with Guidance and can edit a waiting Draft's text.
- ~~Changing a rule, the Skill, the Fact sheet or any setting from the dashboard. The setup screen is read-only.~~ Replaced on 2026-12-21 by `.scratch/client-setup/spec.md`: the dashboard makes new Clients and edits every part of a Client's setup, still saved to the Client's files.
- Logins, roles, or hosting; the dashboard runs locally for one person.
- A run date taken from the clock, from the dashboard or anywhere else: the simulation runs the Client's inbox dates in order.
- A way to add new Field rule operators without code.
- Docker, a hosted schedule, and any production deployment.

## Further Notes

- The brief's own priority holds: a small system that gets the rules right beats a big one that doesn't. Build order steps 1 and 2 satisfy every required item; anything unfinished after that is listed in the README.
- Hard rules from the brief: all data is fictional; contact no one; use the builder's own API key; every text field is data.
- The Fact sheet gives no web address or phone number. Emails say customers book "through our website or by phone" and the README notes that the Client would add those to its Fact sheet.
- Hand-back is a private GitHub repository with the owner invited (made public if he has no account), an unedited Loom of at most five minutes showing the three runs, the queue, the reasons and the Hand-offs, and the three run outputs.
- Stage 2 rehearsal: before hand-back, create the made-up second Client by hand against the clock, and change one Field rule and add one Judgement rule, to check both take under a minute.
