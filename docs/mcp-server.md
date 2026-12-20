# Setting up the MCP server

`outreach-mcp` is a small [MCP](https://modelcontextprotocol.io) server over the same core as the command line and the dashboard. It lets a Claude agent (Claude Code, Claude Desktop, or any MCP client) record two things in a Client's memory: a contact made outside the pipeline, and a Hand-off for a person. It speaks MCP over stdio, needs no API key (neither tool asks a model), and never sends anything.

- [What it offers](#what-it-offers)
- [Before you start](#before-you-start)
- [1. Check that it starts](#1-check-that-it-starts)
- [2. Add it to Claude Code](#2-add-it-to-claude-code)
- [3. Add it to Claude Desktop](#3-add-it-to-claude-desktop)
- [4. Use it](#4-use-it)
- [5. Optional: a run's own Hand-offs through the server](#5-optional-a-runs-own-hand-offs-through-the-server)
- [Troubleshooting](#troubleshooting)
- [Limits](#limits)

## What it offers

Every tool names the Client by its folder under `clients/` (for example `perfect-score`).

| Tool | Arguments | What it does |
|---|---|---|
| `log_contact` | `client`, `email` (an address or just its domain), `business`, `summary` (one line) | Records a contact with a Business made outside the pipeline. The Business becomes Contacted, so no run ever drafts for it. Refused, with the reason, for a Business that is Suppressed, on the do-not-contact list, or already Claimed or Contacted. |
| `create_hand_off` | `client`, `thread`, `summary` (one line); `business` only when no Business has that Thread yet | Opens a Hand-off on a Thread for a person to act on. It shows on the dashboard's Threads screen and in `outreach handoffs`. The other optional arguments (`cause`, `run_id`, `item_kind`, `item_id`, `draft_id`, `question`) are for the pipeline's own Hand-offs; an agent leaves them out. |

Both go through the core's public interface, so the Guarantees hold. No tool approves a Draft or writes to the Outbox.

## Before you start

1. Install [uv](https://docs.astral.sh/uv/) and run `uv sync` in the project folder.
2. Note the project folder's full path, for example `C:/Users/you/projects/perfectscore` or `/Users/you/projects/perfectscore`. The examples below write it as `/path/to/perfectscore`. On Windows, forward slashes work everywhere below and need no escaping in JSON.

## 1. Check that it starts

```
uv run --directory /path/to/perfectscore outreach-mcp
```

It prints nothing and waits for an MCP client on standard input. That is correct: press Ctrl+C to stop it. An error here (a missing package, an unknown folder) will stop Claude starting it too, so fix it first.

`--clients DIR` serves another folder of Clients instead of the project's `clients/`:

```
uv run --directory /path/to/perfectscore outreach-mcp --clients /path/to/other/clients
```

To see the tools and call them by hand before involving Claude, the MCP Inspector (needs Node) starts the server and opens a page in your browser:

```
npx @modelcontextprotocol/inspector uv run --directory /path/to/perfectscore outreach-mcp
```

## 2. Add it to Claude Code

```
claude mcp add partner-outreach -- uv run --directory /path/to/perfectscore outreach-mcp
```

`--directory` lets uv find the project whatever folder Claude Code starts in. Choose who gets it with `--scope`:

| Scope | Where it is saved | Who gets it |
|---|---|---|
| `local` (the default) | Your Claude Code settings, for this project | You, in this project |
| `project` | `.mcp.json` in the project's root, committed with the code | Everyone who opens the project (each person approves it once) |
| `user` | Your Claude Code settings | You, in every project |

Check it:

```
claude mcp list
```

`partner-outreach` should show as connected. Inside Claude Code, `/mcp` lists it with its two tools.

## 3. Add it to Claude Desktop

1. In Claude Desktop, open **Settings**, then **Developer**, then **Edit Config**. This opens `claude_desktop_config.json`.
2. Add the server under `mcpServers` (keep any servers already there):

   ```json
   {
     "mcpServers": {
       "partner-outreach": {
         "command": "uv",
         "args": ["run", "--directory", "/path/to/perfectscore", "outreach-mcp"]
       }
     }
   }
   ```

3. Quit Claude Desktop fully and open it again. The server's two tools appear in the chat's tools menu.

Claude Desktop does not always see the same `PATH` as your terminal. If the server fails to start, give `uv`'s full path as `command`: find it with `where uv` (Windows) or `which uv` (macOS and Linux), for example `"C:/Users/you/.local/bin/uv.exe"`.

A `.mcp.json` written by hand for Claude Code takes the same `mcpServers` entry.

## 4. Use it

Ask in plain words, naming the Client. For example:

> Using partner-outreach, log a contact for the perfect-score Client: Example Motors, sales@examplemotors.test. We met their sales manager at a trade show and gave them a brochure.

> Using partner-outreach, open a Hand-off for perfect-score on thread B-03: they asked by phone whether we can talk to their head office.

Claude calls the tool and tells you what happened, or the reason it was refused (for example, the Business is already Contacted). What changed shows straight away:

- `uv run outreach handoffs perfect-score`, or the dashboard's Threads screen with the Hand-offs filter, for a new Hand-off.
- `uv run outreach thread perfect-score examplemotors.test` for a logged contact. Its Thread is named by its email domain.

## 5. Optional: a run's own Hand-offs through the server

By default a run opens its Hand-offs itself, directly through the core. To have it open them through this server instead, set in `.env`:

```
HANDOFFS_THROUGH_MCP_SERVER=true
```

Then `outreach run` starts the server over stdio once its other changes are saved, and opens each Hand-off through `create_hand_off`. The Hand-offs are the same either way. If the server can't be started, or a call fails, the run opens the rest directly and prints a warning, so none is lost. Any value other than `true` or `false` stops the command with an error naming the setting. Nothing needs registering for this: the run starts the server itself.

## Troubleshooting

| What you see | What to do |
|---|---|
| `claude mcp list` shows the server failed, or Claude Desktop says it couldn't connect | Run the command from step 1 yourself, with the same path. It must wait silently. Any error it prints is the cause. |
| `uv` not found, from Claude Desktop only | Use `uv`'s full path as `command` (step 3). |
| A tool says the Client is unknown | The name is the Client's folder under `clients/` (or under `--clients`), such as `perfect-score`, not its display name. |
| Changes don't show on the dashboard | The dashboard reads memory on each request: refresh the page. A logged contact never shows there (see [Limits](#limits)). |
| Claude Desktop's logs | Settings, then Developer, shows each server's status and opens its log folder. The server's own log is `mcp-server-partner-outreach.log`. |

## Limits

- A logged contact is not shown on the dashboard: its Business has no messages or Drafts, so the Threads list leaves it out. `outreach thread <client> <domain>` shows the Business as Contacted. The summary is kept in memory, but nothing shows it yet.
- A reply naming a logged contact's Thread goes to a person as a Hand-off, since the pipeline has no email in that Thread to answer in. A Stop in such a reply still Suppresses the Business.
- For the same reason, drafting from Guidance is refused on a Hand-off about a logged contact's Thread; the person closes it with a note instead. On a Thread the pipeline has emailed in, Guidance on an agent's Hand-off drafts a reply as on any other Hand-off.
