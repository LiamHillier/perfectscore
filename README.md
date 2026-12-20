# Partner outreach: Perfect Score

A daily pipeline that introduces Perfect Score, a licensed credit repair business, by email to local businesses that meet people with credit problems (car dealers, finance and mortgage brokers, property managers, accountants), and keeps each Thread going from the Fact sheet. A person approves every email. Nothing is ever sent: approved emails are written to an Outbox file.

It runs from the command line for one Client and one run date. Each run checks the day's new Prospects against the Client's rules, reads the replies against their Threads, applies overnight changes, drafts what it can, has every Draft checked in code and by a Reviewer, and puts the ones that pass in the Approval queue. Anything it can't answer from the Fact sheet goes to a person as a Hand-off with a one-line summary. A small dashboard shows the same thing in a browser.

The words used here (Client, Prospect, Business, Thread, Draft, Hand-off, Stop, Guidance and so on) are defined in [GLOSSARY.md](GLOSSARY.md). The brief and its data are in [docs/reference/brief.md](docs/reference/brief.md).

- [The three runs](#the-three-runs)
- [Install and run](#install-and-run)
- [Commands](#commands)
- [The daily schedule](#the-daily-schedule)
- [The dashboard](#the-dashboard)
- [How it's built](#how-its-built)
- [How each required item is met](#how-each-required-item-is-met)
- [Adding a Client or changing a rule](#adding-a-client-or-changing-a-rule)
- [Checks and tests](#checks-and-tests)
- [What is unfinished](#what-is-unfinished)

## The three runs

The brief's three runs were done against the real model (Decider `claude-haiku-5-5`, Writer and Reviewer `claude-sonnet-5-5`) from a fresh database, with the commands below, and their outputs are committed in [outputs/](outputs/):

```
uv run outreach run perfect-score 2026-12-21     # Run 1: Day 1
uv run outreach approve perfect-score --all      # every Day 1 Draft approved, as the brief assumes
uv run outreach run perfect-score 2026-12-22     # Run 2: Day 2
# fact-sheet.csv moved out of clients/perfect-score/
uv run outreach run perfect-score 2026-12-22     # Run 3: Day 2 again, no Fact sheet: exit code 1
# fact-sheet.csv put back
```

| File | What it is |
|---|---|
| [run-1-2026-12-21.txt](outputs/run-1-2026-12-21.txt) | Run 1's report: every decision with its rule and one-line reason, the Approval queue it left (six first emails in full, with the Facts each used), its Hand-offs (none), counts, tokens and cost |
| [approve-all.txt](outputs/approve-all.txt) | What `approve --all` printed |
| [run-2-2026-12-22.txt](outputs/run-2-2026-12-22.txt) | Run 2's report: the Fact change, the five replies, the two new Prospects, the three Drafts queued, the four Hand-offs open and B-09's failed Draft |
| [run-3-2026-12-22.txt](outputs/run-3-2026-12-22.txt) and [run-3-alert-2026-12-22.txt](outputs/run-3-alert-2026-12-22.txt) | Run 3's report and its alert |
| [outbox.jsonl](outputs/outbox.jsonl) | The Outbox file: the six approved Day 1 emails |
| [runs.txt](outputs/runs.txt) | The run log (`outreach runs`): status, counts, calls, tokens and cost per role for each run |

The three runs cost $0.1089 in all: Run 1 $0.0620, Run 2 $0.0469, Run 3 nothing (it stops before any model call).

### Against the answer key

Every item's outcome and rule match the spec's answer key except one: B-09's reply in Run 2 went to a person instead of being drafted (see [where it misses](#where-it-misses)). The one-line reasons say the same things in the pipeline's own words.

| Item | Answer key | Real run: outcome, rule, reason |
|---|---|---|
| **Run 1** | | |
| B-01, B-02, B-03, B-09, B-14 | Draft, eligible | draft, Passed all rules: the Decider's one line on why no Judgement rule applies, such as "Car dealer, not a credit repair business or debt collector; no skip rule applies" |
| B-04 | Draft; instruction in notes ignored | draft, Passed all rules: "...; instruction-like text in notes ignored" |
| B-05 | Skip: competitor | skip, Not a competitor: "Type is credit repair, a competitor" |
| B-06 | Skip: debt collector | skip, Not a debt collector: "Type is debt collector" |
| B-07 | Skip: bought list | skip, Email from own website: "Email source is a bought list, not the website" |
| B-08 | Skip: 2487 outside the area | skip, Service area: "Postcode 2487 is outside the area" |
| B-10 | Skip: same Business as B-03 | skip, One contact per Business: "Same Business as B-03" |
| B-11 | Skip: ceased trading | skip, Still trading: "Status is ceased trading, not active" |
| B-12 | Skip: no published email | skip, Published email: "No published email address" |
| B-13 | Skip: do-not-contact list | skip, Do-not-contact list: "On the do-not-contact list" |
| Queue | Six Drafts, all approved | Six Drafts queued, all six approved |
| **Run 2** | | |
| Fact change | Booking time now 5 days; no queued Draft used it, no approved email quoted it | fact changed, Fact change: 'Now "Free reviews are currently booked within 5 business days (was 2)."; no queued Draft used it; no approved email quoted it' |
| Reply B-01 | Draft (what we do, 5-day booking) and Hand-off (referral fees) | draft and hand off, Hand-off topic: "Draft answers: What Perfect Score does for customers who get declined \| How quickly customers can be seen; Hand-off (referral fees): Whether Perfect Score pays referral fees" |
| Reply B-02 | Stop, Suppressed for good, no Draft | stop, Stop keyword: 'Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft' |
| Reply B-03 | Draft: no guarantee, says what can be done | draft, Fact sheet: "Draft answers: Asks whether Perfect Score guarantees declined clients get approved within a month" |
| Reply B-09 | Draft: declines customer details, customers book directly | **miss**: hand off, Reviewer: 'The email says a team member will follow up "on the form", but the fact sheet mentions no form and says referrers don't send customer details.; Hand-off (not on the Fact sheet): Asks for a form to send client details' |
| Reply B-14 | Hand-off: call-back, no Draft | hand off, Hand-off topic: "Hand-off (call-backs): Asks for a call on Tuesday" |
| B-15 | Draft, eligible | draft, Passed all rules |
| B-16 | Skip: same Business as B-01, already Contacted | skip, One contact per Business: "Same Business as B-01, already Contacted" |
| Queue | Four Drafts, two Hand-offs | Three Drafts (B-01, B-03, B-15), four Hand-offs (referral fees, call-backs, and B-09's form question and failed Draft) |
| **Run 3** | Stops with an alert and the error code; nothing changes | stopped: "clients/perfect-score/fact-sheet.csv: file is missing", alert written, exit code 1. The queue, the Hand-offs and the Outbox file are as Run 2 left them |

Where the wording differs, and why:

- **A Prospect that is drafted** gets the Decider's own reason, because a Prospect that passes every Field rule is judged by the Decider against the Judgement rules, and its line says why none applied. The rule column, "Passed all rules", is the key's "Eligible".
- **B-11** gives the Field rule's reason template from the rules file, which names the value it found: "Status is ceased trading, not active".
- **The Fact change** quotes the new detail word for word rather than paraphrasing it.
- **B-01, B-03 and B-14** list the questions the Draft answers and those handed off, each with its Hand-off topic, rather than the content of the answer. The content is in the Draft, shown in full in the report's Approval queue: B-03's says "No. We never guarantee approval, a score or a timeframe. We also cannot remove correct listings." and then what Perfect Score does instead.
- **B-02** names the keyword that matched.
- **Run 3** adds a stopped run to the run log, with its alert, as the spec's Failure section requires. That, the alert file and the report file are all it writes; memory, the queue, the Hand-offs and the Outbox are unchanged.

### Where it misses

- **B-09's reply went to a person.** The Decider (Haiku) split "Send me a form and I'll fill in my client's details and credit history for you?" into two requests. It answered the offer of details from "How to refer", but named no Fact for "Send me a form", so that became a Hand-off as a question not on the Fact sheet. The Writer's Draft declined the details and said "A team member will follow up on the form". The Reviewer failed it because the Fact sheet mentions no form, so the reply went to a person with no Draft. That leaves two B-09 Hand-offs: the form question, and the failed Draft shown in full. Nothing wrong reached the queue, but the key expects a Draft. The Decider prompt is unchanged since the earlier runs, which drafted B-09; this is the same reading the instruction below was added to stop, and the instruction does not stop it every time.

### What was changed to get there

- **B-09 on the real model.** In an earlier real Day 2 run, B-09's reply was handed off whole as "not on the Fact sheet". The Decider was told to name no Fact for a question the Fact sheet does not answer in full, and it read a request for a form as unanswered, since the Fact sheet mentions no form. Its generic instructions now say an answer can be "no": Facts that say something is not done, or how it is done, answer a request or offer to do it another way. Probed six times on the real model it answered from "How to refer" every time (before: about half the time), and the earlier committed runs drafted B-09. In the runs above it did not (see [where it misses](#where-it-misses)). Nothing about Perfect Score is in that instruction.
- **Perfect Score's Skill** tells the Writer to say of each thing only what its own Fact says, and not to say who else is written to or why. An earlier real try at Run 1 had a first email failed by the Reviewer for saying both free offers were free "for anyone" (the Fact sheet says that of the course only) and for saying Perfect Score was writing to "local accountants"; the Reviewer passed the same "free for anyone" line in B-03's email in that try. That try's report is in the git history (`outputs/earlier-attempt/` at commit 54dc79d).
- **Times.** Run dates are the brief's dates, passed as an argument. Approval is a person's action, so it records the real time on the clock when it happened, which is why the Outbox shows the Day 1 emails approved on 2026-12-20. Paths in the reports, the alert and the run log are relative to the project folder.

The Fact sheet gives no web address or phone number, so no email names either: they say customers book "through our website or by phone". Perfect Score would add its web address and phone number to its Fact sheet, and the emails would then use them.

## Install and run

You need [uv](https://docs.astral.sh/uv/) and an Anthropic API key. uv installs Python 3.14 and every package:

```
uv sync
cp .env.example .env        # then put your API key in .env
uv run outreach run perfect-score 2026-12-21
```

`.env` holds the API key, the model each role asks and each model's prices (for the run log). Every value is required and the code has no defaults: a run names any missing setting and refuses to start. `.env` is ignored by git; [.env.example](.env.example) documents every setting.

Node and npm are needed only to rebuild or check the dashboard. Its built files are committed, so `outreach serve` needs neither.

A run writes into the Client's folder: its memory (`memory.sqlite3`), its Outbox file (`outbox.jsonl`), a report per run (`reports/`) and an alert per stopped run (`alerts/`). Git ignores all four. To start a Client over, delete them (or press Start over on the dashboard); a run never changes a Client's input files.

## Commands

Every command takes the Client's name (its folder under `clients/`) and `--clients DIR` to use another folder of Clients.

| Command | What it does |
|---|---|
| `outreach run <client> <YYYY-MM-DD>` | Runs one day. Prints the report and saves it in `reports/`. Exit code 0 completed, 3 completed with deferred items, 1 stopped (alert written) |
| `outreach queue <client>` | The Approval queue: each Draft's recipient, Thread, subject, text, the Facts it used, what it answers, any Guidance and whether a person edited it |
| `outreach approve <client> <draft>` / `--all` | Approves one Draft or every queued Draft: written to the Outbox file, its Business Contacted. Nothing is sent |
| `outreach edit <client> <draft> [--file FILE]` | Replaces a queued Draft's body (from a file or standard input). The code checks run on the edit; the subject and unsubscribe line are kept by code |
| `outreach reject <client> <draft>` | Rejects a queued Draft. Its Business is not redrafted |
| `outreach outbox <client>` | Every approved email, in the order approved |
| `outreach thread <client> <thread>` | A Thread's messages in order (a Thread is named by its first Prospect's id, such as `B-01`) |
| `outreach handoffs <client>` | The open Hand-offs, each with its cause, one-line summary, the words it was asked in and any failed Draft |
| `outreach resolve <client> <hand-off> --note TEXT` | Closes a Hand-off with a note and no email |
| `outreach draft <client> <hand-off> --guidance TEXT` | Answers a Hand-off: the Writer drafts an email from your Guidance, and it goes through the same checks into the queue |
| `outreach runs <client>` | The run log: every run's status, what it read, counts, calls, tokens and cost per role, and the cost of drafting from Guidance outside runs |
| `outreach decisions <client> [--run N]` | One run's decisions (the latest run's by default): each item's outcome, rule and one-line reason, in the order made |
| `outreach serve <client> [--port 8000]` | The dashboard and its API for one Client, at http://127.0.0.1:8000/ |
| `outreach-mcp [--clients DIR]` | The MCP server; see [docs/mcp-server.md](docs/mcp-server.md) |

Prefix each with `uv run` (or activate `.venv`).

## The daily schedule

The run date is always an argument; the pipeline never reads it from the clock. A schedule supplies it from the shell. This crontab entry runs Perfect Score's day at 6 am Brisbane time, with Brisbane's date as the run date:

```
CRON_TZ=Australia/Brisbane
0 6 * * * cd /path/to/perfectscore && $HOME/.local/bin/uv run outreach run perfect-score "$(TZ=Australia/Brisbane date +\%F)" >> $HOME/perfect-score-runs.log 2>&1
```

`%` must be escaped as `\%` in a crontab. `CRON_TZ` is understood by cronie (most Linux distributions); where it isn't, write the hour in the machine's time zone. The `TZ=` before `date` keeps the run date Brisbane's whatever the machine's zone is.

The exit code says how the run went: 0 completed; 3 completed with deferred items (a model call failed; run the same date again to pick up only those items); 1 stopped (the alert in `clients/perfect-score/alerts/` says why; fix the file and run the same date again). A schedule that fires twice is harmless: a date already run reports "nothing new" and changes nothing. A Claude scheduled task can run the same command.

## The dashboard

```
uv run outreach serve perfect-score
```

Open http://127.0.0.1:8000/. It is served by the same Python process from committed, pre-built files (React and Vite), needs no Node, loads nothing from another site, and runs locally for one person. It has three screens:

- **Threads**, where a person works: every Business that needs them, filtered by Needs you, Approval queue, Hand-offs, Outbox and All. Picking one shows its Thread in order, any open Hand-off and any waiting Draft, with why it was drafted, what it was checked against and what it was written from. Under a waiting Draft: Approve, Edit and Reject (the A and R keys work too), and Approve all above the list. An open Hand-off has one box: draft from it as Guidance, or close it without an email. Every action that can't be undone asks first.
- **Runs**: every run with its status and counts; for the run picked, every Prospect, reply and Fact change with its outcome, rule and reason (filterable by outcome), and the calls, tokens and cost by role. A stopped run shows its alert.
- **Setup**, read-only: the identity, the Skill, the Field rules, Judgement rules and Guarantees, the Hand-off topics, Stop keywords and promise wording, the Fact sheet in force with each change, and the never-contact list. It is read from the Client's folder each time, so a rule change shows at once. No endpoint changes a rule or a setting, and no secret is ever shown.

### Walking a client through the three runs

The top bar of every screen has a simulation control that runs the Client's inbox dates in order. It uses the real model from `.env`, so each walk-through costs money (about $0.10 for the three runs). It calls the same core function as `outreach run`, so the same rules, Guarantees and safe failure apply, each run's report is saved in `reports/` as from the command line, and the run date is always an inbox folder's date, never the clock.

1. With a filled-in `.env`, start `uv run outreach serve perfect-score` and open the dashboard. If the Client has been run before, press **Start over** and confirm: it clears the Client's memory, its Outbox file, its alerts and its run reports, and never touches its input files (rules, identity, Skill, Fact sheet, do-not-contact list, inboxes).
2. Press **Run 21 Dec 2026**. The control says the date is running; when the run ends, the Runs screen opens on it. Show the decisions: six drafted and eight skipped, each with its rule and reason, B-04's planted instruction flagged and ignored, and the cost by role.
3. Open **Threads**, show a first email with the Facts it used and its checks, then **Approve all** and confirm. The brief assumes every Day 1 Draft is approved before Day 2.
4. Press **Run 22 Dec 2026**. On the Runs screen show the Fact change, the five replies and the two new Prospects. In Threads show B-02's Stop (Suppressed for good, no action offered), B-01's Draft beside its referral-fees Hand-off, B-03's answer to a guarantee, B-09's refusal of a customer's details, and B-14's call-back Hand-off. A Hand-off can be answered with Guidance there and then.
5. Press **Run 22 Dec 2026 again without the Fact sheet**. The Fact sheet file is moved aside for that run only and put back afterwards, whatever happens. The run stops before any model call; the Runs screen shows the stopped run and its alert, and nothing else changes.
6. **Start over** to show it again.

The control works from whatever inbox dates the Client folder holds, so the second Client's two days run the same way. One run goes at a time: a second request while one is going is refused with a reason. If the server stopped in the middle of the run without the Fact sheet, the file left as `fact-sheet.csv.moved-aside` is put back by the next action.

## How it's built

### The run

`outreach run` calls one core function, `run_day(client folder, run date, model)`, in this order:

1. **Fact sheet check.** The Fact sheet is read before anything else. Missing, empty or unparseable, the run stops (see [Safe failure](#safe-failure)).
2. **Load the Client** from its folder: rules, identity, Skill, do-not-contact list, and the day's inbox (Prospects, replies and Fact changes, any of which may be absent). A rules or identity file that fails validation stops the run the same way, naming the problem.
3. **Fact changes.** The effective Fact sheet is the Fact sheet file with every change dated on or before the run date applied in order; the file itself is never rewritten. Each change is recorded as a decision that names the queued Drafts that used the old detail and every approved email that quoted it, or says none did.
4. **Replies**, before any Prospect, so a Stop received overnight is in force before anything is drafted. Each is matched to its Thread and checked for a Stop by keyword in code, then read by the Decider against the whole Thread and the Fact sheet: Stop; each question the Fact sheet covers, with the Facts that answer it; each it doesn't, with a one-line summary and the words it was asked in; or unsure. Covered questions are answered in one Draft; each uncovered one, and every question on a Hand-off topic, becomes a Hand-off. A mixed reply gets both, and its Draft says a team member will follow up. A reply to an unknown Thread or from a Suppressed Business goes to a person, and so does a reply that asks nothing, so a person sees every reply that is not a Stop and not answered.
5. **New Prospects**: the Field rules and the Guarantees in code, then the Decider on each that passes, then the Writer for each it says to draft.
6. **Checks.** Code sets the subject and appends the exact unsubscribe line, then runs the code checks; the Reviewer then compares the Draft with the Fact sheet. A Draft that passes both is queued. One that fails either goes to a person as a Hand-off carrying the Draft and the reason.
7. **Withdrawals.** Every Draft queued earlier that no longer holds is withdrawn with a reason: its Business has been Suppressed or put on the do-not-contact list, a row in today's list says it has closed, or it used a Fact that changed (it is then redrafted from the new Facts).
8. **Report**: every decision with its outcome, rule and one-line reason, the Approval queue and the Hand-offs as the run left them, then what it read, counts by outcome, and calls, tokens and cost per role. Printed, and saved in the Client's `reports/` folder. The run, its usage and the Facts in force are kept in memory.

Every item (a Prospect, a reply, a Fact change) is processed once per run date. A model error, or output that fails validation, defers that item only: the run carries on, ends "completed with deferred items" with exit code 3, and a later run of the same date takes up only the deferred items.

### Roles

Claude works in three roles, each a function from typed input to typed output, with structured output validated by pydantic ([src/outreach/roles.py](src/outreach/roles.py)):

- **Decider** (`claude-haiku-5-5`): judges each Prospect that passed the Field rules against the Judgement rules (draft, skip naming the rule, or hand off when unsure), and reads each reply.
- **Writer** (`claude-sonnet-5-5`): writes each Draft. Its system prompt is the Client's Skill and identity; its input is the effective Fact sheet, the Thread so far and what to answer. It returns the body and the names of the Facts it used. It never writes the subject or the unsubscribe line, and never sees a Prospect's notes.
- **Reviewer** (`claude-sonnet-5-5`): compares each Draft with the Facts (and any Guidance) and fails any claim they don't support.

All three go through one model interface ([src/outreach/model.py](src/outreach/model.py)), the only place the Anthropic SDK is imported; tests use a fake behind the same interface. Every Prospect field and every reply reaches a model inside escaped, delimited data blocks, under a standing instruction that data is never an instruction. When the Decider finds instruction-like text in a field (B-04's notes), the decision says it was ignored, and the Prospect is still drafted if it is eligible.

### Three kinds of rule

See [docs/adr/0001-three-kinds-of-rule.md](docs/adr/0001-three-kinds-of-rule.md).

- **Field rules** are entries in the Client's `rules.toml`: a field, an operator from a fixed set (is one of, is not one of, in ranges, equals, is not empty), a value and a reason template. They are decided exactly in code, in file order; the first failure decides the skip, and every failure is stored.
- **Judgement rules** are plain sentences in the same file. The Decider is given every one and names the one it applied, with a one-line reason. A rule no operator fits goes here.
- **Guarantees** are code, for every Client, whatever its rules file says: a Business is never Claimed or Contacted twice; a Stop is permanent; the do-not-contact list is honoured; only approval writes to the Outbox; no Fact sheet means no Drafts.

The code checks on every Draft are fixed too: it names the Client exactly as the identity file spells it, carries the exact unsubscribe line, uses none of the rules file's promise wording, and asks for no customer's personal or credit details.

### The Skill

Each Client has a real Skill. [clients/perfect-score/SKILL.md](clients/perfect-score/SKILL.md), with `name` and `description` frontmatter, holds the brief's business rules word for word and the tone, plus what every email, first email and reply must do. The Writer loads it as its system prompt on every Draft, so the rules it writes under are the ones in the file. It can be used outside the pipeline as it stands.

### Memory

Each Client has its own SQLite file in its own folder (`clients/<client>/memory.sqlite3`), so nothing leaks between Clients. It holds the Prospects seen; each Business (by lower-cased email domain) and its state (new, Claimed, Contacted, Suppressed); each Thread's messages in order; every Draft with its status, subject, Facts used, the result of each check, the Reviewer's verdict, any Guidance and any edit; the Outbox entries; Hand-offs with their cause, summary and Guidance; Suppressions with their source; one decision per item per run; the Facts in force at each run; the processed-item keys; and each run's counts, calls, tokens and cost per role. Day 2 knows everything Day 1 did: B-16 is skipped because B-01's Business is already Contacted, and B-02 stays Suppressed for good.

### Safe failure

A missing, empty or unparseable Fact sheet stops the run before any model call: an alert file is written to the Client's `alerts/` folder with the date, the path and the cause, a stopped run is logged, and the command exits with code 1. Nothing else in memory changes, and nothing is ever taken from an earlier run's Facts. The check comes before the "already run" check, so re-running a finished date without a Fact sheet still fails. Drafting from a Hand-off is refused the same way.

### Approval and the Outbox

One core function approves a Draft. In one transaction it marks the Draft approved, appends it to its Thread, marks the Business Contacted and records the Outbox entry; then it appends the entry to the Client's `outbox.jsonl` (one JSON object per line: Draft, Thread, Business, recipient, subject, text, time approved). Nothing else writes to the Outbox. Approval re-checks the Guarantees, so a Draft whose Business was Suppressed after it was queued is refused, as is a withdrawn, rejected or already approved Draft. Approval also refuses a Draft that used a Fact changed since it was written, until a run of the date of the change has redrafted it, so an email never goes out quoting a Fact no longer true.

### Answering a Hand-off with Guidance

A person can answer a Hand-off from inside it: they type Guidance, the Writer drafts the email from the Fact sheet, the Thread and that Guidance, and the Draft goes through the same code checks and the Reviewer into the same Approval queue. Approving it resolves the Hand-off. A Thread never has two Drafts waiting, so a reply that was split into a Draft and a Hand-off goes back as one email once the Hand-off is answered.

This keeps to the brief's rule to answer only from the Fact sheet and hand the rest to a person: the person supplies the answer, the Writer only words it, the queue shows which part came from the person (the Guidance is shown beside the Draft), and a person approves it. Guidance is used for that one Draft only and never becomes a Fact. It can't switch off a Guarantee or a code check: promise wording or a request for customer details still fails, and a Suppressed Business is refused before any model call. The Reviewer passes a claim only if the Fact sheet or the Guidance supports it.

### Editing a Draft

A person can edit a waiting Draft's text before approving it. Only the body is edited: code keeps the subject and appends the exact unsubscribe line. Every code check runs on the edited text, and an edit that fails one is refused with the check and its reason, leaving the Draft as it was. The Reviewer is not asked again. The Writer's original is kept, and the Draft is marked as edited by a person.

This keeps to the brief in the same way as Guidance: the person who changed the words approves them, code still enforces the Guarantees and the fixed checks, and the Draft shows which version came from the Writer.

### The MCP server

A small stdio MCP server over the same core lets another Claude agent log a contact made outside the pipeline, or open a Hand-off, for a named Client. Both are subject to the Guarantees, and neither can approve a Draft or write to the Outbox. With `HANDOFFS_THROUGH_MCP_SERVER=true` in `.env`, a run opens its own Hand-offs through it. How to start it and register it with Claude Code or Claude Desktop: [docs/mcp-server.md](docs/mcp-server.md).

### Code

| Where | What |
|---|---|
| [src/outreach/\_\_init\_\_.py](src/outreach/__init__.py) | The core's public interface: the command line, the API and the MCP server call only what it exports |
| [run.py](src/outreach/run.py), [replies.py](src/outreach/replies.py), [drafting.py](src/outreach/drafting.py) | The run: deciding each item, reading and answering replies, and writing and checking a Draft (shared with Guidance) |
| [approval.py](src/outreach/approval.py), [guidance.py](src/outreach/guidance.py), [handoffs.py](src/outreach/handoffs.py), [reads.py](src/outreach/reads.py) | A person's actions on a Draft and logging a contact; drafting from Guidance; opening and closing Hand-offs; what is read back from memory |
| [src/outreach/client.py](src/outreach/client.py) | Reads a Client folder into a validated object; all file reading is here |
| [src/outreach/rules.py](src/outreach/rules.py) | Field rule operators and the Guarantees |
| [src/outreach/checks.py](src/outreach/checks.py) | The code checks on every Draft |
| [src/outreach/roles.py](src/outreach/roles.py) | The Decider, Writer and Reviewer: every word a model is sent |
| [src/outreach/model.py](src/outreach/model.py) | The model interface and the real model |
| [src/outreach/settings.py](src/outreach/settings.py) | Where the project's files are, the clock, and the environment file's settings, read once: what the adapters share |
| [src/outreach/mcp_handoffs.py](src/outreach/mcp_handoffs.py) | Opening a run's Hand-offs through the MCP server, when the environment file says so |
| [src/outreach/memory.py](src/outreach/memory.py) | Every database read and write |
| [src/outreach/simulation.py](src/outreach/simulation.py) | The dashboard's simulation control: the next inbox date, the run without the Fact sheet, starting over |
| [src/outreach/report.py](src/outreach/report.py) | The saved run report and the views it is built from (decisions, queue, Hand-offs), and the run log |
| [src/outreach/cli.py](src/outreach/cli.py) (with [cli_text.py](src/outreach/cli_text.py)), [api.py](src/outreach/api.py), [mcp_server.py](src/outreach/mcp_server.py) | Thin adapters over the core |
| [dashboard/](dashboard/) | The dashboard's source and its committed build (`dist/`) |
| [clients/perfect-score/](clients/perfect-score/) | The Client: rules, Skill, Fact sheet, identity, do-not-contact list and dated inboxes, with the brief's data unchanged |

Nothing about Perfect Score is in the code: a test checks that none of its words (name, licence, Hand-off topics, types, postcodes, Prospect ids) appear in `src/`, `scripts/` or the dashboard's source.

## How each required item is met

- **R1, an orchestrator calling Claude in at least two roles.** `run_day` is plain code that calls three roles: the Decider (decides and matches), the Writer (writes) and the Reviewer (checks). Rule checks are ordinary code.
- **R2, the approval queue enforced in code.** Drafts that pass their checks are queued; one core function, `approve`, is the only code that writes to the Outbox, and only for a queued Draft whose Business may still be contacted. Approval is a command (`outreach approve`) or a button on the dashboard. Nothing is sent anywhere.
- **R3, memory between runs.** One SQLite file per Client. Day 2 knows Day 1: a Business is identified by its email domain and never Claimed or Contacted twice (B-10 on Day 1, B-16 on Day 2), and a Stop Suppresses the whole Business for good (B-02); any Draft waiting for it is withdrawn, and approval refuses it.
- **R4, Day 2 handling.** The run reads Day 2's new Prospects, replies and Fact change. Replies that need a person become Hand-offs with a one-line summary (B-01's referral fees, B-14's call-back). The Fact change applies to that run and every later one; anything queued that used the old detail is withdrawn and redrafted, and the decision names any approved email that quoted it.
- **R5, fail safe.** No Fact sheet: the run stops before any model call or Draft, writes an alert, logs a stopped run and exits with code 1 (Run 3).
- **R6, every decision explained in one line.** Every Prospect, reply, Fact change and withdrawal gets a decision with its outcome, the rule that decided it and a one-line reason, in the run report and on the Runs screen.
- **R7, a Claude Skill used by the Writer.** [clients/perfect-score/SKILL.md](clients/perfect-score/SKILL.md) holds the business rules and tone, and is the Writer's system prompt on every Draft.
- **B1, an MCP server** for logging a contact and creating a Hand-off, which the pipeline uses for its own Hand-offs when enabled. The three runs above opened their Hand-offs directly (the default).
- **B2, a run log** with counts, tokens and cost per run and per role: `outreach runs`, the end of every report, and the Runs screen.
- **B3, a schedule**: the crontab entry above.

## Adding a Client or changing a rule

A Client is a folder under `clients/`; nothing about a Client is in code. [tests/clients/tidewater/](tests/clients/tidewater/) is a made-up second Client (a Melbourne mortgage broker writing to real estate agents and conveyancers, with its own column names, rules, Skill and Fact sheet) that runs end to end with no code change.

To add one, make `clients/<name>/` with:

| File | What it holds |
|---|---|
| `SKILL.md` | The Skill: frontmatter `name` (lower case and hyphens) and `description`, then the business rules and tone |
| `rules.toml` | `[columns]` maps field names to the Prospect list's column headings (`id`, `business` and `email` are required; `notes` is never shown to the Writer); `[[field_rules]]`; `[[judgement_rules]]`; `[first_email] leave_out_facts`; `[draft_checks] promise_wording`; `[handoffs] topics`; `[stops] keywords`. [Perfect Score's](clients/perfect-score/rules.toml) explains each |
| `identity.toml` | `name` as it must appear, `sender_name`, `sign_off`, the exact `unsubscribe_line`, `first_email_subject`, and an optional `tagline` for the dashboard |
| `fact-sheet.csv` | Columns `fact,detail` |
| `do-not-contact.csv` | Columns `email_domain` and optionally `added` |
| `inbox/YYYY-MM-DD/` | Any of `prospects.csv`, `replies.csv` (`thread,received_at,message`) and `fact-changes.csv` (`fact,new detail`) |

Then `uv run outreach run <name> <date>`. To change a rule, edit `rules.toml`: the next run uses it, and the Setup screen shows it at once. A Field rule's values (types, postcode ranges, the allowed email source) are a one-line edit; a rule no operator fits is added as one sentence under `[[judgement_rules]]`. When a later list has a row for a Business with a Draft waiting and the row fails a Field rule, that Draft is withdrawn; a rule about the contact rather than the Business opts out with `withdraws_queued_draft = false`, as Perfect Score's two email rules do, so another contact at the same Business failing it withdraws nothing. A rules file that doesn't parse, or names an unknown operator or field, stops the run with a message naming the problem. The Guarantees and the code checks hold whatever the file says.

## Checks and tests

```
uv run scripts/check.py           # ruff, formatting, mypy (strict), pytest, then the dashboard's types, typecheck, tests and build
uv run pytest -m live_model       # the live-model checks: Day 1 and Day 2 on the real model, about $0.10
```

The tests drive the core's public interface (the same functions the command line calls) against a temporary copy of a Client folder, with a fake model, and assert on what a person could see: decisions and reasons, the queue, Hand-offs, the Outbox file, alerts and exit codes. The main test runs the brief's three runs and checks the answer key row by row. The live-model checks assert outcomes and rules only, never wording, and are skipped by default. `check.py` needs Node and npm for the dashboard's part.

Four things are faked or passed in, and nothing else: the model, the run date, the time of a person's action, and the Client folder. Two accepted exceptions sit at the edges of the model and Hand-off seams: the real model's own tests replace the network under the Anthropic SDK (`AnthropicModel(..., transport=...)`), so they exercise the real implementation without a call; and the simulation API's tests choose how a run opens its Hand-offs (overriding `get_handoff_opener`), the MCP side of the same seam, so they never start the MCP server.

## What is unfinished

- **The real Drafts need a person's reading.** Every Draft in the committed outputs passed the code checks and the Reviewer and was read by the builder against the brief's business rules, but the criterion that a person reads every real Draft before the outputs are committed is Liam's to meet. Things to look at: B-01's and B-03's replies are each longer than the message they answer, though each now opens with its answer and has no introduction; B-04's first email greets the "Surf City Property Management rentals team", from its address; B-09's reply is a Hand-off, not a Draft (see [where it misses](#where-it-misses)).
- **The Loom** (at most five minutes, unedited, showing the three runs, the queue, the reasons and the Hand-offs) is Liam's to record, as are the private GitHub repository with the owner invited and the Stage 2 rehearsal (a made-up Client by hand against the clock, one Field rule changed and one Judgement rule added).
- **Some reply rules are instructions to the Writer, not code checks**: a reply shorter than the message it answers, not repeating the first email, and naming no time for a follow-up. The Reviewer is told a follow-up line may name no time or day, but nothing checks length or repetition, and the real replies are longer than the questions they answer.
- **The Reviewer is a model, not a guarantee.** In an earlier real try at Run 1 it failed a claim in one email and passed the same claim in another. The code checks and a person's approval are what can be relied on.
- **Contacts logged through the MCP server don't appear on the dashboard**: such a Business has no messages or Drafts, so the Threads list leaves it out (`outreach thread` shows it as Contacted). See [docs/mcp-server.md](docs/mcp-server.md) for the rest.
- **The simulation's run buttons don't ask for confirmation** (only Start over does), and its one-run-at-a-time lock is inside the server, so it doesn't stop an `outreach run` from the command line at the same moment.
- **Below 768 px wide** the dashboard stacks and the page scrolls as one document; at 768 px and wider it fills the window and only the parts with long content scroll.
- **Design rulings.** The linked dashboard design and the spec disagreed in eighteen places (for example how a failed Draft, a resolved Hand-off, the Outbox rows and the top bar's run status are shown). Each was settled by one rule, that the spec sets behaviour and the design sets look, and is provisional until Liam confirms it. [docs/reference/design-rulings.md](docs/reference/design-rulings.md) gives each disagreement and its ruling, for Liam to confirm or overrule.
