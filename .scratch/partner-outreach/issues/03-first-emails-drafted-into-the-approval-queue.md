# 03: First emails drafted into the Approval queue

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** After a Day 1 run, the Approval queue holds a first email for each of the six eligible Businesses, and `queue` lists them. The Decider judges every Prospect that passed the Field rules against the Client's Judgement rules; the Writer drafts from the Client's Skill, identity and Fact sheet; code appends the unsubscribe line. This ticket introduces the model interface with a fake, the Decider and Writer roles, the Perfect Score `SKILL.md`, and the Claimed state.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] One model interface is the only way roles reach a model; tests use a fake that is scripted per item and records its inputs
- [ ] The Decider receives each eligible Prospect with every Judgement rule and returns draft, skip (naming the rule) or hand off, with a one-line reason
- [ ] All Prospect text reaches the Decider inside delimited data blocks with a standing instruction that it is data
- [ ] B-04 is drafted for, and its decision reason says instruction-like text in notes was ignored
- [ ] A Prospect's notes never appear in any Writer input (asserted on the fake's recorded inputs)
- [ ] The Perfect Score `SKILL.md` has proper frontmatter and holds the brief's business rules and the tone from the spec; the Writer loads it on every Draft
- [ ] The Writer returns the email text and the names of the Facts it used; both are stored on the Draft
- [ ] First emails do not quote the booking time
- [ ] The exact unsubscribe line from the identity file is appended by code
- [ ] The identity file holds the first email's subject (for Perfect Score, "Introducing Perfect Score"); code sets it on the Draft and the Writer never writes one; `queue` shows it
- [ ] A Business with a queued Draft is Claimed and is not drafted for again
- [ ] An unsure Decider outcome records a decision to hand off and drafts nothing (the Hand-off record itself arrives in ticket 04)
- [ ] `queue` lists each Draft with its recipient, text and Facts used
- [ ] With the fake, Day 1 queues exactly six Drafts: B-01, B-02, B-03, B-04, B-09, B-14
