# 01: Day 1 Prospects checked against Field rules

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** An operator runs the pipeline for the Perfect Score Client on 2026-12-21 and gets a decision with a one-line reason for every Prospect in the Day 1 list. This ticket sets up the project (uv, ruff, mypy, pytest), creates the Perfect Score Client folder from the brief's data (rules file, identity file, Fact sheet, do-not-contact list, Day 1 inbox), and builds the path from the `run` command through Client loading, Field rules and the row-level Guarantees to memory and a printed report. No model is called yet: a Prospect that passes is recorded as eligible.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] One command installs dependencies and one command runs lint, types and tests
- [x] `run` takes a Client and a run date; the date is never read from the system clock
- [x] The Client folder holds the brief's data unchanged, with column names mapped in the rules file
- [x] Field rules are entries in the rules file (name, field, operator, value, reason) and run in file order; the first failure decides the skip and all failures are stored
- [x] Operators available: is one of, is not one of, in ranges, equals, is not empty; each has unit tests on boundary values (4299 and 4300, 2486 and 2487)
- [x] A Business is identified by lower-cased email domain; within a run the first Prospect of a Business wins and later ones are skipped naming the earlier Prospect
- [x] The do-not-contact list is honoured as a Guarantee in code, not as a Field rule
- [x] Day 1 outcomes match the spec's answer key: B-05, B-06, B-07, B-08, B-10, B-11, B-12 and B-13 skipped with the stated reasons; B-01, B-02, B-03, B-04, B-09 and B-14 eligible
- [x] Prospects and one decision row per Prospect are stored in the Client's own database file
- [x] The run prints a report listing every Prospect with its outcome and reason
- [x] Tests drive the core's public interface against a temporary copy of the Client folder

## Comments

Resolved on the `partner-outreach` integration branch: merged in `af0f856`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
