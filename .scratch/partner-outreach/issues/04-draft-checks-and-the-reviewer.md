# 04: Draft checks and the Reviewer

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** No Draft reaches the Approval queue without passing code checks and the Reviewer. A Draft that fails goes to a person as a Hand-off carrying the Draft and the reason. A person can list Hand-offs and mark one resolved with a note.

**Blocked by:** 03

**Status:** resolved

- [x] Code checks on every Draft: the Client's name appears; the unsubscribe line is present; none of the promise wording listed in the rules file appears; there is no request for customer personal or credit details
- [x] The Reviewer compares each Draft with the Fact sheet and returns pass or fail with a reason for any claim the Fact sheet doesn't support
- [x] Each code check's result and the Reviewer's verdict and reason are stored on the Draft, passes included; the dashboard shows them (ticket 12)
- [x] A Draft failing either check is not queued; a Hand-off is opened with the Draft text, the one-line reason and a decision row
- [x] Every Hand-off records what caused it (a failed code check, the Reviewer, or an unsure Decider here; ticket 08 adds the rest); the dashboard shows it (ticket 13)
- [x] A Prospect or reply the Decider was unsure about opens a Hand-off with its reason
- [x] `handoffs` lists open Hand-offs with their one-line summaries; `resolve` closes one with a note
- [x] Resolving a Hand-off with a note produces no Draft (drafting from a Hand-off with Guidance arrives in ticket 15)
- [x] Tests script the fake Writer to produce: promise wording, a missing Client name, a request for customer details, and an unsupported claim; each becomes a Hand-off

## Comments

Resolved on the `partner-outreach` integration branch: merged in `d0ac1f6`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
