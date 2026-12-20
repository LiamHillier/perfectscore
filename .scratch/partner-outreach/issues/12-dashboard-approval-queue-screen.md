# 12: Dashboard: Threads screen

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

Stack reference: the damis-eval dashboard (React on Vite, TanStack Router and Query, Tailwind, shadcn/ui, API types generated from the OpenAPI document). No React framework.

Design: follow the Threads board and its Outbox board in the linked design (`docs/reference/dashboard-design.md`). Read the live version; it may have changed. The Threads board is clickable: press Play to see the filters, selection, approve and reject working.

**What to build:** `serve` starts one Python process that serves both an API and the built dashboard. Its first screen is Threads, the one place a person works: a list of Businesses with filters, and beside it the Thread picked, with its messages in order and its waiting Draft, approved or rejected through the same core function as the command line. The Approval queue and the Outbox are filters on this list. Ticket 13 adds Hand-offs to the same screen.

**Blocked by:** 05

**Status:** resolved

- [x] `serve` takes the Client's name and starts FastAPI, which exposes the API and serves the dashboard's built files; the dashboard shows that one Client; no Node is needed at run time
- [x] The design's fonts (Geist, Geist Mono, Instrument Serif) are bundled in the built files; the running dashboard makes no request to any other site
- [x] The dashboard's built files are committed, and one documented command rebuilds them
- [x] API: list the Threads, read a Thread, list the Outbox, approve a Draft, approve all queued Drafts, reject a Draft, and read the Client's name and the short line under it, each for a named Client; they call the core's public interface and hold no logic of their own
- [x] The approve endpoints read the clock and pass the time to the core (ticket 05)
- [x] There is no endpoint that starts a run
- [x] TypeScript API types are generated from the OpenAPI document, not hand-written
- [x] All dashboard data goes through TanStack Query; no raw fetch calls in components
- [x] The shell every screen shares is built here: the sidebar with the Client's name, the identity file's optional short line under it (for Perfect Score, "ACL 562270"), the link to Threads with the count of Threads that need a person, and the top bar with its "Nothing is sent from here" note. Ticket 13 adds the link to Runs and the latest run's status, and ticket 16 adds the link to Setup
- [x] The list has one row per Business: its Prospect id, name, a one-line summary and a pill for what is waiting ("Draft waiting" here; ticket 13 adds the Hand-off pill). The list of Threads holds every Business with at least one message or a queued Draft, so a Claimed Business whose first email is still waiting is in it
- [x] Filters, each with its count: Needs you (the default), Approval queue, Outbox and All. Until ticket 13, Needs you and Approval queue hold the same Threads
- [x] The Outbox filter lists every approved email, one row per email in the order approved, with its Business, kind (first email or reply) and time of approval; picking a row opens its Thread. The line above the list says it is the Outbox file and that nothing is sent from it
- [x] The Thread picked shows its messages in order under date markers: each approved email with its subject and time of approval (long ones folded, with "Show full email"), each reply with when it was received, then the waiting Draft with its recipient, subject and text
- [x] Approve and Reject sit under the waiting Draft, with the note that approving writes to the Outbox file and sends nothing. The design's key hints work: A approves and R rejects the Draft shown
- [x] "Approve all waiting Drafts" approves every queued Draft through the same core function, and shows how many there are
- [x] Beside the Thread: the Business (state, type, area, domain, and what happened to each of its Prospects), and for the Draft three lines composed from stored fields: why it was drafted (the decision's one-line reason), what it was checked against (the code checks and the Reviewer, from ticket 04), and what it was written from (the Facts used, by name). No role returns text only for display
- [x] A check that failed is never folded into those three lines; ticket 13 shows it in full
- [x] A field the Client's Prospect list does not have is left out, not invented; nothing on the screen is specific to Perfect Score
- [x] After approve or reject the Thread stays on screen and shows the result: the Draft marked approved and in the Outbox, or rejected; the counts and the list update
- [x] A filter with nothing in it shows a short line saying so, in the design's style
- [x] A refused approval (withdrawn Draft, Suppressed Business) shows its reason as a message beside the buttons, in the design's style; the design has no board for it
- [x] A Draft withdrawn while the screen is open leaves the list the next time it is read
- [x] API tests through FastAPI's test client: the Threads list and its counts, approve writes the Outbox, approving a withdrawn Draft is refused
- [x] The screen has a smoke test

## Comments

**2026-12-20, design check.** The Approval queue board (`project/Main.dc.html`, as it stood on this date) was read against this ticket and the spec. The points below are places where the design shows something the spec does not provide or rules out. None is decided here; each needs an answer from Liam.

1. **Subject line.** Every Draft on the board has a Subject ("Introducing Perfect Score", "Re: Introducing Perfect Score"). The spec has no subject anywhere: the Writer returns only the email text and the Facts used. Who sets the subject (the identity file, code, or the Writer), and does it go in the Outbox entry?
2. **Approval dates.** The header counts Drafts "written to the Outbox today", and the Thread board's history shows "Approved: written to the Outbox, 21 Dec". The spec never reads the system clock and records no approval time. Does approval record the real time, or do these dates come off the screens?
3. **Fonts.** The board loads Geist, Geist Mono and Instrument Serif from Google Fonts. The spec rules out contact with any service other than the Anthropic API, and the dashboard is served from committed built files. Bundle the fonts in the build, or use system fonts?
4. **The Client in the sidebar.** The board shows one Client with "ACL 562270" under its name and no way to switch. The identity file has no licence line, and the spec does not say how the dashboard knows which Client to show (every API call takes the Client's name).
5. **States the board does not draw.** A refused approval with its reason (a criterion above), and a Draft that is withdrawn while the screen is open.
6. **Wording that is not stored.** The one line under each Business in the list ("Asks what you do, how quickly, and about referral fees") and the step text in "How this draft was made" ("Answered from 5 Facts, with today's booking time of 5 business days") are written by hand in the design. Should the screen compose them from stored fields (the decision's reason, the count of Facts used), or should a role return them?

**2026-12-20, answers.** Liam took the recommendation on every point. The spec and the criteria above now say the same.

1. **Subject line.** The identity file holds the first email's subject. Code sets it, and sets "Re: " plus the Thread's subject on a reply. The Writer never writes one. It is stored on the Draft and in the Outbox entry (tickets 03, 05 and 08).
2. **Approval dates.** Approval records the real time. The core takes the time as an argument; the command line and the API read the clock and pass it in (ticket 05).
3. **Fonts.** Bundled in the built files. Nothing is loaded from another site.
4. **The Client in the sidebar.** `serve` takes the Client's name and the dashboard shows that one Client, with no switcher. The identity file gains an optional short line shown under the name.
5. **States the board does not draw.** The builder works them out in the design's style: a message beside the buttons for a refused approval, and a withdrawn Draft leaves the list on the next read.
6. **Wording that is not stored.** Composed by the dashboard from stored fields. No role returns text only for display.

**2026-12-20, dashboard checked against the brief.** Liam asked that the dashboard cover the whole brief, including settings, Skill, rules and configuration. Two things the brief asks for had no place on any screen: the Skill and business rules (R7 and the rules list), and the Outbox (R2). The Outbox view was added to this ticket and the read-only Setup screen is ticket 16. Decision taken without asking, to be overruled if wrong: the Setup screen is read-only, so the Client's files stay the only place a rule changes.

**2026-12-20, three screens.** Liam asked for the dashboard to be simpler while still meeting the brief, and took all six changes offered. The design was redrawn the same day and the spec's Dashboard section now describes it.

1. One list for everything that needs a person. The Approval queue and the Hand-offs are filters on one Threads list, one row per Business. The filters keep the brief's words.
2. One detail view. The Thread holds its waiting Draft and its open Hand-off, each with its action beneath it. The separate queue, Hand-offs and Thread screens are gone.
3. Decisions moved into Runs. Pick a run to see what it decided and why.
4. One text box on a Hand-off with two actions: draft from it, or close without an email.
5. Setup no longer shows the column mapping or the models. The model each role used is on the Runs screen.
6. "How this draft was made" went from seven steps to three lines beside the Draft: why it was drafted, what it was checked against, and what it was written from. A failed check is still shown in full.

The first screen is called Threads, not Inbox as first offered, because the spec already uses "inbox" for the dated input folders. The earlier six boards are kept on the design's second page, marked superseded; do not build from them.

For this ticket that means: the queue is a filter, the Outbox is a filter, and the side panel's "How this draft was made" steps became the three lines. The header's count of Drafts approved today is gone; the Outbox filter's count replaces it.

Resolved on the `partner-outreach` integration branch: merged in `6f181e9`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
