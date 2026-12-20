# 04: New Client from a pasted Brief

Read first: the spec (`.scratch/client-setup/spec.md`, the sections "The Brief", "Writing a Client's files" and "Dashboard"), `GLOSSARY.md`, and `docs/reference/brief.md` (the shape every Brief takes).

Design: no design exists for New Client. Draw it in the design's style, reusing Setup's forms from issues 02 and 03.

**What to build:** A person pastes a whole Brief; code splits its CSV blocks word for word and dates each day's blocks; the review shows every part in Setup's forms; Create writes a new Client folder and switches to it. No model is called in this issue: the rules, identity and Skill start empty (or as the person fills them); issue 05 adds the Brief reader's proposal.

**Blocked by:** 01, 02, 03

**Status:** ready-for-agent

- [ ] A core function splits a Brief as the spec's "The Brief" section says: blocks found by header row, kinds from the header, each day's date from the Brief's own text, lines trimmed, nothing rewritten; it returns the blocks with kind and date (or none), and the text it could not place
- [ ] The brief in `docs/reference/brief.md` splits into exactly the committed Perfect Score data files (same rows in the same order): the Fact sheet, the do-not-contact list, Day 1's business list on 2026-12-21, and Day 2's business list, Fact changes and replies on 2026-12-22
- [ ] A core function creates a Client folder from the rules, identity, Skill and files: it validates every part with the readers a run uses and refuses, writing nothing, if any part fails or the folder exists; it writes into a temporary folder and renames it into place
- [ ] New Client step one: one box for the Brief, "Read brief" and "Start without a brief"
- [ ] Step two, the review: identity, Skill, rules, Fact sheet, do-not-contact list and inbox days in Setup's forms; each block's date, editable; any block can be pasted or uploaded on its own instead; what the splitter could not place; each part's validation message beside it; the folder name (defaulting to the identity name in lower case with hyphens) and Create
- [ ] Create refused shows the reason beside it and keeps everything; Create done opens the new Client's Setup screen, and it is in the switcher
- [ ] Leaving the review before Create asks for confirmation (the existing dialog) and saves nothing
- [ ] Adding days to an existing Client (spec, "Adding days"): Setup's inbox days gain "Paste days", which takes a fragment in the Brief's shape (for example "DAY 3 NEW BUSINESSES" and "DAY 3 REPLIES" with their CSV), places each block with the same splitter, defaults an undated day to the day after the last inbox date, shows the dates for confirming, and saves each day through issue 02's inbox write. A Fact sheet or do-not-contact block in a fragment is listed, not saved
- [ ] API: a read endpoint that splits a Brief, and a write endpoint that creates a Client, holding no logic of their own; the allowed-write-endpoints test is updated
- [ ] Nothing is specific to Perfect Score
- [ ] Tests: the brief splits into the committed files byte for byte (ignoring line endings); indented paste; a missing date (Create refused until set); a block with no day; two business lists on one date refused; a quoted comma; an unknown header reported as unplaced. A Client created from the split brief plus Perfect Score's rules, identity and Skill runs Day 1 and Day 2 with the fake model to the same outcomes as `clients/perfect-score`. A failing part or an existing folder writes nothing. A pasted Day 3 fragment with no date is saved on the day after the last inbox date and the simulation offers it next. Smoke tests for both steps and for "Paste days"
- [ ] The built files are rebuilt and committed; the README gains "Pointing it at a new business"
