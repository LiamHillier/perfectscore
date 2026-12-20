# 02: Stop safely without a Fact sheet

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** When the Client's Fact sheet is missing, empty or unparseable, the run stops before doing anything else, writes an alert, and exits with an error. A rules or identity file that fails validation stops the run the same way with a message naming the problem.

**Blocked by:** 01

**Status:** resolved

- [x] The Fact sheet check is the first step of every run, before the check for whether the date has already been run
- [x] A missing, empty or unparseable Fact sheet writes an alert file to the Client's alerts folder with the run date, the path and the cause
- [x] The process exits with an error code distinct from success and from the warning code
- [x] The run is logged as stopped; no Prospect, decision, Draft or Outbox entry is added or changed
- [x] Facts remembered from an earlier run are never used as a fallback
- [x] A rules file that doesn't parse or names an unknown operator, and an invalid identity file, stop the run with a clear message
- [x] Tests cover each of: missing, empty, unparseable Fact sheet; bad rules file; and that memory is unchanged afterwards

## Comments

Resolved on the `partner-outreach` integration branch: merged in `1141d4e`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
