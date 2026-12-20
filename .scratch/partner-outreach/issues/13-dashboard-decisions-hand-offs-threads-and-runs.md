# 13: Dashboard: decisions, Hand-offs, Threads and runs

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** The other four dashboard screens, so a reviewer can follow the reasoning, the open Hand-offs, each conversation and each run without a terminal.

**Blocked by:** 06, 08, 12

**Status:** ready-for-agent

- [ ] Decisions screen: every Prospect and reply with its outcome, rule and one-line reason, filterable by run and by outcome
- [ ] Hand-offs screen: open and resolved Hand-offs with their one-line summaries and a link to the Thread; a Hand-off can be marked resolved with a note
- [ ] Thread screen: the first email, each reply and each Draft or approved answer in order, with each Draft's status
- [ ] Runs screen: each run's date, status, counts, tokens per role and cost; a stopped run shows its alert
- [ ] Navigation links the screens, and a decision links to its Draft, Hand-off or Thread
- [ ] API read endpoints for decisions, Hand-offs, a Thread and runs, and a write endpoint for resolve, all over the core's public interface
- [ ] Each screen has a smoke test
- [ ] The built files are rebuilt and committed
