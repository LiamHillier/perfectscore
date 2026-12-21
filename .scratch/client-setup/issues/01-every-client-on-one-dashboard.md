# 01: Every Client on one dashboard

Read first: the spec (`.scratch/client-setup/spec.md`, the section "Dashboard"), `GLOSSARY.md`, and the partner-outreach spec's "Dashboard" section.

Design: the design shows one Client in the sidebar with no switcher. Draw the switcher and the "New Client" action in the sidebar in the design's style (`docs/reference/dashboard-design.md`).

**What to build:** `serve` serves the whole clients folder. The sidebar lists every Client in it and switches between them; the routes carry the Client. "New Client" is in the sidebar but only opens an empty placeholder screen here (issue 04 builds it).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `outreach serve [CLIENT] [--clients DIR]`: the Client is optional and only says which Client the dashboard opens on; without it the dashboard opens on the first Client by name
- [x] The API resolves each `{client}` in the clients folder; an unknown Client is a 404 with its reason; a Client name that would leave the clients folder (a path, `..`) is refused
- [x] A read endpoint lists the Clients: every folder in the clients folder holding an identity file, each with its name and tagline as the identity gives them, or the folder name and the validation message if the identity fails
- [x] The sidebar shows the Client switcher and "New Client"; switching keeps the screen (Threads, Runs, Setup) and opens it for the other Client; every screen's data is the picked Client's
- [x] Routes carry the Client, so a copied link opens the same Client and screen; the top bar's simulation control works for the picked Client
- [x] A Client added to the clients folder while the server runs appears in the switcher without a restart
- [x] Nothing is specific to Perfect Score; the second Client (`tests/clients/tidewater`) is served beside it in tests
- [x] Tests through the API: two Clients listed; each Client's threads are its own; an unknown Client and a path-like name are refused. A smoke test covers switching
- [x] The built files are rebuilt and committed; the README's `serve` line is updated

## Comments

Resolved on the `client-setup` integration branch: merged in `5748f73`. The code-review fixes merged in `50530c5`, and two fixes found in the browser (panes hold what they scroll, so only the panes scroll; a refused save names the file from inside the Client's folder) merged in `1f548bb`. `uv run scripts/check.py` passes on that tree (645 Python tests, 46 dashboard tests).

The code review moved the choice of which Client the dashboard opens on into the core; the API and the CLI call it. Last, the switcher's note for a Client whose identity file fails names the file from inside the Client's folder (`identity.toml: ...`), as refusals do, not by its full path.
