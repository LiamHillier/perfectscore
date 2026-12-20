# 07: Stops

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** When a reply asks not to be contacted, in any wording, the Business is Suppressed for good. Nothing is drafted in answer, anything queued for it is withdrawn, and no later approval or run can contact it. This ticket introduces reading the day's replies and matching each to its Thread.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] A run reads the day's replies, matches each to its Thread, and appends it to the Thread
- [ ] Replies are processed before new Prospects
- [ ] A keyword check from the rules file catches a Stop in code; otherwise the Decider is asked and may return Stop
- [ ] A Stop Suppresses the whole Business by domain, records the source and date, and writes a decision with a one-line reason
- [ ] No Draft, confirmation or other email is produced for a Stop
- [ ] Any queued Draft for the Business is withdrawn with a reason
- [ ] A later Prospect at a Suppressed Business is skipped, on any day
- [ ] Approval of a Draft for a Suppressed Business is refused
- [ ] Suppression cannot be undone by any command or rules file edit
- [ ] Day 2's reply from B-02 ("Remove me from your list.") is handled as a Stop
- [ ] Each reply is processed once; replies that are not Stops are left for ticket 08
