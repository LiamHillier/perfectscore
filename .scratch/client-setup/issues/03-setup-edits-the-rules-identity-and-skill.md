# 03: Setup edits the rules, identity and Skill

Read first: the spec (`.scratch/client-setup/spec.md`, the sections "Writing a Client's files" and "Dashboard"), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, `clients/perfect-score/rules.toml` and `identity.toml` (their comments are the template), and `src/outreach/client_setup.py`.

Design: the Setup board in the design is read-only. Add Edit to its identity, Skill and rules sections, and draw the forms, in the design's style.

**What to build:** On Setup, a person changes any rule, the identity or the Skill in forms. The core writes the rules file, identity file and `SKILL.md` from what was saved, with their explanatory comments, after checking them with the readers a run uses. These same forms are reused by New Client (issue 04).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Core functions write the rules file, the identity file and the Skill from data. Each validates with the readers a run uses (every Field rule's field mapped, operators from the fixed set, values the operator takes, required columns and identity lines present) and writes nothing if it fails, giving the same message a run would stop with
- [x] The rules file is written with the explanatory comments of the hand-made Perfect Score file, made generic ("# <Client name>'s rules."). Reading a written file gives back the same rules; Perfect Score's committed `rules.toml` and `identity.toml` are replaced by the renderer's output (same rules, same comments) so a dashboard save changes only what the person changed
- [x] Every write is refused while a run of that Client is going; a change takes effect from the next run and past decisions are unchanged; no write touches memory, the Outbox file, alerts or reports
- [x] The setup read endpoint gives the rules in the shape the forms edit, including the column mapping and each Field rule's reason template
- [x] Field rules form: one row per rule (name, field picked from the mapped columns, operator picked from the fixed set, values as a list or one value as the operator takes, reason template, "withdraws a waiting Draft"), with add, remove, and move up and down (order decides which failure is the skip). Judgement rules, Hand-off topics, Stop keywords and promise wording as editable lists. First-email Facts to leave out picked from the Fact names. The column mapping as a table (required: id, business, email)
- [x] Identity form (name, sender name, sign-off, unsubscribe line, first-email subject, optional tagline) and Skill form (name, description, body)
- [x] Each Setup section gains Edit, opening its form in place with Save and Cancel; a refused save shows its reason beside the buttons and keeps the input; after a save every screen's data is refreshed
- [x] The forms are components New Client can reuse with a proposal instead of a saved setup (issue 04)
- [x] API: write endpoints for the rules, identity and Skill, taking the Client's name, holding no logic of their own; the allowed-write-endpoints test is updated
- [x] Nothing is specific to Perfect Score; the second Client's files round-trip too
- [x] Tests through the core and the API: round trip for both Clients; Perfect Score's committed files are byte-identical to the renderer's output; a Field rule changed on Setup changes the next run's decisions (fake model) and not the earlier run's; an invalid rule (unmapped field, unknown operator, a list for "equals") changes no file and gives the run's message; a save during a run is refused. Smoke tests for the forms, including moving a Field rule
- [x] The built files are rebuilt and committed; the README's "change a rule" section says it can be done on Setup as well as in the file

## Comments

Resolved on the `client-setup` integration branch: merged in `42c183b`. The code-review fixes merged in `50530c5`, and two fixes found in the browser (panes hold what they scroll, so only the panes scroll; a refused save names the file from inside the Client's folder) merged in `1f548bb`. `uv run scripts/check.py` passes on that tree (645 Python tests, 46 dashboard tests).

A save writes the file from the renderer, so comments typed into the file by hand are not kept; the renderer's own comments are. The operators are one type built from the rules module, reaching the dashboard through the generated types. Checked in the browser: a Field rule changed from 0-30 to 0-40 km saved in 20.8 seconds from **Edit**, and a Judgement rule was added in 15.2 seconds.
