# 10: Full scenario and a second Client

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** One scenario test encodes the spec's answer key for all three required runs, and a made-up second Client proves that nothing about Perfect Score lives in code.

**Blocked by:** 02, 08, 09

**Status:** resolved

- [x] One test, with the fake model and no API key, runs Day 1, approves all, runs Day 2, then runs Day 2 again with the Fact sheet removed, asserting the answer key row by row: outcome and rule for every Prospect and reply, six then four queued Drafts, two open Hand-offs, B-02 Suppressed, and a clean stop on the third run with memory unchanged
- [x] A second Client folder exists for tests with a different business, different column names, different target types and area, different Hand-off topics, its own Skill and Fact sheet, and at least one Judgement rule
- [x] The second Client runs end to end with no change to any code
- [x] A test changes one Field rule's value and adds one Judgement rule in a copy of a Client folder and asserts the next run's decisions change accordingly
- [x] The two Clients' databases are separate files and neither run touches the other's
- [x] Any Perfect Score specific word found in code (not in its Client folder or tests) is removed

## Comments

Resolved on the `partner-outreach` integration branch: merged in `4555a8b`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
