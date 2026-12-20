# The MCP server

A small MCP server over the same core as the command line and the dashboard, so that another Claude agent can record into a Client's memory. It speaks MCP over stdio and is built with the official Python SDK (`mcp` 2.x, `MCPServer`).

## Tools

Each tool names the Client by its folder under `clients/` (for example `perfect-score`).

| Tool | What it does |
|---|---|
| `log_contact` | Records a contact with a Business made outside the pipeline (`email` or just its domain, `business`, a one-line `summary`). The Business becomes Contacted, with its Thread named by its email domain, so no run ever drafts for it. |
| `create_hand_off` | Opens a Hand-off on a Thread with a one-line `summary`, for a person to act on. `business` is needed only when no Business has that Thread yet. The other arguments are for the pipeline's own Hand-offs; an agent leaves them out. |

Both go through the core's public interface (`log_contact`, `open_handoff`), so the Guarantees hold. Logging a contact is refused, with its reason, for a Business that is Suppressed, on the do-not-contact list, or already Claimed or Contacted. No tool approves a Draft or writes to the Outbox, and nothing is sent.

## Start it

```
uv run outreach-mcp                     # the project's clients/ folder
uv run outreach-mcp --clients DIR       # another folder of Clients
```

It waits for an MCP client on standard input. Claude starts it for you once it is registered.

## Register it with Claude

Claude Code, from anywhere (`--directory` lets uv find the project whatever folder Claude starts it in):

```
claude mcp add --transport stdio partner-outreach -- uv run --directory C:/path/to/perfectscore outreach-mcp
```

Add `--scope project` to share it through a `.mcp.json` in the repository root, or `--scope user` for all your projects. `claude mcp list` shows it; `/mcp` inside Claude Code shows its two tools.

Claude Desktop, or a `.mcp.json` written by hand, uses the same entry:

```json
{
  "mcpServers": {
    "partner-outreach": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/perfectscore", "outreach-mcp"]
    }
  }
}
```

The server needs no API key: neither tool asks a model.

## The pipeline's own Hand-offs

By default a run opens its Hand-offs itself, directly through the core, in the same transaction as everything else it saves. With

```
HANDOFFS_THROUGH_MCP_SERVER=true
```

in `.env`, `outreach run` starts this server over stdio once its other changes are saved and opens each Hand-off through `create_hand_off`. The Hand-offs are the same either way. If the server cannot be started, or a call fails, the run opens the rest directly and prints a warning, so none is lost. Any value other than `true` or `false` stops the command with an error naming the setting.

## Not done

- A logged contact is not shown on the dashboard: its Business has no messages or Drafts, so the Threads list leaves it out. `outreach thread <client> <domain>` shows the Business as Contacted; the summary is kept in memory but nothing shows it yet.
- A reply naming a logged contact's Thread goes to a person as a Hand-off, since the pipeline has no email in that Thread to answer in. A Stop in such a reply still Suppresses the Business.
- For the same reason, drafting from Guidance is refused on any Hand-off about a logged contact's Thread; the person resolves it with a note instead. On a Thread the pipeline has emailed in, Guidance on an agent's Hand-off drafts a reply as on any other Hand-off.
