# Partner outreach

A daily outreach pipeline with a person in the loop. For each Client (the business the outreach is for), it checks new Prospects against the Client's rules, writes first emails and replies with Claude, remembers every Thread, and hands anything it can't answer from the Fact sheet to a person. A person approves every email. Nothing is sent: approved emails go to an Outbox file.

Terms (Client, Prospect, Business, Thread, Draft, Hand-off, Stop) are defined in [GLOSSARY.md](GLOSSARY.md). The outputs of the brief's three runs are in [outputs/](outputs/).

## Quick start

You need [uv](https://docs.astral.sh/uv/) and an Anthropic API key.

```
uv sync
cp .env.example .env                    # then put your API key in .env
uv run outreach serve perfect-score     # the dashboard, at http://127.0.0.1:8000/
```

Press **Run** in the top bar to run the first day, approve its Drafts on the Threads screen, then run the next day. Or from the command line:

```
uv run outreach run perfect-score 2026-12-21      # run one day
uv run outreach queue perfect-score               # see the Drafts waiting
uv run outreach approve perfect-score --all       # approve them into the Outbox file
uv run outreach run perfect-score 2026-12-22      # the next day: replies, changes, new Prospects
```

## Configuration

Settings live in `.env`, and [.env.example](.env.example) lists them all. There are no defaults: a run names any missing setting and refuses to start.

| Setting | What it is |
|---|---|
| `ANTHROPIC_API_KEY` | Your API key |
| `DECIDER_MODEL`, `WRITER_MODEL`, `REVIEWER_MODEL`, `BRIEF_READER_MODEL` | The model for each role |
| `<ROLE>_INPUT_USD_PER_MTOK`, `<ROLE>_OUTPUT_USD_PER_MTOK` | Each model's prices, for the cost in the run log |
| `HANDOFFS_THROUGH_MCP_SERVER` | Optional. `true` opens a run's Hand-offs through the MCP server |

## The dashboard

`uv run outreach serve [client]` serves one dashboard for every Client, with the MCP server at `/mcp`.

- **Threads**: every Business that needs a person. Approve, edit or reject Drafts, and answer a Hand-off with Guidance or close it.
- **Runs**: each run's decisions (outcome, rule, one-line reason) and its calls, tokens and cost.
- **Setup**: the Client's rules, Skill, identity, Fact sheet, do-not-contact list and inbox days, all editable. A save that would stop a run is refused with the reason.
- **New Client**: paste a brief, and Claude proposes the rules, identity and Skill for you to check before **Create**.
- **Top bar**: **Run <date>** runs the next inbox date, and **Start over** clears memory and outputs.

## The command line

Every command takes the Client's folder name. Prefix each with `uv run`.

| Command | What it does |
|---|---|
| `outreach run <client> <YYYY-MM-DD>` | Runs one day and saves its report |
| `outreach queue <client>` | The Approval queue |
| `outreach approve <client> <draft>` / `--all` | Approves into the Outbox file |
| `outreach edit <client> <draft> [--file FILE]` | Replaces a queued Draft's body |
| `outreach reject <client> <draft>` | Rejects a queued Draft |
| `outreach outbox <client>` | Every approved email |
| `outreach thread <client> <thread>` | One Thread's messages |
| `outreach handoffs <client>` | The open Hand-offs |
| `outreach resolve <client> <hand-off> --note TEXT` | Closes a Hand-off without an email |
| `outreach draft <client> <hand-off> --guidance TEXT` | Drafts an email from your Guidance |
| `outreach runs <client>` | The run log |
| `outreach decisions <client> [--run N]` | One run's decisions |
| `outreach serve [client]` | The dashboard and the MCP server |
| `outreach-mcp` | The MCP server over stdio |

`outreach run` exits with 0 when the run completed, 3 when some items were deferred (run the date again to pick them up), and 1 when it stopped (an alert in `alerts/` says why).

## Clients

A Client is a folder under `clients/`, and nothing about a Client is in code. [tests/clients/tidewater/](tests/clients/tidewater/) is a second Client that runs with no code change.

| File | What it holds |
|---|---|
| `SKILL.md` | Business rules and tone: the Writer's system prompt |
| `rules.toml` | Column mapping, Field rules, Judgement rules, Hand-off topics, Stop keywords, promise wording |
| `identity.toml` | Name, sender, sign-off, unsubscribe line, first subject |
| `fact-sheet.csv` | `fact,detail`: the only source of answers |
| `do-not-contact.csv` | Domains or addresses never to contact |
| `inbox/YYYY-MM-DD/` | Each day's `prospects.csv`, `replies.csv` and `fact-changes.csv` |

A run writes its memory (`memory.sqlite3`), the Outbox file (`outbox.jsonl`), `reports/` and `alerts/` into the folder, and never changes the input files. Add a Client with **New Client** or by making the folder by hand.

## How it's built

```mermaid
flowchart LR
    CLI["Command line"] --> Core
    API["Dashboard API"] --> Core
    MCP["MCP server"] --> Core
    Core["Core<br/>outreach package"] --> Files["Client folder"]
    Core --> Memory[("SQLite, one per Client")]
    Core --> Model["Model interface"] --> Claude["Claude"]
    Core --> Outbox["outbox.jsonl"]
```

One core package does the work. The command line, the dashboard's API and the MCP server are thin adapters over its public interface ([src/outreach/\_\_init\_\_.py](src/outreach/__init__.py)).

A run of one date:

1. Reads the Fact sheet. If it is missing or unreadable, the run stops before any model call, writes an alert and exits with 1.
2. Applies the day's Fact changes.
3. Reads replies before any Prospect: Stop keywords in code, then the Decider. Answerable questions become a Draft, and anything else becomes a Hand-off with a one-line summary.
4. Checks new Prospects against the Field rules and Guarantees in code, then the Decider. The Writer drafts.
5. Checks each Draft in code, then with the Reviewer. A Draft that passes is queued, and one that fails goes to a person.
6. Withdraws any queued Draft that no longer holds, such as one using a changed Fact.
7. Writes the report: every decision with its outcome, rule and one-line reason, and the calls, tokens and cost.

Claude works in four roles ([roles.py](src/outreach/roles.py)): the **Decider** judges Prospects and reads replies, the **Writer** writes Drafts, the **Reviewer** checks each Draft against the Facts, and the **Brief reader** proposes a new Client from a brief. Data reaches a model as escaped data, never as instructions.

Rules come in three kinds ([ADR 0001](docs/adr/0001-three-kinds-of-rule.md)): **Field rules**, decided in code; **Judgement rules**, plain sentences the Decider applies; and **Guarantees**, which are code and hold for every Client:

- A Business (an email domain and its subdomains) is never contacted twice.
- A Stop is permanent.
- The do-not-contact list is honoured.
- Only approval writes to the Outbox.
- No Fact sheet means no Drafts.

Every Draft also passes code checks: the Client's exact name, the unsubscribe line, no promise wording and no request for customers' details. One run or change per Client goes at a time, held by a lock file ([ADR 0002](docs/adr/0002-a-lock-file-beside-each-client-folder.md)).

## MCP server

An agent can read a Client's Threads, queue, Hand-offs, Outbox and runs, log a contact made outside the pipeline, or open a Hand-off. No tool approves a Draft or writes to the Outbox. `outreach serve` serves it at `/mcp`, and `outreach-mcp` over stdio. Setup: [docs/mcp-server.md](docs/mcp-server.md).

## Scheduling

The run date is always an argument, never the clock. This crontab entry runs a Client's day at 6 am Brisbane time:

```
CRON_TZ=Australia/Brisbane
0 6 * * * cd /path/to/perfectscore && $HOME/.local/bin/uv run outreach run <client> "$(TZ=Australia/Brisbane date +\%F)"
```

Running a date twice changes nothing.

## Development

```
uv run scripts/check.py              # lint, types, tests, then the dashboard's checks and build
uv run scripts/build_dashboard.py    # rebuild dashboard/dist (commit the result)
uv run pytest -m live_model          # real-model checks, about $0.15
```

`check.py` needs Node and npm. The tests fake only the model, the run date and the clock. SQLite and the file system are real.
