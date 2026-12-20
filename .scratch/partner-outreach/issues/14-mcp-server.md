# 14: MCP server

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** A small MCP server over the same core, so that another Claude agent can record into a Client's memory. It is the last ticket; if time runs out it is listed as unfinished in the README.

**Blocked by:** 08

**Status:** resolved

- [x] A stdio MCP server built with the official Python SDK; check its current documentation before writing it
- [x] Tools: log a contact for a Business, and create a Hand-off with a one-line summary, each for a named Client
- [x] Both tools call the core's public interface and are subject to the Guarantees; logging a contact for a Suppressed or already Contacted Business is refused with a reason
- [x] No tool approves a Draft or writes to the Outbox
- [x] The pipeline creates its own Hand-offs through this server when it is enabled, and directly through the core when it is not
- [x] A test starts the server and calls each tool
- [x] The README says how to start it and how to register it with Claude

## Comments

Resolved on the `partner-outreach` integration branch: merged in `7a18b83`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
