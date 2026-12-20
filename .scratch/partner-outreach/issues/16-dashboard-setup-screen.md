# 16: Dashboard: setup screen

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

Design: follow the Setup board in the linked design (`docs/reference/dashboard-design.md`). Read the live version; it may have changed.

**What to build:** A read-only screen showing what the pipeline is working from for the Client: its identity, its Skill, its three kinds of rule, its Fact sheet in force, and who must never be contacted. It is where a reviewer sees the brief's business rules and the Skill (R7), and where a rule changed in the Client's files during a live session can be seen to have taken.

**Blocked by:** 07, 09, 12

**Status:** resolved

- [x] The shell from ticket 12 gains a link to this screen
- [x] One core function reads the Client's setup from its folder each time it is asked for; one API read endpoint returns it for a named Client
- [x] Identity: the Client's name as it must appear, the sender name, the sign-off, the exact unsubscribe line, the first email's subject and the short line shown under the name
- [x] Skill: the name, description and body of the Client's `SKILL.md`, shown as written, with a line saying the Writer loads it on every Draft
- [x] Field rules in file order with each rule's name, field, operator and value; Judgement rules as their sentences; the Guarantees, marked as fixed for every Client
- [x] The Hand-off topics, the Stop keywords and the promise wording that is rejected
- [x] The Fact sheet in force, with each Fact's detail, and for a changed Fact the date of the change and the earlier value
- [x] One never-contact list holding the do-not-contact list and the Suppressions, each with its source and date
- [x] No secret is returned by the API or shown
- [x] The screen is read-only: there is no control and no endpoint that changes a rule, the Skill, the Fact sheet or any setting
- [x] After a rule is edited in the Client's files, reloading the screen shows the new value with no restart
- [x] A rules or identity file that fails validation shows the same message a run would stop with; a missing Fact sheet shows that it is missing
- [x] Nothing on the screen is specific to Perfect Score; the second Client from ticket 10 shows its own rules and Skill
- [x] An API test through FastAPI's test client reads the setup, and the screen has a smoke test
- [x] The built files are rebuilt and committed

## Comments

**2026-12-20, three screens.** Liam asked for the dashboard to be simpler while still meeting the brief. For this ticket: the Setup screen no longer shows the column mapping, the model each role uses, the MCP server or the API key. The column mapping stays in the Client's files; the model each role used is on the Runs screen (ticket 13). The do-not-contact list and the Suppressions are one never-contact list. The full list of changes is under Comments in tickets 12 and 13.

Resolved on the `partner-outreach` integration branch: merged in `56ae839`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
