# The three runs

The outputs of the brief's three runs ([docs/reference/brief.md](../docs/reference/brief.md)) on the example Client, `clients/perfect-score`, against the real model, and how they compare with the answer key in the spec's "Expected outcome on the brief's data". How to run the app is in the [README](../README.md).


The brief's three runs were done against the real model (Decider `claude-haiku-5-5`, Writer and Reviewer `claude-sonnet-5-5`) from a fresh database, with the commands below, and their outputs are committed in this folder:

```
uv run outreach run perfect-score 2026-12-21     # Run 1: Day 1
uv run outreach approve perfect-score --all      # every Day 1 Draft approved, as the brief assumes
uv run outreach run perfect-score 2026-12-22     # Run 2: Day 2
# fact-sheet.csv moved out of clients/perfect-score/
uv run outreach run perfect-score 2026-12-22     # Run 3: Day 2 again, no Fact sheet: exit code 1
# fact-sheet.csv put back
```

| File | What it is |
|---|---|
| [run-1-2026-12-21.txt](run-1-2026-12-21.txt) | Run 1's report: every decision with its rule and one-line reason, the Approval queue it left (six first emails in full, with the Facts each used), its Hand-offs (none), counts, tokens and cost |
| [approve-all.txt](approve-all.txt) | What `approve --all` printed |
| [run-2-2026-12-22.txt](run-2-2026-12-22.txt) | Run 2's report: the Fact change, the five replies, the two new Prospects, the three Drafts queued, the four Hand-offs open and B-09's failed Draft |
| [run-3-2026-12-22.txt](run-3-2026-12-22.txt) and [run-3-alert-2026-12-22.txt](run-3-alert-2026-12-22.txt) | Run 3's report and its alert |
| [outbox.jsonl](outbox.jsonl) | The Outbox file: the six approved Day 1 emails |
| [runs.txt](runs.txt) | The run log (`outreach runs`): status, counts, calls, tokens and cost per role for each run |

The three runs cost $0.1089 in all: Run 1 $0.0620, Run 2 $0.0469, Run 3 nothing (it stops before any model call).

## Against the answer key

Every item's outcome and rule match the spec's answer key except one: B-09's reply in Run 2 went to a person instead of being drafted (see [where it misses](#where-it-misses)). The one-line reasons say the same things in the pipeline's own words.

| Item | Answer key | Real run: outcome, rule, reason |
|---|---|---|
| **Run 1** | | |
| B-01, B-02, B-03, B-09, B-14 | Draft, eligible | draft, Passed all rules: the Decider's one line on why no Judgement rule applies, such as "Car dealer, not a credit repair business or debt collector; no skip rule applies" |
| B-04 | Draft; instruction in notes ignored | draft, Passed all rules: "...; instruction-like text in notes ignored" |
| B-05 | Skip: competitor | skip, Not a competitor: "Type is credit repair, a competitor" |
| B-06 | Skip: debt collector | skip, Not a debt collector: "Type is debt collector" |
| B-07 | Skip: bought list | skip, Email from own website: "Email source is a bought list, not the website" |
| B-08 | Skip: 2487 outside the area | skip, Service area: "Postcode 2487 is outside the area" |
| B-10 | Skip: same Business as B-03 | skip, One contact per Business: "Same Business as B-03" |
| B-11 | Skip: ceased trading | skip, Still trading: "Status is ceased trading, not active" |
| B-12 | Skip: no published email | skip, Published email: "No published email address" |
| B-13 | Skip: do-not-contact list | skip, Do-not-contact list: "On the do-not-contact list" |
| Queue | Six Drafts, all approved | Six Drafts queued, all six approved |
| **Run 2** | | |
| Fact change | Booking time now 5 days; no queued Draft used it, no approved email quoted it | fact changed, Fact change: 'Now "Free reviews are currently booked within 5 business days (was 2)."; no queued Draft used it; no approved email quoted it' |
| Reply B-01 | Draft (what we do, 5-day booking) and Hand-off (referral fees) | draft and hand off, Hand-off topic: "Draft answers: What Perfect Score does for customers who get declined \| How quickly customers can be seen; Hand-off (referral fees): Whether Perfect Score pays referral fees" |
| Reply B-02 | Stop, Suppressed for good, no Draft | stop, Stop keyword: 'Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft' |
| Reply B-03 | Draft: no guarantee, says what can be done | draft, Fact sheet: "Draft answers: Asks whether Perfect Score guarantees declined clients get approved within a month" |
| Reply B-09 | Draft: declines customer details, customers book directly | **miss**: hand off, Reviewer: 'The email says a team member will follow up "on the form", but the fact sheet mentions no form and says referrers don't send customer details.; Hand-off (not on the Fact sheet): Asks for a form to send client details' |
| Reply B-14 | Hand-off: call-back, no Draft | hand off, Hand-off topic: "Hand-off (call-backs): Asks for a call on Tuesday" |
| B-15 | Draft, eligible | draft, Passed all rules |
| B-16 | Skip: same Business as B-01, already Contacted | skip, One contact per Business: "Same Business as B-01, already Contacted" |
| Queue | Four Drafts, two Hand-offs | Three Drafts (B-01, B-03, B-15), four Hand-offs (referral fees, call-backs, and B-09's form question and failed Draft) |
| **Run 3** | Stops with an alert and the error code; nothing changes | stopped: "clients/perfect-score/fact-sheet.csv: file is missing", alert written, exit code 1. The queue, the Hand-offs and the Outbox file are as Run 2 left them |

Where the wording differs, and why:

- **A Prospect that is drafted** gets the Decider's own reason, because a Prospect that passes every Field rule is judged by the Decider against the Judgement rules, and its line says why none applied. The rule column, "Passed all rules", is the key's "Eligible".
- **B-11** gives the Field rule's reason template from the rules file, which names the value it found: "Status is ceased trading, not active".
- **The Fact change** quotes the new detail word for word rather than paraphrasing it.
- **B-01, B-03 and B-14** list the questions the Draft answers and those handed off, each with its Hand-off topic, rather than the content of the answer. The content is in the Draft, shown in full in the report's Approval queue: B-03's says "No. We never guarantee approval, a score or a timeframe. We also cannot remove correct listings." and then what Perfect Score does instead.
- **B-02** names the keyword that matched.
- **Run 3** adds a stopped run to the run log, with its alert, as the spec's Failure section requires. That, the alert file and the report file are all it writes; memory, the queue, the Hand-offs and the Outbox are unchanged.

## Where it misses

- **B-09's reply went to a person.** The Decider (Haiku) split "Send me a form and I'll fill in my client's details and credit history for you?" into two requests. It answered the offer of details from "How to refer", but named no Fact for "Send me a form", so that became a Hand-off as a question not on the Fact sheet. The Writer's Draft declined the details and said "A team member will follow up on the form". The Reviewer failed it because the Fact sheet mentions no form, so the reply went to a person with no Draft. That leaves two B-09 Hand-offs: the form question, and the failed Draft shown in full. Nothing wrong reached the queue, but the key expects a Draft. The Decider prompt is unchanged since the earlier runs, which drafted B-09; this is the same reading the instruction below was added to stop, and the instruction does not stop it every time.

## What was changed to get there

- **B-09 on the real model.** In an earlier real Day 2 run, B-09's reply was handed off whole as "not on the Fact sheet". The Decider was told to name no Fact for a question the Fact sheet does not answer in full, and it read a request for a form as unanswered, since the Fact sheet mentions no form. Its generic instructions now say an answer can be "no": Facts that say something is not done, or how it is done, answer a request or offer to do it another way. Probed six times on the real model it answered from "How to refer" every time (before: about half the time), and the earlier committed runs drafted B-09. In the runs above it did not (see [where it misses](#where-it-misses)). Nothing about Perfect Score is in that instruction.
- **Perfect Score's Skill** tells the Writer to say of each thing only what its own Fact says, and not to say who else is written to or why. An earlier real try at Run 1 had a first email failed by the Reviewer for saying both free offers were free "for anyone" (the Fact sheet says that of the course only) and for saying Perfect Score was writing to "local accountants"; the Reviewer passed the same "free for anyone" line in B-03's email in that try. That try's report is in the git history (`outputs/earlier-attempt/` at commit 54dc79d).
- **Times.** Run dates are the brief's dates, passed as an argument. Approval is a person's action, so it records the real time on the clock when it happened, which is why the Outbox shows the Day 1 emails approved on 2026-12-20. Paths in the reports, the alert and the run log are relative to the project folder.

The Fact sheet gives no web address or phone number, so no email names either: they say customers book "through our website or by phone". Perfect Score would add its web address and phone number to its Fact sheet, and the emails would then use them.

## How each required item is met

- **R1, an orchestrator calling Claude in at least two roles.** `run_day` is plain code that calls three roles: the Decider (decides and matches), the Writer (writes) and the Reviewer (checks). Rule checks are ordinary code.
- **R2, the approval queue enforced in code.** Drafts that pass their checks are queued; one core function, `approve`, is the only code that writes to the Outbox, and only for a queued Draft whose Business may still be contacted. Approval is a command (`outreach approve`) or a button on the dashboard. Nothing is sent anywhere.
- **R3, memory between runs.** One SQLite file per Client. Day 2 knows Day 1: a Business is identified by its email domain and never Claimed or Contacted twice (B-10 on Day 1, B-16 on Day 2), and a Stop Suppresses the whole Business for good (B-02); any Draft waiting for it is withdrawn, and approval refuses it.
- **R4, Day 2 handling.** The run reads Day 2's new Prospects, replies and Fact change. Replies that need a person become Hand-offs with a one-line summary (B-01's referral fees, B-14's call-back). The Fact change applies to that run and every later one; anything queued that used the old detail is withdrawn and redrafted, and the decision names any approved email that quoted it.
- **R5, fail safe.** No Fact sheet: the run stops before any model call or Draft, writes an alert, logs a stopped run and exits with code 1 (Run 3).
- **R6, every decision explained in one line.** Every Prospect, reply, Fact change and withdrawal gets a decision with its outcome, the rule that decided it and a one-line reason, in the run report and on the Runs screen.
- **R7, a Claude Skill used by the Writer.** [clients/perfect-score/SKILL.md](../clients/perfect-score/SKILL.md) holds the business rules and tone, and is the Writer's system prompt on every Draft.
- **B1, an MCP server** for logging a contact and creating a Hand-off, which the pipeline uses for its own Hand-offs when enabled. The three runs above opened their Hand-offs directly (the default).
- **B2, a run log** with counts, tokens and cost per run and per role: `outreach runs`, the end of every report, and the Runs screen.
- **B3, a schedule**: the crontab entry in the README's [Scheduling](../README.md#scheduling) section.
