# 09: Overnight changes withdraw or update

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** A change that arrives overnight takes effect on that day's run. A changed Fact is used from then on, a queued Draft that relied on the old value is withdrawn and redrafted, and a queued Draft whose Business has closed is withdrawn. The decision log says which already-approved emails quoted the old value.

**Blocked by:** 05

**Status:** resolved

- [x] The effective Fact sheet for a run is the Fact sheet file with every Fact change dated on or before the run date applied in order; the Fact sheet file is never rewritten
- [x] The Facts in force at each run are stored, and a change is recorded as a decision with a one-line reason
- [x] A queued Draft that used a changed Fact is withdrawn with a reason and a new Draft is written from the current Facts
- [x] The decision log names every approved email that used the changed Fact, or states that none did
- [x] A queued Draft is withdrawn with a reason when its Business's status becomes closed in a later list, or its domain is added to the do-not-contact list
- [x] A withdrawn Draft cannot be approved
- [x] Day 2's change (booking time 2 to 5 business days) is applied; the log states no queued Draft used it and no approved email quoted it
- [x] A test leaves a Draft that quotes the booking time unapproved overnight and asserts it is withdrawn and redrafted with the new value

## Comments

Resolved on the `partner-outreach` integration branch: merged in `7927e6c`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.

After the code review, a Field rule withdraws a waiting Draft unless it opts out with `withdraws_queued_draft = false` (the contact-level rules do).
