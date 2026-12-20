# 15: Answering a Hand-off with Guidance

Read first: the spec (`.scratch/partner-outreach/spec.md`, the section "Answering a Hand-off"), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** A person can answer a Hand-off from inside it. They type Guidance, the Writer drafts an email from the Fact sheet, the Thread and that Guidance, and the Draft goes through the same checks into the same Approval queue. Approving it resolves the Hand-off. Closing a Hand-off with a note and no email still works. This ticket builds the core function and the `draft` command; the dashboard's part is in ticket 13.

**Blocked by:** 08

**Status:** resolved

- [x] `draft` takes a Hand-off and Guidance text and calls one core function; the core takes the time as an argument and the command line reads the clock and passes it in
- [x] Before any model call the Guarantees are re-checked and the Fact sheet is read fresh from the Client's files as at the Client's latest run date; a missing or unreadable Fact sheet is refused with the same alert as a run, and a Suppressed Business is refused with a reason
- [x] One email back per Thread: a Thread never has two Drafts waiting. If a Draft is already waiting for the Thread, the new Draft answers everything that one did as well as the Hand-off, and the waiting one is withdrawn with a reason once the new one has passed its checks
- [x] If the earlier Draft was already approved, the new Draft is a follow-up and does not repeat it
- [x] The Writer receives the Skill and identity, the effective Fact sheet, the Thread so far, everything in it still unanswered, and the Guidance in its own block, together with any Guidance the waiting Draft was written from; it never receives a Prospect's notes
- [x] Code sets the subject and appends the unsubscribe line; every code check from ticket 04 runs unchanged, so Guidance cannot produce promise wording or a request for customer details
- [x] The Reviewer is given the Fact sheet and the Guidance and passes a claim only if one of them supports it
- [x] A Draft that passes is queued, linked to every Hand-off whose Guidance it used, with the Facts used and the Guidance stored on it; `queue` shows the Guidance beside the Draft
- [x] Those Hand-offs stay open while the Draft is queued; approving the Draft resolves each of them with its Guidance as the note; rejecting it leaves them open
- [x] A Draft that fails a check opens no second Hand-off and replaces nothing, so a Draft already waiting stays as it was; the failure reason is stored on the same Hand-off, and `draft` can be run again with different Guidance
- [x] A model error changes nothing and is reported
- [x] A Hand-off for an uncovered question drafts a reply; a Hand-off carrying a failed Draft drafts a new one in its place; a Hand-off for a Prospect the Decider was unsure about drafts a first email and makes the Business Claimed
- [x] Guidance is used for that one Draft only: it is never added to the Fact sheet and no later Draft receives it
- [x] The calls, tokens and cost are stored on the Draft, and `runs` reports the total made outside runs on its own line
- [x] `resolve` with a note still closes a Hand-off and produces no Draft
- [x] Tests with the fake model: Guidance on B-01's referral-fees Hand-off, given while B-01's reply Draft is still waiting, leaves one Draft waiting for that Thread, the earlier one withdrawn, and approving it resolves the Hand-off; the same Guidance given after the reply Draft was approved queues a follow-up; a scripted Draft with promise wording fails and leaves the Hand-off open with the reason; a Suppressed Business and a removed Fact sheet are each refused before any model call; the fake's recorded inputs show the Guidance reached the Writer and the Reviewer
- [x] The README says how this keeps to the brief's rule to answer only from the Fact sheet: the person supplies the answer, the Writer only words it, the queue shows which part came from the person, and a person approves it

## Comments

Resolved on the `partner-outreach` integration branch: merged in `da5737e`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.

After the code review, Guidance on a Prospect's Hand-off shows the Writer and Reviewer the Prospect's fields, never the Decider's reason, which may repeat the notes.
