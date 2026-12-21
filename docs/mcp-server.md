# Setting up the MCP server

The partner outreach MCP server is a small [MCP](https://modelcontextprotocol.io) server over the same core as the command line and the dashboard. It lets a Claude agent (Claude Code, Claude Desktop, or any MCP client) read what the dashboard shows of a Client, and record two things in its memory: a contact made outside the pipeline, and a Hand-off for a person. It needs no API key (no tool asks a model), and never sends anything.

It is served by the hosted app, beside the dashboard and over the same Clients, at:

```
https://perfectscore.pixeldev.com.au/mcp
```

- [What it offers](#what-it-offers)
- [Before you start: the login as a token](#before-you-start-the-login-as-a-token)
- [1. Check that it answers](#1-check-that-it-answers)
- [2. Add it to Claude Code](#2-add-it-to-claude-code)
- [3. Add it to Claude Desktop](#3-add-it-to-claude-desktop)
- [4. Use it](#4-use-it)
- [5. Optional: a run's own Hand-offs through the server](#5-optional-a-runs-own-hand-offs-through-the-server)
- [Running it locally](#running-it-locally)
- [Troubleshooting](#troubleshooting)
- [Limits](#limits)

## What it offers

Every tool but `list_clients` names the Client by its folder name (for example `perfect-score`), as the dashboard's address does.

Eight tools read, as the dashboard and the command line read, and change nothing. Each is marked read-only to the client (`readOnlyHint`).

| Tool | Arguments | What it answers |
|---|---|---|
| `list_clients` | none | Every Client: the folder name the other tools take as `client`, and the name and short line its identity file gives. |
| `list_threads` | `client` | One row per Business with a message, or a Draft waiting, in its Thread: where it stands (Claimed, Contacted or Suppressed), the Draft waiting for approval, its message count and latest message, its open Hand-offs, and the replies an approved email answered (a follow-up is owed on an open Hand-off on a question from one of them). |
| `read_thread` | `client`, `thread` | One Thread whole: its messages, every Draft written for it with why, each of the Business's Prospects with what a run decided and why, its Hand-offs open and resolved, and the Stop that Suppressed it, if one did. A logged contact's Thread is its email domain. |
| `list_approval_queue` | `client` | Every Draft waiting for approval, oldest first, with its text, the Facts it used and every check it was put through. |
| `list_hand_offs` | `client` | The open Hand-offs, oldest first, each with why it came to a person and any Guidance given on it. |
| `list_outbox` | `client` | Every approved email, in the order approved. |
| `list_runs` | `client` | Every run: its number, date and status, any alert it stopped with, its counts by outcome, and each role's calls, tokens and cost. And what drafting from Guidance outside the runs cost. |
| `list_run_decisions` | `client`, `run_id` (from `list_runs`) | One run's decisions: each item's outcome, the rule that decided it, and why in one line. |

A list comes back as one object naming it, such as `{"threads": [...]}`, so an empty one reads as an empty list.

Two tools record:

| Tool | Arguments | What it does |
|---|---|---|
| `log_contact` | `client`, `email` (an address, a bare domain or `@domain`), `business`, `summary` (one line) | Records a contact with a Business made outside the pipeline. The Business becomes Contacted, so no run ever drafts for it; a domain and its subdomains are one Business. Refused, with the reason, for a Business that is Suppressed, on the do-not-contact list, or already Claimed or Contacted, and for a cell holding two addresses. |
| `create_hand_off` | `client`, `thread`, `summary` (one line); `business` only when no Business has that Thread yet | Opens a Hand-off on a Thread for a person to act on. It shows on the dashboard's Threads screen and in `outreach handoffs`. The other optional arguments (`cause`, `run_id`, `item_kind`, `item_id`, `draft_id`, `question`) are for the pipeline's own Hand-offs; an agent leaves them out. |

Every tool goes through the core's public interface, so the Guarantees hold. No tool approves a Draft or writes to the Outbox: approving stays with a person, on the dashboard or the command line.

## Before you start: the login as a token

The whole site, the dashboard and the MCP server alike, is behind one username and password (see [Hosting](../README.md#hosting)). The server itself has no login. An MCP client sends the username and password with every request, in the header

```
Authorization: Basic <token>
```

where `<token>` is `username:password` in base64. Make it with one of these. Each asks for the username and password, so neither is typed on the command line or kept in your shell's history.

PowerShell:

```powershell
$c = Get-Credential; [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("$($c.UserName):$($c.GetNetworkCredential().Password)"))
```

bash or zsh (Linux, macOS, Git Bash):

```bash
printf 'Username: '; read -r u; printf 'Password: '; stty -echo; read -r p; stty echo; echo; printf '%s:%s' "$u" "$p" | base64 | tr -d '\n'; echo
```

It prints the token. The commands below write it as `<token>`. Keep it as you would the password: it opens the whole dashboard. When the password changes, make a new token and replace it wherever you put it.

## 1. Check that it answers

Ask it for its tools, with the token in place of `<token>`.

bash:

```bash
curl -s https://perfectscore.pixeldev.com.au/mcp -H "Authorization: Basic <token>" -H "Content-Type: application/json" -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

PowerShell:

```powershell
(Invoke-RestMethod https://perfectscore.pixeldev.com.au/mcp -Method Post -Headers @{Authorization = "Basic <token>"} -ContentType application/json -Body '{"jsonrpc":"2.0","id":1,"method":"tools/list"}').result.tools.name
```

The answer names the ten tools above. Anything else is in [Troubleshooting](#troubleshooting): `curl -i` shows the status code.

## 2. Add it to Claude Code

```
claude mcp add --transport http partner-outreach https://perfectscore.pixeldev.com.au/mcp --header "Authorization: Basic <token>"
```

Choose who gets it with `--scope`:

| Scope | Where it is saved | Who gets it |
|---|---|---|
| `local` (the default) | Your Claude Code settings, for this project | You, in this project |
| `project` | `.mcp.json` in the project's root, committed with the code | Everyone who opens the project (each person approves it once) |
| `user` | Your Claude Code settings | You, in every project |

The header is saved with it as written, so a token added with `local` or `user` is in your own settings file. Never commit a token in `.mcp.json`: for `project`, write the header from an environment variable instead, which each person sets to their own token:

```json
{
  "mcpServers": {
    "partner-outreach": {
      "type": "http",
      "url": "https://perfectscore.pixeldev.com.au/mcp",
      "headers": { "Authorization": "Basic ${OUTREACH_MCP_TOKEN}" }
    }
  }
}
```

Check it:

```
claude mcp list
```

`partner-outreach` should show as connected. Inside Claude Code, `/mcp` lists it with its ten tools.

## 3. Add it to Claude Desktop

Claude Desktop reaches a server over HTTP with a password header through [mcp-remote](https://www.npmjs.com/package/mcp-remote), which it starts with `npx`. It needs [Node.js](https://nodejs.org) 18 or later: check with `node --version`.

1. In Claude Desktop, open **Settings**, then **Developer**, then **Edit Config**. This opens `claude_desktop_config.json`.
2. Add the server under `mcpServers` (keep any servers already there), with the token in place of `<token>`:

   ```json
   {
     "mcpServers": {
       "partner-outreach": {
         "command": "npx",
         "args": [
           "-y",
           "mcp-remote",
           "https://perfectscore.pixeldev.com.au/mcp",
           "--header",
           "Authorization:${AUTH_HEADER}"
         ],
         "env": { "AUTH_HEADER": "Basic <token>" }
       }
     }
   }
   ```

   This is `npx mcp-remote <url> --header "Authorization: Basic <token>"`, written as mcp-remote recommends: the header's value comes from `env`, because Claude Desktop on Windows breaks an argument that holds a space.

3. Quit Claude Desktop fully and open it again. The server's tools appear in the chat's tools menu.

If the server fails to start, give `npx`'s full path as `command`: find it with `where npx` (Windows) or `which npx` (macOS and Linux).

## 4. Use it

Ask in plain words, naming the Client. To read:

> Using partner-outreach, what's waiting for approval for perfect-score?

> Using partner-outreach, show me perfect-score's thread B-03, and why each of its Prospects was decided as it was.

> Using partner-outreach, which of perfect-score's Hand-offs are open, and what does each need from me?

> Using partner-outreach, how much did perfect-score's runs cost, by role?

To record:

> Using partner-outreach, log a contact for the perfect-score Client: Example Motors, sales@examplemotors.test. We met their sales manager at a trade show and gave them a brochure.

> Using partner-outreach, open a Hand-off for perfect-score on thread B-03: they asked by phone whether we can talk to their head office.

Claude calls the tool and tells you what happened, or the reason it was refused (for example, the Business is already Contacted). What changed shows straight away:

- A new Hand-off: on the dashboard's Threads screen, with the Hand-offs filter.
- A logged contact: not on the dashboard (see [Limits](#limits)), but in its Thread, named by its email domain. Ask for it:

  > Using partner-outreach, show me perfect-score's thread examplemotors.test.

## 5. Optional: a run's own Hand-offs through the server

By default a run opens its Hand-offs itself, directly through the core. To have it open them through this server instead, set in the environment file (on the hosted app, `/etc/dokploy/perfectscore/perfectscore.env` on the server; locally, `.env`):

```
HANDOFFS_THROUGH_MCP_SERVER=true
```

Then a run, from the dashboard's **Run** or from `outreach run`, starts its own copy of the server over stdio once its other changes are saved, on the same machine (or in the same container), and opens each Hand-off through `create_hand_off`. It does not go through the address above, so it needs no login. The Hand-offs are the same either way. If the server can't be started, or a call fails, the run opens the rest directly and warns, so none is lost. Any value other than `true` or `false` stops the run with an error naming the setting. Nothing needs registering for this: the run starts the server itself.

## Running it locally

For development, the server runs against a local clients folder in two ways.

`uv run outreach serve` serves it over HTTP at `http://127.0.0.1:8000/mcp`, beside the local dashboard, with no login:

```
claude mcp add --transport http partner-outreach-local http://127.0.0.1:8000/mcp
```

`outreach-mcp` serves it over stdio, started by the agent itself, so nothing needs to be running first:

```
claude mcp add partner-outreach-local -- uv run --directory /path/to/perfectscore outreach-mcp
```

Write the project folder's full path for `/path/to/perfectscore` (forward slashes work on Windows too). `--directory` lets uv find the project whatever folder Claude Code starts in. Run the same command yourself to check it: it prints nothing and waits for an MCP client on standard input, which is correct (press Ctrl+C to stop it). `--clients DIR` serves another folder of Clients instead of the project's `clients/`. For Claude Desktop, the same command goes in `claude_desktop_config.json` as `"command": "uv"` with `"args": ["run", "--directory", "/path/to/perfectscore", "outreach-mcp"]`.

To see the tools and call them by hand, the MCP Inspector (needs Node) starts the stdio server and opens a page in your browser:

```
npx @modelcontextprotocol/inspector uv run --directory /path/to/perfectscore outreach-mcp
```

Local servers record into the local Clients, never the hosted ones.

## Troubleshooting

Check with the request in [step 1](#1-check-that-it-answers), using `curl -i` to see the status code.

| What you see | What it means, and what to do |
|---|---|
| `401 Unauthorized` | The username or password is wrong, or the header is missing. Make the token again (it is `username:password`, in base64, after `Basic `) and replace it. |
| `421`, `Invalid Host header` | The app does not answer to the name it was reached at. The service's `OUTREACH_PUBLIC_HOSTS` must include `perfectscore.pixeldev.com.au` (see [Hosting](../README.md#hosting)). |
| `403`, `Invalid Origin header` | The request came from a web page on another site. Use Claude Code, Claude Desktop or curl instead. |
| `400`, `Invalid Content-Type header` | A request by hand without `-H "Content-Type: application/json"`. |
| `405 Method Not Allowed`, or `404` | The server answers POST at `/mcp` exactly, with no trailing slash. A GET to `/mcp` is refused with 405, and that is normal: a client asking for an event stream is told there is none, and carries on. |
| `502`, `503` or `504`, or a Cloudflare error page | The app is not running. On the server, `docker service ps perfectscore` shows why, and `docker service logs perfectscore` its log. |
| A tool says the Client is unknown | The name is the Client's folder name, such as `perfect-score`, not its display name. |
| Changes don't show on the dashboard | The dashboard reads memory on each request: refresh the page. A logged contact never shows there (see [Limits](#limits)). |
| Claude Desktop's logs | Settings, then Developer, shows each server's status and opens its log folder. The server's own log is `mcp-server-partner-outreach.log`. |

## Limits

- The server has no login of its own. Hosted, the site's one username and password, which the proxy checks, is the only lock, and everyone who has it can use every tool on every Client.
- Over HTTP each request is answered on its own: there are no sessions, and the server sends nothing unasked. No tool needs more.
- A logged contact is not shown on the dashboard: its Business has no messages or Drafts, so the Threads list leaves it out. `read_thread` with its email domain, or `outreach thread <client> <domain>`, shows the Business as Contacted. The summary is kept in memory, but nothing shows it yet.
- A reply naming a logged contact's Thread goes to a person as a Hand-off, since the pipeline has no email in that Thread to answer in. A Stop in such a reply still Suppresses the Business.
- For the same reason, drafting from Guidance is refused on a Hand-off about a logged contact's Thread; the person closes it with a note instead. On a Thread the pipeline has emailed in, Guidance on an agent's Hand-off drafts a reply as on any other Hand-off.
