# 01: Every Client on one dashboard

Read first: the spec (`.scratch/client-setup/spec.md`, the section "Dashboard"), `GLOSSARY.md`, and the partner-outreach spec's "Dashboard" section.

Design: the design shows one Client in the sidebar with no switcher. Draw the switcher and the "New Client" action in the sidebar in the design's style (`docs/reference/dashboard-design.md`).

**What to build:** `serve` serves the whole clients folder. The sidebar lists every Client in it and switches between them; the routes carry the Client. "New Client" is in the sidebar but only opens an empty placeholder screen here (issue 04 builds it).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `outreach serve [CLIENT] [--clients DIR]`: the Client is optional and only says which Client the dashboard opens on; without it the dashboard opens on the first Client by name
- [ ] The API resolves each `{client}` in the clients folder; an unknown Client is a 404 with its reason; a Client name that would leave the clients folder (a path, `..`) is refused
- [ ] A read endpoint lists the Clients: every folder in the clients folder holding an identity file, each with its name and tagline as the identity gives them, or the folder name and the validation message if the identity fails
- [ ] The sidebar shows the Client switcher and "New Client"; switching keeps the screen (Threads, Runs, Setup) and opens it for the other Client; every screen's data is the picked Client's
- [ ] Routes carry the Client, so a copied link opens the same Client and screen; the top bar's simulation control works for the picked Client
- [ ] A Client added to the clients folder while the server runs appears in the switcher without a restart
- [ ] Nothing is specific to Perfect Score; the second Client (`tests/clients/tidewater`) is served beside it in tests
- [ ] Tests through the API: two Clients listed; each Client's threads are its own; an unknown Client and a path-like name are refused. A smoke test covers switching
- [ ] The built files are rebuilt and committed; the README's `serve` line is updated
