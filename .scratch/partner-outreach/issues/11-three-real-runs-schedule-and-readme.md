# 11: Three real runs, schedule and README

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** The hand-back: the three required runs performed against the real model with their outputs committed, a documented schedule, and a README the owner can assess the build from.

**Blocked by:** 06, 10

**Status:** resolved

- [x] Each run saves its report (decisions with reasons, the queue, Hand-offs, counts, tokens and cost) as a file as well as printing it
- [x] From a fresh database: Run 1 (2026-12-21), approve all, Run 2 (2026-12-22), Run 3 (2026-12-22 with the Fact sheet removed) are performed against the real model
- [x] The three reports, the Outbox file and the alert from Run 3 are committed in an outputs folder, and the Fact sheet is restored afterwards
- [x] The real outcomes match the answer key; any difference is fixed or explained in the README
- [ ] Every real Draft is read by a person against the brief's business rules before the outputs are committed
- [x] A crontab line for the daily run is documented, with how the run date is supplied
- [x] The README covers: how to install and run, the commands, how it's built (roles, the three kinds of rule, the Guarantees, the Skill, memory, safe failure), how each required item R1 to R7 is met, how to add a Client or change a rule, and what is unfinished
- [x] The README notes that the Fact sheet gives no web address or phone number, so emails name neither
- [x] No secret is committed; the example environment file is

## Comments

Resolved on the `partner-outreach` integration branch: merged in `54dc79d`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.

The three real runs were redone from a fresh database on the final code in the review fixes ($0.1089). Run 1 and Run 3 match the answer key. In Run 2, B-09's reply went to a person instead of being drafted (the Decider split the request; the Reviewer failed the Writer's Draft); the README explains it under "Where it misses".

Left unticked for Liam: every real Draft in `outputs/` read by a person against the brief's business rules.
