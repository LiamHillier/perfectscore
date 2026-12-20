# 08: Replies answered or handed off

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** Every reply that is not a Stop is read against its Thread. Questions the Fact sheet covers are answered in a Draft; questions it doesn't cover go to a person as a Hand-off with a one-line summary; a reply with both gets both. Anything unclear goes to a person.

**Blocked by:** 04, 07

**Status:** ready-for-agent

- [ ] For each reply the Decider returns the questions the Fact sheet covers with the Facts that answer them, the questions it doesn't cover each with a one-line summary and the words it was asked in, quoted from the reply, or unsure
- [ ] The quoted words are stored on the Hand-off; the dashboard highlights them in the reply only when they are found there word for word (ticket 13)
- [ ] A reply Draft's subject is "Re: " plus its Thread's subject, set by code
- [ ] The reply text reaches every model inside delimited data blocks, as data
- [ ] Covered questions produce a Draft written with the whole Thread as context; it answers the question first, is shorter than the message it answers, and does not repeat the first email
- [ ] Uncovered questions open a Hand-off with the one-line summary; the Hand-off topics in the rules file (referral fees, commissions, partnership terms, meetings, call-backs) are always uncovered
- [ ] Each Hand-off records what caused it: the Hand-off topic it matched where there is one, otherwise an uncovered question, an unsure Decider, an unknown Thread or a Suppressed sender; the dashboard shows it inside the Thread (ticket 13)
- [ ] A mixed reply produces both; its Draft says a team member will follow up on the rest and names no time; the Draft and the Hand-off are linked through the reply they came from
- [ ] A reply with nothing answerable opens a Hand-off only, with no holding email
- [ ] An unsure outcome, a reply to an unknown Thread, and a reply from a Suppressed Business each open a Hand-off
- [ ] Reply Drafts pass through the same checks and Reviewer as first emails
- [ ] A Thread never has two Drafts waiting: a reply arriving while a Draft for its Thread is still waiting produces one Draft that answers both, and the waiting one is withdrawn with a reason
- [ ] Day 2 outcomes match the answer key: B-01 Draft plus Hand-off for referral fees; B-03 Draft stating no guarantee of approval or timeframe; B-09 Draft declining customer details and saying customers book directly; B-14 Hand-off only
- [ ] An approved reply Draft is appended to its Thread and written to the Outbox
