# 05: Approval and the Outbox

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** A person approves or rejects Drafts from the command line. Approval is the only way anything reaches the Outbox file, and it makes the Business Contacted and starts its Thread. Memory then holds across runs: a finished date re-run changes nothing, and a later day's Prospect at a Contacted Business is skipped.

**Blocked by:** 03

**Status:** resolved

- [x] `approve` takes one Draft or all queued Drafts; `reject` takes one
- [x] One core function performs approval: in one transaction it marks the Draft approved, appends the message to the Thread, marks the Business Contacted and records the Outbox entry, then appends the entry to the Client's Outbox file (JSON Lines)
- [x] Approval records the real time it happened; the core function takes the time as an argument and the command line reads the clock and passes it in, so tests supply their own
- [x] The Outbox entry carries the recipient, subject, text and time of approval
- [x] No other code writes to the Outbox; before any approval the Outbox is empty
- [x] Only a queued Draft can be approved or rejected; approving an approved, rejected or withdrawn Draft is refused with a reason
- [x] Approval re-checks the Guarantees and refuses a Draft whose Business is Suppressed
- [x] A rejected Draft leaves its Business uncontacted and it is not redrafted on a later run
- [x] Nothing is sent anywhere
- [x] Every Prospect is processed once per Client and run date; running a finished date again reports "nothing new" and changes nothing
- [x] After Day 1 is approved, running Day 2's Prospects skips B-16 as the same Business as B-01, already Contacted, and drafts for B-15
- [x] `thread` shows a Business's Thread in order

## Comments

Resolved on the `partner-outreach` integration branch: merged in `a91a9b9`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
