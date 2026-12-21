# Partner outreach

A daily outreach pipeline with a person in the loop. For each Client (the business the outreach is for), it checks new Prospects against the Client's rules, writes first emails and replies with Claude, remembers every Thread, and hands anything it can't answer from the Client's Fact sheet to a person. A person approves every email. Nothing is ever sent: approved emails are written to an Outbox file.

It runs from the command line or from a dashboard, locally or hosted at https://perfectscore.pixeldev.com.au (see [Hosting](#hosting)). The words used here (Client, Prospect, Business, Thread, Draft, Hand-off, Stop, Guidance and so on) are defined in [GLOSSARY.md](GLOSSARY.md).

## Contents

- [Quick start](#quick-start)
- [Configuration](#configuration)
- [The dashboard](#the-dashboard)
- [The command line](#the-command-line)
- [Clients](#clients)
  - [Making a new Client](#making-a-new-client)
- [Architecture](#architecture)
- [MCP server](#mcp-server)
- [Hosting](#hosting)
- [Scheduling](#scheduling)
- [Development](#development)
- [Limitations](#limitations)

## Quick start

You need [uv](https://docs.astral.sh/uv/) and an Anthropic API key. uv installs Python 3.14 and every package.

```
uv sync
cp .env.example .env                    # then put your API key in .env
uv run outreach serve perfect-score     # the dashboard, for the example Client
```

Open http://127.0.0.1:8000/ and press **Run** in the top bar to run the Client's first day. Approve its Drafts on the Threads screen, then run the next day.

The same from the command line:

```
uv run outreach run perfect-score 2026-12-21      # run one day
uv run outreach queue perfect-score               # see the Drafts waiting
uv run outreach approve perfect-score --all       # approve them: written to the Outbox file
uv run outreach run perfect-score 2026-12-22      # the next day: replies, changes, new Prospects
```

`clients/perfect-score/` is the example Client that ships with the project. Reports from three runs of it are in [outputs/](outputs/).

## Configuration

Settings live in `.env` in the project folder. Git ignores it; [.env.example](.env.example) lists every setting. The code has no defaults: a run names any missing setting it needs and refuses to start.

| Setting | What it is |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `DECIDER_MODEL`, `WRITER_MODEL`, `REVIEWER_MODEL` | The model each role in a run asks (see [Roles](#roles)) |
| `BRIEF_READER_MODEL` | The model the Brief reader asks when New Client reads a brief. A run doesn't need it or its prices; without them, New Client says so and you fill in the rules, identity and Skill by hand |
| `<ROLE>_INPUT_USD_PER_MTOK`, `<ROLE>_OUTPUT_USD_PER_MTOK` | Each model's price per million tokens in and out (`<ROLE>` is `DECIDER`, `WRITER`, `REVIEWER` or `BRIEF_READER`), used to cost each run in the run log and each reading of a brief |
| `HANDOFFS_THROUGH_MCP_SERVER` | Optional, `false` by default. `true` makes a run open its Hand-offs through the MCP server (see [MCP server](#mcp-server)) |

No secret is ever shown on the dashboard or written to a report.

One thing is read from the process's environment rather than `.env`: `OUTREACH_PUBLIC_HOSTS`, the host names `outreach serve` is reached at besides this machine, when its `--public-hosts` option isn't given (see [The command line](#the-command-line)).

## The dashboard

```
uv run outreach serve [client] [--port 8000] [--clients DIR]
```

One dashboard serves every Client in the clients folder. The Client named only says which one it opens on; without one it opens on the first by name. The dashboard is served by the same Python process from committed, pre-built files (React and Vite), beside the [MCP server](#mcp-server) at `/mcp`. It needs no Node, loads nothing from another site, and has no login of its own: run locally it is for one person, and hosted it is behind the site's password (see [Hosting](#hosting)). Actions that can't be undone ask first.

The **sidebar** lists every Client by name and short line. Picking another opens the same screen for it, and the address names the Client and screen, so a copied link opens them again. A Client folder added while the server runs shows without a restart; one whose identity file is not valid is still listed, and its Setup screen says why. **New Client** makes a Client from the dashboard (see [Making a new Client](#making-a-new-client)).

- **New Client** has two steps. First, one box for the business's brief, with **Read brief** and **Start without a brief**. **Read brief** splits the brief's data in code and asks the Brief reader (Claude) to propose the rules, identity and Skill. Then the review: the identity, Skill, rules, Fact sheet, do-not-contact list and inbox files in the same forms Setup uses, each inbox file with its date to confirm or set, any file pasted or uploaded on its own, and whatever in the brief could not be placed. Over it, **Proposed by Claude** gives the model, tokens and cost of the reading. Any part that would stop a run shows its reason beside it from the start (a column mapping a business list doesn't fit shows beside the rules and that list), and each part is checked again a moment after it is edited, so a reason goes once its part is fixed. If Claude could not propose (no Brief reader settings, a refusal, a model error), the reason shows there instead and the review opens with the brief's data and empty forms. **Create** checks every part as a run reads its file and writes the Client's folder only if all pass; otherwise each part's reason shows beside it and everything typed is kept. Once made, the Client's Setup screen opens and it is in the sidebar. Leaving the review before **Create** asks first, and saves nothing.
- **Threads** is where a person works. Every Business that needs them, filtered by Needs you, Approval queue, Hand-offs, Outbox and All. Picking one shows its Thread in order, then, under **Waiting for you**, any open Hand-off and any waiting Draft. A waiting reply that leaves out a question on an open Hand-off says so: answer the Hand-off first and the reply is rewritten to answer it too. Once that reply is approved, the Hand-off is a **Follow-up owed**, in the Thread and the list alike, until its follow-up is approved or it is closed. Each email and Draft, and each Outbox row, says whether it is a first email, a reply or a follow-up, as its Draft stored it. Beside a Draft: why it was drafted, what it was checked against, and what it was written from. Under a waiting Draft are **Approve**, **Edit** and **Reject** (the A and R keys work too), with **Approve all** above the list. An open Hand-off has one box: draft an email from it as Guidance, or close it without an email.
- **Runs** lists every run with its status and counts. For the run picked: every Prospect, reply and Fact change with its outcome, rule and one-line reason (filterable by outcome), and the calls, tokens and cost by role. A stopped run shows its alert.
- **Setup** shows what the pipeline works from: the identity, the Skill, the Field rules, Judgement rules and Guarantees, the Hand-off topics, Stop keywords and promise wording, the Fact sheet in force with each change applied, the never-contact list, and the inbox days. It is read from the Client's folder on each visit, so a change to a file shows at once. Every part but the Guarantees is edited here:
  - **Rules**, **Words and topics**, **Skill** and **Identity** have **Edit**, which turns the section into a form. Rules holds the Field rules (each a name, a field, a test, its values, a reason and whether it withdraws a waiting Draft; added, moved up or down, or removed), the Judgement rules, the column mapping and the Facts a first email leaves out. Words and topics holds the Hand-off topics, Stop keywords and promise wording. Skill is its name, description and body; Identity is the name, sender, first subject, sign-off, unsubscribe line and the line under the name. A save writes the whole file with its explanatory comments, so it reads like one written by hand.
  - **Fact sheet** and **Never contact** have **Edit**: the file's text in a box, **Upload** to fill it from a CSV file, then **Save** or **Cancel**. The Fact sheet in force, with each change applied, still shows below.
  - A part whose file a run couldn't read shows the path and the reason, and **Edit as text**: the file's text in a box, saved through the same check.
  - Every box of CSV, here and in New Client, shows its rows as a table under it as you type.
  - **Inbox days** lists every date with its business list, Fact changes and replies (rows in each) and whether it has been run. **Paste days** takes later days written as a brief writes them ("DAY 3 NEW BUSINESSES" and its CSV, "DAY 3 REPLIES" and its CSV), places each block the way New Client does, dates a day the text gives no date for on the day after the last inbox date, and saves each date once you confirm the dates; a Fact sheet or do-not-contact list in the text is listed, not saved. **Add a date** starts on the day after the last and takes any of the three files, pasted or uploaded; **Change** on a date not yet run replaces its files, and an emptied box removes one. A date added after the others is offered next by the top bar's **Run <date>**, and its replies answer Threads from earlier days.
  - Each save is made first in a copy of the Client's files and checked there as a run reads them, and writes nothing if a run would stop on it: the reason (the run's own message, naming the file and the problem) shows beside the buttons and the input is kept. A save of several files puts them in place together: if one can't be, the others are put back. A save is refused while a run of the Client is going, and a date that has been run can't change ("Already run: Start over first"). No save touches memory, the Outbox file, alerts or reports; the next run uses the new files, and earlier runs keep their decisions.

The **top bar** of every screen has a control that runs the Client's days from the dashboard, using the real model from `.env`:

- **Run <date>** runs the earliest inbox date that hasn't been run, through the same code as `outreach run`. The run date is always the inbox folder's date, never the clock.
- **Run <date> again without the Fact sheet**, offered once every date has run, shows safe failure: the Fact sheet is moved aside for that run only and put back afterwards, and the run stops with its alert.
- **Start over** clears the Client's memory, Outbox file, alerts and reports, after a confirmation. It never changes the Client's input files.

One run goes at a time, whether the dashboard or `outreach run` started it: the top bar shows a run going from the command line too, and anything asked for meanwhile (another run, Start over, a save on Setup) is refused with what is going, such as "The run of 2026-12-22 is still going; wait until it ends".

## The command line

Every command takes the Client's name (its folder under `clients/`) and `--clients DIR` to use another folder of Clients. Prefix each with `uv run`, or activate `.venv`.

| Command | What it does |
|---|---|
| `outreach run <client> <YYYY-MM-DD>` | Runs one day. Prints the report and saves it in the Client's `reports/` |
| `outreach queue <client>` | The Approval queue: each Draft's recipient, Thread, subject, text, the Facts it used, what it answers, any Guidance and whether a person edited it |
| `outreach approve <client> <draft>` / `--all` | Approves one Draft, or every queued Draft: written to the Outbox file, and its Business becomes Contacted |
| `outreach edit <client> <draft> [--file FILE]` | Replaces a queued Draft's body, from a file or standard input. The code checks run on the edit; code keeps the subject and the unsubscribe line |
| `outreach reject <client> <draft>` | Rejects a queued Draft. Its Business is not redrafted |
| `outreach outbox <client>` | Every approved email, in the order approved |
| `outreach thread <client> <thread>` | A Thread's messages in order. A Thread is named by its first Prospect's id |
| `outreach handoffs <client>` | The open Hand-offs, each with its cause, one-line summary, the words it was asked in and any failed Draft |
| `outreach resolve <client> <hand-off> --note TEXT` | Closes a Hand-off with a note and no email |
| `outreach draft <client> <hand-off> --guidance TEXT` | Answers a Hand-off: the Writer drafts an email from your Guidance, and it goes through the same checks into the queue |
| `outreach runs <client>` | The run log: each run's status, what it read, counts, calls, tokens and cost per role |
| `outreach decisions <client> [--run N]` | One run's decisions (the latest run's by default): each item's outcome, rule and one-line reason |
| `outreach serve [client] [--host HOST] [--port PORT] [--public-hosts NAMES]` | The dashboard and its API, and the MCP server at `/mcp`, for every Client in the clients folder. It opens on the Client named, or else the first by name. `--public-hosts` names the hosts it is reached at besides this machine, comma-separated, such as a proxy's; the MCP server refuses any other. Without it, the environment variable `OUTREACH_PUBLIC_HOSTS` gives them in the same form |
| `outreach-mcp [--clients DIR]` | The MCP server over stdio |

`outreach run` exits with **0** when the run completed, **3** when it completed with deferred items (a model call failed; run the same date again to pick up only those), and **1** when it stopped (an alert in the Client's `alerts/` says why) or could not start, such as while the dashboard runs the same Client (it says why). Running a date that has already run reports "nothing new" and changes nothing. A date with nothing in it (a business list holding only its header, say) is logged as a completed run with no decisions the first time, so the dashboard moves on to the next date.

## Clients

A Client is a folder under `clients/`. Nothing about any Client is in code, so adding one or changing a rule is a file edit. [tests/clients/tidewater/](tests/clients/tidewater/) is a second, made-up Client with its own column names, rules, Skill and Fact sheet, which runs with no code change.

| File | What it holds |
|---|---|
| `SKILL.md` | The Skill: frontmatter `name` (lower case and hyphens) and `description`, then the business rules and tone. The Writer uses it as its system prompt |
| `rules.toml` | `[columns]` maps field names to the Prospect list's column headings (`id`, `business` and `email` are required; `notes` is never shown to the Writer), then `[[field_rules]]`, `[[judgement_rules]]`, `[first_email] leave_out_facts`, `[draft_checks] promise_wording`, `[handoffs] topics` and `[stops] keywords`. [The example's](clients/perfect-score/rules.toml) comments explain each |
| `identity.toml` | `name` exactly as it must appear, `sender_name`, `sign_off`, the exact `unsubscribe_line`, `first_email_subject`, and an optional `tagline` for the dashboard |
| `fact-sheet.csv` | Columns `fact,detail`: the only source of answers |
| `do-not-contact.csv` | Column `email_domain`, and optionally `added`. An entry may be a domain, `@domain` or an email address, and covers the domain's subdomains |
| `inbox/YYYY-MM-DD/` | One folder per run date, holding any of `prospects.csv`, `replies.csv` (`thread,received_at,message`) and `fact-changes.csv` (`fact,new detail`). A folder named any other way, such as `20261230`, is not an inbox date, and no file in it is read |

A run writes into the Client's folder: its memory (`memory.sqlite3`), its Outbox file (`outbox.jsonl`), a report per run (`reports/`) and an alert per stopped run (`alerts/`). Beside the folder, in `clients/`, is its lock file, `.<client>.lock` (see [One at a time](#one-at-a-time)). Git ignores all five. A run never changes a Client's input files.

**To add a Client**, use **New Client** on the dashboard (see [Making a new Client](#making-a-new-client)), or make `clients/<name>/` with the files above by hand and run `uv run outreach run <name> <date>`. Either way the folder holds the same plain files. A file that fails validation stops the run with a message naming the file and the problem.

**To add a day**, press **Paste days** under Inbox days on Setup and paste the day as a brief gives it, or **Add a date** and paste or upload its business list, Fact changes and replies (any of them), or make `inbox/YYYY-MM-DD/` by hand. A Client has as many days as it has inbox dates. The simulation runs the earliest date not yet run, so a day added after the others is run next. The Fact sheet and the do-not-contact list are replaced the same way, with **Edit** in their sections.

**To change a rule**, press **Edit** in its section on Setup, or edit `rules.toml`. The identity and the Skill change the same way. The next run uses the change, and the Setup screen shows a file edit at once.

- A Field rule's values (types, ranges, an allowed value) are a one-line edit.
- A rule no operator fits is one sentence under `[[judgement_rules]]`.
- When a later list has a row for a Business with a Draft waiting, and the row fails a Field rule, that Draft is withdrawn. A rule about the contact rather than the Business opts out with `withdraws_queued_draft = false`, so another contact at the same Business failing it withdraws nothing.

The Guarantees and the code checks hold whatever the file says.

### Making a new Client

1. **Paste.** Press **New Client** in the sidebar, paste the business's brief (its rules as prose, its data as CSV blocks under headings naming each day) and press **Read brief**. Code places each block by its header row: `fact,detail` is the Fact sheet, `fact,new detail` Fact changes, `email_domain,...` the do-not-contact list, `thread,received_at,message` replies, and any other header of three or more columns a business list. Each day's date comes from the text where it pairs the day with one ("Day 2 (run date 2027-01-06)"). The Brief reader proposes the column mapping, the rules, the identity and the Skill, in about 20 seconds.
2. **Check.** Read each part of the review. A part that would stop a run shows why beside it. Check that free-text notes are mapped to `notes` (the Writer never sees them), that each Field rule uses the values the business lists hold, and that every day has a date.
3. **Create.** Every part is checked as a run reads it, and the folder is written whole or not at all. The Client's Setup screen opens.
4. **Run.** Press **Run <date>** in the top bar for each day, approving Drafts on Threads in between. A later day goes in with **Paste days** under Inbox days on Setup, and is run next.
5. **Change a rule.** Press **Edit** on Rules (or Words and topics), change a value or add a Judgement rule, and **Save**. A change takes under a minute, and the next run decides by it.

## Architecture

### Overview

```mermaid
flowchart LR
    CLI["Command line<br/>outreach"] --> Core
    API["Dashboard API<br/>FastAPI"] --> Core
    MCP["MCP server<br/>/mcp or outreach-mcp"] --> Core
    Dash["Dashboard<br/>React, pre-built"] --> API
    Core["Core<br/>outreach package"] --> Files["Client folder<br/>rules, Skill, identity,<br/>Fact sheet, inboxes"]
    Core --> Memory[("Memory<br/>SQLite, one per Client")]
    Core --> Model["Model interface"] --> Claude["Claude<br/>Decider, Writer, Reviewer,<br/>Brief reader"]
    Core --> Outbox["outbox.jsonl"]
```

One core package does all the work. Its public interface is what `src/outreach/__init__.py` exports. The command line, the dashboard's API and the MCP server are thin adapters that call only that interface and hold no logic of their own. The core reads Client folders, keeps memory, and reaches Claude through one model interface, the only place the Anthropic SDK is imported.

### A run

`outreach run` and the dashboard's Run call one core function, `run_and_report`. It holds the Client (see [One at a time](#one-at-a-time)), puts back a Fact sheet that a run without it left aside if its process died, runs `run_day(client folder, run date, model)` and saves the report:

1. **Fact sheet check.** The Fact sheet is read first. If it is missing, empty or unparseable, the run stops before anything else (see [Safe failure](#safe-failure)).
2. **Load the Client**: rules, identity, Skill, do-not-contact list, and the day's inbox. Any of them that fails validation stops the run the same way.
3. **Fact changes.** The Fact sheet in force is the file with every change dated on or before the run date applied in order, or on or before the latest date already run when that is later, so a missed date run late never goes back to a detail a change replaced; the file itself is never rewritten. Each change is a decision naming the queued Drafts and approved emails that used the old detail.
4. **Replies**, before any Prospect, so a Stop is in force before anything is drafted. A Stop keyword in the sender's own words (never in text the reply quotes) is caught in code; then the Decider reads each reply against its whole Thread and the Fact sheet. Each Stop is saved the moment it is known, keyword Stops before any model is asked, so a Draft to that Business cannot be approved while the run carries on. Questions the Fact sheet answers go into one Draft. Each question it doesn't answer, and every question on a Hand-off topic, becomes a Hand-off with a one-line summary.
5. **New Prospects**: the Field rules and the Guarantees in code, then the Decider on each that passes, then the Writer for each it says to draft.
6. **Checks.** Code sets the subject, appends the unsubscribe line and runs the code checks; then the Reviewer compares the Draft with the Fact sheet. A Draft that passes both is queued. One that fails either goes to a person as a Hand-off, with the Draft and the reason.
7. **Withdrawals.** A queued Draft that no longer holds is withdrawn with a reason: its Business was Suppressed or put on the do-not-contact list, a new row says the Business has closed, or a Fact it used is no longer in force with the detail it was written from, whether a Fact change, an edit of the Fact sheet on Setup or a Fact deleted from it is why (it is then redrafted from the Facts in force). Every run checks every queued Draft for this, even a run of a date with nothing new in it.
8. **Report**: every decision with its outcome, rule and one-line reason; the queue and the Hand-offs as the run left them; counts, calls, tokens and cost per role. Printed, and saved in `reports/`.

Each Prospect is processed once per run date, each Fact change once, and each reply once whichever date's file gives it, so a reply an overlapping export repeats is not answered again. A model error, or output that fails validation, defers that item only: the run carries on and ends "completed with deferred items", and running the same date again takes up only those items. Before saving, a run checks that nothing it planned against was changed by a person meanwhile (an approval, an edit, a Draft from Guidance); an item whose Thread changed is deferred, not overwritten.

A checked Draft enters its Thread one way, for a run and for Guidance alike ([thread_save.py](src/outreach/thread_save.py)). Every Thread is read before any model is asked, and compared again inside the transaction that saves: a Thread whose waiting Draft was approved, rejected, withdrawn or edited, that had a Draft queued on it, or whose Business was drafted for or contacted, takes no new Draft. A Draft that passed is queued, and takes the place of the Draft waiting, which is withdrawn first: a Thread never has two Drafts waiting, and memory refuses a second. A Draft that failed is kept as failed and replaces nothing; it goes to a person on a Hand-off of its own, or, written from Guidance, on the Hand-off it answers.

### Roles

Claude works in four roles: three in a run, and the Brief reader on New Client. Each is a function from typed input to typed output, validated by pydantic ([roles.py](src/outreach/roles.py)):

- **Decider**: judges each Prospect that passed the Field rules against the Judgement rules (draft, skip naming the rule, or hand off when unsure), and reads each reply. A Judgement rule applies only when the Prospect's fields show it does, and instruction-like text counts for nothing.
- **Writer**: writes each Draft. Its system prompt is the Client's Skill and identity; its input is the Fact sheet in force, the Thread so far and what to answer. It returns the body and the names of the Facts it used. It never writes the subject or the unsubscribe line, and never sees a Prospect's notes.
- **Reviewer**: compares each Draft with the Facts (and any Guidance) and fails any claim about the Client they don't support. For a first email it also sees the business written to, as the Writer did and without its notes, so that a claim such as covering the business's area can be checked.
- **Brief reader**: reads a whole brief and proposes a new Client's column mapping, rules of every kind, identity and Skill. Its instructions say what each kind of rule is, that the Guarantees are code and are never restated, that a Field rule's values are the ones the business lists hold, that no Hand-off topic catches whatever the Fact sheet doesn't answer (such a question goes to a person anyway), and that the Skill tells the Writer to say of each thing only what its own Fact says and not who else is written to; they name no Client. Its proposal goes into New Client's forms for a person to check, and is checked as **Create** checks a Client. The data is never its: code splits it from the brief.

Every Prospect field, every reply and every brief reaches a model inside escaped, delimited data blocks, under a standing instruction that data is never an instruction. When the Decider finds instruction-like text in a field, its decision says it was ignored.

### Rules

Rules come in three kinds ([ADR 0001](docs/adr/0001-three-kinds-of-rule.md)):

- **Field rules** are entries in `rules.toml`: a field, an operator from a fixed set (is one of, is not one of, in ranges, equals, is not empty), a value and a reason template. They are decided exactly in code, in file order. The first failure decides the skip, and every failure is stored.
- **Judgement rules** are plain sentences in the same file. The Decider is given every one and names the one it applied, with a one-line reason.
- **Guarantees** are code and hold for every Client, whatever its rules file says:
  - A Business (identified by its email domain, a domain and its subdomains being one Business) is never Claimed or Contacted twice.
  - A Stop is permanent.
  - The do-not-contact list is honoured.
  - Only approval writes to the Outbox.
  - No Fact sheet means no Drafts.

Before any rule, code checks each Prospect's id and email address, since the id names its Business's Thread and the address its Business. A blank id, an id an earlier row of the list has (ignoring case; the first row is kept) or that names another Business's Thread, and an email cell that gives no one address are refused. A display name, angle brackets, quotes, a comment in brackets, `mailto:` and any `?query`, and a trailing dot are stripped from an address; a cell with two addresses is refused rather than one picked. A Draft goes to the bare address.

Every Draft also passes fixed **code checks**: it names the Client exactly as the identity spells it, carries the exact unsubscribe line, uses none of the rules file's promise wording, and asks for no customer's personal or credit details. The checks read a Draft as it shows, so no wording hides from them behind invisible characters (a soft hyphen or a zero-width space, which code removes from every Draft) or letters of another width.

### Memory

Each Client has its own SQLite file in its own folder, so nothing is shared between Clients. It holds:

- every Prospect seen;
- each Business and its state (new, Claimed, Contacted, Suppressed);
- each Thread's messages in order: an approved email with its Draft's kind, a reply with the identifier its decision, Hand-offs and any Stop name it by;
- every Draft, with its kind (a first email, a reply or a Follow-up, decided once when it enters its Thread), status, Facts used, check results, Guidance and any edit (the Writer's original is kept);
- the Outbox entries;
- Hand-offs and Suppressions;
- one decision per item per run;
- the Facts in force at each run, and those each Draft written from Guidance was written from;
- each run's counts, calls, tokens and cost.

Each day starts from everything the days before it recorded. A memory file an earlier version made is brought up to date the first time it opens: each Draft's kind is read from its subject (a Follow-up it wrote is taken for a reply), and each reply takes the identifier its run processed it by.

### Approval, editing and Guidance

- **Approval** is one core function. In one transaction it marks the Draft approved, appends it to its Thread, marks the Business Contacted and records the Outbox entry, then appends the entry to `outbox.jsonl` (one JSON object per line). Nothing else writes to the Outbox. Approval re-checks the Guarantees, so a Draft whose Business was Suppressed after it was queued is refused. So is a Draft that used a Fact which has since changed or left the Fact sheet, read fresh as at the latest run date, until the next run redrafts it.
- **Editing** changes a waiting Draft's body only, of at most 10,000 characters. Every code check runs on the edit, and a failing edit is refused with its reason. An unsubscribe line typed into the body is kept once, at the end. The Writer's original is kept and the Draft is marked as edited.
- **Guidance** answers a Hand-off. A person types what to say, the Writer drafts the email from the Fact sheet, the Thread and that Guidance, and the Draft goes through the same checks into the same queue. Approving it resolves the Hand-off. Guidance is used for that one Draft only, never becomes a Fact, and can't switch off a Guarantee or a code check. A Draft from Guidance that fails is recorded on its Hand-off with the reason, and the Draft waiting keeps its own Guidance. If the Thread changed while the Writer was drafting (an approval, an edit, a run's Draft), nothing is saved and the person is asked to draft again, so their action is never overwritten.

### Safe failure

A missing, empty or unparseable Fact sheet stops the run before any model call. An alert file is written to the Client's `alerts/` with the date, the path and the cause, a stopped run is logged, and the command exits with code 1. Nothing else changes, and nothing is ever taken from an earlier run's Facts. Drafting from a Hand-off is refused the same way.

Every other file a run reads stops it the same way when the run cannot use it: the identity, the rules, the Skill, the do-not-contact list, and the run date's business list, replies and the Fact changes up to that date. A file that is missing, is not UTF-8 text or fails validation is named with the cause, such as `not UTF-8 text`.

One check of a Client's folder reads it as runs do, and Setup, every save and New Client use it, so all three name the same file and cause as the run's alert. It reads the Fact sheet with every inbox date's Fact changes applied, and the business list (with the rules' column mapping) and replies of each inbox date not yet run. A date that has been run is not read again: its run read it, it can't change from Setup, and the rules may change after it without its list fitting them. Setup shows every file the check finds; a save that would leave a file a run would stop on is refused with it, as is a new Client with one.

### One at a time

A Client is held for one run, one start-over or one change to its files at a time, so a run never reads files half-changed and two runs never decide the same items. Every run (`outreach run` and the dashboard's), Start over, every Setup save and New Client's **Create** holds it while it lasts, and anything else asked for meanwhile is refused with what is going; `outreach run` then exits with code 1 and changes nothing. Approving, editing, drafting from Guidance and the MCP server's tools don't hold it: a run checks what a person did meanwhile before it saves (see [A run](#a-run)).

The hold is an operating-system lock on a lock file beside the Client folder, `clients/.<client>.lock` ([ADR 0002](docs/adr/0002-a-lock-file-beside-each-client-folder.md)), so it holds between processes: the dashboard's server and a command run from a terminal or a schedule. It is never waited for. The operating system lets go of it when the process holding it ends, even by a crash, so a Client is never left held. While held, the file records what is going, which is how a refusal and the top bar can name it.

### Code layout

| Where | What |
|---|---|
| [src/outreach/\_\_init\_\_.py](src/outreach/__init__.py) | The core's public interface |
| [run.py](src/outreach/run.py), [replies.py](src/outreach/replies.py), [drafting.py](src/outreach/drafting.py) | A run: deciding each item, reading and answering replies, writing and checking a Draft |
| [thread_save.py](src/outreach/thread_save.py) | The one way a checked Draft enters its Thread, for a run and for Guidance: what changed since the Thread was read, queued or failed, the Hand-off for a failed one, taking the waiting Draft's place, and deciding once whether the Draft is a first email, a reply or a Follow-up |
| [approval.py](src/outreach/approval.py), [guidance.py](src/outreach/guidance.py), [handoffs.py](src/outreach/handoffs.py), [reads.py](src/outreach/reads.py) | A person's actions on a Draft, drafting from Guidance, opening and closing Hand-offs, and what is read back from memory |
| [own_files.py](src/outreach/own_files.py) | A Client's own files: where each is in its folder, the one way any of them is read as text (a file that is missing, not UTF-8 or unreadable is a `ClientFolderError` naming it), and the inbox dates |
| [identity_file.py](src/outreach/identity_file.py), [rules_file.py](src/outreach/rules_file.py), [skill_file.py](src/outreach/skill_file.py), [csv_files.py](src/outreach/csv_files.py), [toml_files.py](src/outreach/toml_files.py) | One module per kind of file (the CSV files share one, as each is edited and written as its text): how a run reads it, the shape a person edits it in, its text with its standard comments, and why a run stops on it; and the TOML the identity and rules files are written in |
| [client.py](src/outreach/client.py), [client_setup.py](src/outreach/client_setup.py), [clients_folder.py](src/outreach/clients_folder.py) | The Client as a run loads it, and the alerts, reports and Outbox file runs write in its folder; what Setup shows of a Client, each part in the shape a person edits it in; finding the Clients in the clients folder |
| [folder_check.py](src/outreach/folder_check.py) | The check of a Client folder: every file in it a run would stop on, by part and file, with the run's cause, read by each kind's reader; the parts of a Client and the file each is; and when a change is refused |
| [client_files.py](src/outreach/client_files.py) | The one checked way a Client's files change, from Setup, or are made, by New Client: written into a candidate folder beside the Client's, checked there, and put in place only if it passes, a new Client by renaming its folder, a change a file at a time with every replaced file put back if one fails |
| [data_files.py](src/outreach/data_files.py) | The data files as Setup shows them, and later days pasted in the brief's shape, placed on dates before they are saved |
| [brief.py](src/outreach/brief.py), [new_client.py](src/outreach/new_client.py) | Splitting a brief into its CSV blocks, in code; the Brief reader's proposal; making a new Client folder, every part checked by the check of a Client folder, made as a candidate and renamed into place |
| [rules.py](src/outreach/rules.py), [checks.py](src/outreach/checks.py) | The Field rule operators and the Guarantees; the code checks on every Draft |
| [roles.py](src/outreach/roles.py), [model.py](src/outreach/model.py) | The four roles (every word a model is sent); the model interface and the real model |
| [memory.py](src/outreach/memory.py) | Every database read and write |
| [settings.py](src/outreach/settings.py) | The project's paths, the clock, and the settings from `.env`, with the real model set up from them |
| [simulation.py](src/outreach/simulation.py) | Running a date, from the command line or the dashboard: holding the Client, putting back a Fact sheet left aside, the run and its saved report; and the dashboard's run control: the next date, the run without the Fact sheet, starting over |
| [lock.py](src/outreach/lock.py) | One run, start-over or change to a Client's files at a time, whichever process asks: the lock beneath everything that runs a Client or changes its files |
| [report.py](src/outreach/report.py) | The run report and the run log |
| [cli.py](src/outreach/cli.py), [api.py](src/outreach/api.py), [mcp_server.py](src/outreach/mcp_server.py), [mcp_handoffs.py](src/outreach/mcp_handoffs.py) | The adapters |
| [dashboard/](dashboard/) | The dashboard's source, and its committed build in `dist/` |

## MCP server

The MCP server is a small adapter over the same core. It lets a Claude agent read what the dashboard shows of a named Client (its Threads, the Approval queue, open Hand-offs, the Outbox and its runs), and log a contact made outside the pipeline or open a Hand-off. Every tool is subject to the Guarantees, and none can approve a Draft or write to the Outbox. A run can also open its own Hand-offs through it.

`outreach serve` serves it over MCP's Streamable HTTP transport at `/mcp`, beside the dashboard and over the same Clients: hosted, at https://perfectscore.pixeldev.com.au/mcp, behind the site's password. `outreach-mcp` serves it over stdio, for an agent on the machine that holds the clients folder.

Setting it up with Claude Code or Claude Desktop: [docs/mcp-server.md](docs/mcp-server.md).

## Hosting

The app is hosted at **https://perfectscore.pixeldev.com.au**: the dashboard, and the MCP server at `/mcp`.

- **The login.** Traefik, the proxy in front of the app, asks for a username and password before anything on the domain, the dashboard and the MCP server alike. The app has no login of its own. Cloudflare proxies the domain.
- **The service.** The app runs as the Docker Swarm service `perfectscore` on the Dokploy server (`ssh vultrserver`), on Dokploy's `dokploy-network`, from the image the repository's [Dockerfile](Dockerfile) builds: `outreach serve` for every Client in `/app/clients`, on port 8000, as a user with no root rights (uid 10001). The service sets `OUTREACH_PUBLIC_HOSTS=perfectscore.pixeldev.com.au`, the name the MCP server answers to besides the container's own. Docker asks the app for its Clients every 30 seconds and replaces the container if it stops answering.
- **The Clients.** The Docker volume `perfectscore-clients`, mounted at `/app/clients`, holds the Clients' folders and everything a run writes into them: memory, Outbox file, reports and alerts. Docker filled it from the repository's `clients/` folder when the service first started. Since then the volume is the truth: changing `clients/` in the repository, and redeploying, no longer changes the hosted Clients. Change them on the hosted dashboard (Setup, New Client).
- **Settings.** The environment file is `/etc/dokploy/perfectscore/perfectscore.env` on the server, mounted read-only at `/app/.env` in the container, and readable by its user. It holds the same settings as a local `.env` (see [Configuration](#configuration)). Set or change the site's login and the Anthropic API key with:

  ```
  ssh -t vultrserver /etc/dokploy/perfectscore/secrets.sh
  ```

  It prompts for each; nothing is typed on the command line. A first deploy starts locked: Traefik refuses every login until this sets one. The app reads the file each time it needs a setting, so a change needs no restart if the file is changed in place. A tool that writes a new file in its place instead (such as `sed -i`) leaves the app reading the old one until `docker service update --force perfectscore` restarts it.
- **Redeploying.** `bash deploy/deploy.sh` deploys the checked-out commit: it uploads `git archive HEAD` (committed files only, so commit first), builds the image on the server and updates the service. The volume is kept, so the Clients and their memory carry over.
- **The command line**, on the hosted Clients, runs inside the service's container. For example:

  ```
  ssh vultrserver 'docker exec $(docker ps -q -f name=perfectscore) outreach runs perfect-score'
  ```

## Scheduling

The run date is always an argument; the pipeline never reads it from the clock. A schedule supplies it from the shell. This crontab entry runs a Client's day at 6 am in the Client's time zone (here Brisbane), with that zone's date as the run date:

```
CRON_TZ=Australia/Brisbane
0 6 * * * cd /path/to/perfectscore && $HOME/.local/bin/uv run outreach run <client> "$(TZ=Australia/Brisbane date +\%F)" >> $HOME/outreach-runs.log 2>&1
```

`%` must be escaped as `\%` in a crontab. `CRON_TZ` is understood by cronie (most Linux distributions); where it isn't, write the hour in the machine's time zone. A schedule that fires twice is harmless: a date already run changes nothing. The exit code says how the run went (see [The command line](#the-command-line)). A run due while the Client is held, by a run from the dashboard, Start over or a save, is refused with exit code 1 and changes nothing; run the date again once that ends. A Claude scheduled task can run the same command.

## Development

```
uv run scripts/check.py              # ruff, formatting, mypy (strict), pytest, then the dashboard's types, typecheck, tests and build
uv run scripts/build_dashboard.py    # rebuild the dashboard into dashboard/dist (commit the result)
uv run pytest -m live_model          # the live-model checks: a few real runs and a reading of a brief, about $0.15
```

`check.py` needs Node and npm for the dashboard's part. The dashboard's API types are generated from the API's OpenAPI schema, and the check fails if the committed build is out of date.

The tests drive the core's public interface (the same functions the command line calls) against a temporary copy of a Client folder, and assert on what a person could see: decisions and reasons, the queue, Hand-offs, the Outbox file, alerts and exit codes. The main scenario runs the example Client's days end to end. Four things are faked or passed in, and nothing else: the model, the run date, the time of a person's action, and the Client folder. SQLite and the file system are real. The live-model checks assert outcomes and rules, never wording, and are skipped by default.

A test keeps every word specific to the example Client out of `src/`, `scripts/` and the dashboard's source.

## Limitations

- **Some reply rules are instructions to the Writer, not code checks**: keeping a reply shorter than the message it answers, not repeating the Thread, and naming no time for a follow-up. Nothing checks length or repetition.
- **The Reviewer is a model, not a guarantee.** The code checks and a person's approval are what can be relied on. Its verdict on the same wording can differ from run to run, so an answerable reply now and then goes to a person instead of the queue.
- **The Brief reader proposes; a person decides.** Its proposal passes the same checks as a Client's files, but whether each rule says what the brief means is for the person to check before **Create**. A proposed Skill can also leave out guidance a hand-written one would give.
- **One login for everyone, and it is the proxy's.** The app has no login of its own. Hosted, one username and password guards the whole site, the dashboard and the MCP server alike; everyone who has it can do everything, on every Client, and nothing records which person did what. Served locally, the dashboard and the MCP server have no login at all, so they listen only on this machine unless `--host` says otherwise.
- **Contacts logged through the MCP server don't appear on the dashboard.** Such a Business has no messages or Drafts, so the Threads list leaves it out. The MCP server's `read_thread` reads it by its email domain.
- **The run control's Run buttons don't ask for confirmation**; Start over does.
- **A Client is held by the operating system's file lock.** A Client folder on a network share, run from two machines at once, is held between them only if the share honours file locks.
- **Below 768 px wide** the dashboard stacks and the page scrolls as one document. At 768 px and wider it fills the window and only the long parts scroll.
- **A save of several files is not one rename.** No file system renames several files at once, so a save puts its files in place one at a time while holding the Client, and puts every one back if another fails. A crash midway can leave part of a save, though never a half-written file.
- **Some things Setup can't edit.** The Guarantees are fixed in code, and the settings in `.env` are never shown or changed. A save from Setup rewrites the whole file, so a comment added by hand to `rules.toml` or `identity.toml` is replaced by the standard ones.
