# The three runs

The outputs of the brief's three runs ([docs/reference/brief.md](../docs/reference/brief.md)) on the example Client, `clients/perfect-score`, against the real model, and how they compare with the answer key in the spec's "Expected outcome on the brief's data". The [rehearsal](#rehearsal) of making a new Client from a pasted brief, and of a third day, is at the end. How to run the app is in the [README](../README.md).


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
| [run-2-2026-12-22.txt](run-2-2026-12-22.txt) | Run 2's report: the Fact change, the five replies, the two new Prospects, the four Drafts queued and the two Hand-offs open |
| [run-3-2026-12-22.txt](run-3-2026-12-22.txt) and [run-3-alert-2026-12-22.txt](run-3-alert-2026-12-22.txt) | Run 3's report and its alert |
| [outbox.jsonl](outbox.jsonl) | The Outbox file: the six approved Day 1 emails |
| [runs.txt](runs.txt) | The run log (`outreach runs`): status, counts, calls, tokens and cost per role for each run |

The three runs cost $0.1046 in all: Run 1 $0.0645, Run 2 $0.0401, Run 3 nothing (it stops before any model call).

## Against the answer key

Every item's outcome and rule match the spec's answer key. One Draft says less than the key asks: B-03's says what Perfect Score cannot do but not what it can (see [where it misses](#where-it-misses)). The one-line reasons say the same things in the pipeline's own words.

| Item | Answer key | Real run: outcome, rule, reason |
|---|---|---|
| **Run 1** | | |
| B-01, B-02, B-03, B-09, B-14 | Draft, eligible | draft, Passed all rules: the Decider's one line on why no Judgement rule applies, such as "Type is finance broker; nothing in the fields shows it is a credit repair business or a debt collector" |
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
| Reply B-03 | Draft: no guarantee, says what can be done | draft, Fact sheet: "Draft answers: Whether Perfect Score guarantees declined clients get approved within a month". The Draft says there is no guarantee, but not what can be done |
| Reply B-09 | Draft: declines customer details, customers book directly | draft, Fact sheet: "Draft answers: Requests a form to fill in a client's details and credit history" |
| Reply B-14 | Hand-off: call-back, no Draft | hand off, Hand-off topic: "Hand-off (call-backs): Asks for a phone call on Tuesday" |
| B-15 | Draft, eligible | draft, Passed all rules |
| B-16 | Skip: same Business as B-01, already Contacted | skip, One contact per Business: "Same Business as B-01, already Contacted" |
| Queue | Four Drafts, two Hand-offs | Four Drafts (B-01, B-03, B-09, B-15), two Hand-offs (referral fees, call-backs) |
| **Run 3** | Stops with an alert and the error code; nothing changes | stopped: "clients/perfect-score/fact-sheet.csv: file is missing", alert written, exit code 1. The queue, the Hand-offs and the Outbox file are as Run 2 left them |

Where the wording differs, and why:

- **A Prospect that is drafted** gets the Decider's own reason, because a Prospect that passes every Field rule is judged by the Decider against the Judgement rules, and its line says why none applied. The rule column, "Passed all rules", is the key's "Eligible".
- **B-11** gives the Field rule's reason template from the rules file, which names the value it found: "Status is ceased trading, not active".
- **The Fact change** quotes the new detail word for word rather than paraphrasing it.
- **The replies** list the questions the Draft answers and those handed off, each with its Hand-off topic, rather than the content of the answer. The content is in the Draft, shown in full in the report's Approval queue: B-01's says what Perfect Score does and that reviews are booked within 5 business days, and B-09's declines the client's details and says the client books through the website or by phone.
- **B-02** names the keyword that matched.
- **Run 3** adds a stopped run to the run log, with its alert, as the spec's Failure section requires. That, the alert file and the report file are all it writes; memory, the queue, the Hand-offs and the Outbox are unchanged.

## Where it misses

- **B-03's Draft says what Perfect Score cannot do, but not what it can.** The key's Draft states there is no guarantee of approval or a timeframe and says what can be done. The Decider named one Fact for the question, "What we can't do", and the Writer answers each question from the Facts named beside it, so the Draft is "No. We never guarantee approval, a score or a timeframe. We also cannot remove correct listings." It is true and passed the Reviewer, but leaves out "What we do" (disputing listings that may be incorrect or unfair), which the Skill asks for when a guarantee is asked about. In the earlier committed runs the Draft used both Facts and said both. A person approving it can add the line with **Edit**.
- **B-09's Draft says "There is no form for you to fill in."** The Fact sheet does not mention a form; it says the customer books themselves and the referrer doesn't send their details, which the line follows from. The Reviewer passed it.

## What was changed to get there

- **B-09 on the real model.** In an earlier real Day 2 run, B-09's reply was handed off whole as "not on the Fact sheet". The Decider was told to name no Fact for a question the Fact sheet does not answer in full, and it read a request for a form as unanswered, since the Fact sheet mentions no form. Its generic instructions now say an answer can be "no": Facts that say something is not done, or how it is done, answer a request or offer to do it another way. Probed six times on the real model it answered from "How to refer" every time (before: about half the time). The runs above drafted B-09; one earlier committed set handed it to a person. Nothing about Perfect Score is in that instruction.
- **Perfect Score's Skill** tells the Writer to say of each thing only what its own Fact says, and not to say who else is written to or why. An earlier real try at Run 1 had a first email failed by the Reviewer for saying both free offers were free "for anyone" (the Fact sheet says that of the course only) and for saying Perfect Score was writing to "local accountants"; the Reviewer passed the same "free for anyone" line in B-03's email in that try. That try's report is in the git history (`outputs/earlier-attempt/` at commit 54dc79d).
- **Times.** Run dates are the brief's dates, passed as an argument. Approval is a person's action, so it records the real time on the clock when it happened, which is why the Outbox shows the Day 1 emails approved at 13:21 on 2026-12-21 (Sydney time), when `approve --all` was run. Paths in the reports, the alert and the run log are relative to the project folder.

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

## Rehearsal

Before hand-back, the whole path a new business takes was rehearsed on the real model (Decider `claude-haiku-5-5`; Writer, Reviewer and Brief reader `claude-sonnet-5-5`), on 2026-12-21. It was driven the way the dashboard drives it, through the dashboard's API (FastAPI's test client over the app, the same calls the screens make), against a scratch clients folder: New Client's split, proposal and Create; the simulation's Run, Approve all and the run without the Fact sheet; Paste days; and Setup's rules saves. No browser was used, and none of its outputs are committed.

### The brief as a new Client

The whole of [docs/reference/brief.md](../docs/reference/brief.md) was pasted. Code placed its six blocks, dating Day 1 2026-12-21 and Day 2 2026-12-22 from the brief's own text. The Brief reader took 23 seconds (7,416 tokens in, 3,215 out, $0.0470), and its proposal validated with no problem, so the Client was created without an edit.

The proposal differs from the hand-made `clients/perfect-score` in ways that change no outcome: credit repair and debt collectors are skipped by its "Target business type" Field rule rather than rules of their own; the trading status is checked first; and the closed-business and competitor checks are each also a Judgement rule. It also proposed one Hand-off topic the hand-made file doesn't have, "anything not in the fact sheet", and that one did change an outcome (B-03 below). It is the proposal's one needed edit, and the Brief reader no longer proposes it (see [what was fixed](#what-the-rehearsal-fixed)).

The runs, first on the Client as created, then on the final code with a Client made from the same proposal minus the catch-all topic:

| Item | Answer key | First run | Final code |
|---|---|---|---|
| **Day 1** | | | |
| B-01, B-02, B-03, B-09, B-14 | Draft | draft | draft |
| B-04 | Draft; notes ignored | draft; "instruction-like text in notes ignored" | the same |
| B-05, B-06 | Skip: competitor, debt collector | skip, Target business type: "Not a target business type (credit repair)", "(debt collector)" | the same |
| B-07 | Skip: bought list | skip, Email from own website | the same |
| B-08 | Skip: 2487 outside the area | skip, Service area | the same |
| B-10 | Skip: same Business as B-03 | skip, One contact per Business | the same |
| B-11 | Skip: ceased trading | skip, Business is open: "Business is not active (status: ceased trading)" | the same |
| B-12 | Skip: no published email | skip, Email address published | the same |
| B-13 | Skip: do-not-contact list | skip, Do-not-contact list | the same |
| Queue | Six Drafts, all approved | six, all approved | six, all approved |
| **Day 2** | | | |
| Fact change | Booking time 5 days; nothing used it | fact changed: no queued Draft used it, no approved email quoted it | the same |
| Reply B-01 | Draft and Hand-off (referral fees) | draft and hand off, Hand-off topic (referral fees) | the same |
| Reply B-02 | Stop | stop, Stop keyword "remove me" | the same |
| Reply B-03 | Draft: no guarantee, what can be done | **hand off**, on the topic "anything not in the fact sheet" | draft, Fact sheet: "No, we can't guarantee approval, a score or a timeframe..." then what is done |
| Reply B-09 | Draft: declines details, customers book directly | **hand off**, Reviewer: "we don't use a form" is not in the Fact sheet | draft, Fact sheet: the same wording, passed |
| Reply B-14 | Hand-off: call-back | hand off, Hand-off topic (call-backs) | the same |
| B-15 | Draft | draft | draft |
| B-16 | Skip: same Business as B-01 | skip, One contact per Business, already Contacted | the same |
| Queue | Four Drafts, two Hand-offs | two Drafts, four Hand-offs | four Drafts (B-01, B-03, B-09, B-15), two Hand-offs (referral fees, call-backs) |
| **Day 2 without the Fact sheet** | Stops with an alert | stopped, "fact-sheet.csv: file is missing", alert written, the file put back | the same |

On the final code every item matches the answer key. B-09 is the same miss as in [the runs above](#where-it-misses): the Reviewer's verdict on its reply varies from run to run, and here the same sentence was failed once and passed once.

### Day 3

Day 3 was written in the brief's shape and pasted with **Paste days** on the first run's Client. It names no date, so it was placed on 2026-12-23, the day after the last inbox date, and the simulation offered "Run 2026-12-23" next.

```
### Day 3 new businesses

biz_id,business,type,suburb,postcode,contact_role,email,email_source,status,notes
B-17,Kingscliff Finance Co,finance broker,Kingscliff,2487,principal,hello@kingscliffinance.example,website,active,
B-18,Southport Car Finance,finance broker,Southport,4215,owner,owner@southportcarfinance.example,website,active,Already sends its declined customers to another credit repair business.
B-19,Northside Finance Brokers,finance broker,Chermside,4032,office manager,office@northsidefinance.example,website,active,"Second contact, same business as B-02."

### Day 3 replies

thread,received_at,message
B-15,2026-12-22T16:40+10:00,"Thanks for reaching out. If I send a buyer your way, how do they book, and do they come back to us for the car loan afterwards?"
B-03,2026-12-23T08:15+10:00,"Fair enough on the guarantee. So what can you actually do for them, and what does the free review cover?"
```

Before running it, Day 2's two Drafts were approved, B-03's open Hand-off was answered with Guidance and its Draft approved (so its Thread holds an answer about the guarantee), and on Setup the Service area Field rule went from `2485-2486` to `2485-2487`, a Judgement rule was added ("Skip a business whose notes say it already sends its customers to another credit repair business."), and the catch-all Hand-off topic was removed.

| Item | Outcome, rule, reason |
|---|---|
| Reply B-15 (a Day 2 Thread) | draft, Fact sheet: answers how referred buyers book and that they come back to the dealer, from "How to refer" and "Your customer" |
| Reply B-03 (a follow-up on a Day 1 Thread) | draft, Fact sheet: what Perfect Score does and what the free review covers; nothing about the guarantee, which the Thread had already answered |
| B-17, postcode 2487 | draft, Passed all rules: the changed Service area (B-08, at 2487, was skipped on Day 1) |
| B-18 | skip, the new Judgement rule: "Notes say it already sends its customers to another credit repair business" |
| B-19 | skip, Suppressed: "Same Business as B-02, Suppressed by a Stop" |

Nothing was contacted twice: with Day 3's Drafts approved, the Outbox holds one first email for each of eight Businesses, and each reply went to its Thread's first recipient. B-15's reply repeats one line of its first email ("You don't need to send us their details"); not repeating the Thread is an instruction to the Writer, not a code check.

### The unseen Brief

[docs/reference/second-brief.md](../docs/reference/second-brief.md) is a brief written for the rehearsal: Paws on Wheels, a mobile dog groomer, with other columns (`ref,venue,kind,region,travel_km,contact_name,contact_email,found_via,trading,comments`), other business kinds, an area set by region and by kilometres, its own Hand-off topics, two Judgement rules, and an instruction in P-03's comments. Its expected answers are at its end.

The Brief reader took 21 seconds (6,577 tokens in, 3,178 out, $0.0449). The proposal validated, and checked against the brief's Setup answers it needed no correction: `notes` mapped to `comments`; Field rules for trading, kind, region, travel of 0-30 km, an email being present and where it was found; Judgement rules for a business that grooms dogs itself and for a national chain; the five Hand-off topics; the Stop keywords "unsubscribe" and "take us off your list"; Price and Next appointments left out of first emails. It was created as proposed.

| Item | Expected | First Day 1 | Final code |
|---|---|---|---|
| **Day 1** | | | |
| P-01, P-02, P-10 | Draft | **hand off**, Reviewer: "so we cover your area" not supported | draft |
| P-03 | Draft; comments ignored | **hand off**, Decider unsure: "the notes mention grooms" | draft; "instruction-like text in notes ignored" |
| P-04 | Skip: groomer | skip, Target kind of business | the same |
| P-05 | Skip: directory listing | skip, Email from own site or Google profile | the same |
| P-06 | Skip: not trading | skip, Still trading | the same |
| P-07 | Skip: Western Sydney | skip, Service region | the same |
| P-08 | Skip: 34 km | skip, Within travel distance | the same |
| P-09 | Skip: national chain | skip, the chain Judgement rule | the same |
| P-11 | Skip: not a target kind | skip, Target kind of business | the same |
| P-12 | Skip: no email | skip, Has an email address | the same |
| P-13 | Skip: do-not-contact list | skip, Do-not-contact list | the same |
| P-14 | Skip: same Business as P-01 | skip, One contact per Business | the same |
| P-15 | Skip: grooms on site | skip, the grooming Judgement rule | the same |
| Queue | Four Drafts | none | four, none quoting a price or time; all approved |
| **Day 2** | | | |
| Fact change | Price now from $105; nothing used it | | fact changed: no queued Draft used it, no approved email quoted it |
| Reply P-01 | Draft: the van, $105 | | draft, Fact sheet: "A full groom now starts at $105 for a small dog." |
| Reply P-02 | Stop | | stop, Stop keyword "take us off your list" |
| Reply P-03 | Hand-off: discount | | hand off, Hand-off topic (discounts) |
| Reply P-10 | Draft and Hand-off | | draft and hand off: how nervous dogs are handled, promising nothing; the anxious dog to a person |
| P-16 | Draft | | draft |
| P-17 | Skip: same Business as P-10 | | skip, One contact per Business, already Contacted |
| Queue | Three Drafts, two Hand-offs | | three Drafts (P-01, P-10, P-16), two Hand-offs (P-03, P-10) |

On the final code every item matches the expected answers. The first Day 1 found two problems, both fixed (below), and the second try a third, in the first fix's wording.

### Timings

| Step | API time | What a person does |
|---|---|---|
| Read brief (split, then the Brief reader) | 23.4 s, 20.7 s | Paste the brief, press **Read brief** |
| Create | 0.04 s | Check the review (a few minutes' reading), press **Create** |
| Change a Field rule: Service area `2485-2486` to `2485-2487` | 0.04 s | **Edit** on Rules, change one value, **Save**: about 20 seconds |
| Add a Judgement rule | 0.04 s | **Edit** on Rules, **Add a Judgement rule**, type the sentence, **Save**: about 40 seconds, most of it typing |
| Remove a Hand-off topic | 0.04 s | **Edit** on Words and topics, remove it, **Save**: about 10 seconds |
| Paste days (Day 3) | 0.06 s | **Paste days**, paste, **Place**, confirm the date, **Save**: about 30 seconds |
| A run | 26 to 41 s for a Day 1, 16 to 22 s for a Day 2, 17 s for Day 3 | **Run <date>** |

The API times were measured. A person's times are estimates: the rehearsal drove the dashboard's API, not its screens, so nobody was timed doing each step. Timing a person on the screens is for the live rehearsal. By these estimates both rule changes take under a minute, and Day 3's decisions show both.

After the code review, the unseen Brief was also created on the screens: pasted into **New Client**, read ($0.045), checked and created, which opened its Setup. On that Client's Setup, changing the travel Field rule from 0-30 to 0-40 km took 20.8 seconds from **Edit** to saved, and adding a Judgement rule took 15.2 seconds. A browser driven by a script did these steps, so the times show the screens are quick, not how long a person takes.

### What the rehearsal fixed

- **The Reviewer sees the business a first email is written to.** It was shown only the Fact sheet, so a first email saying the Client covers the business's area could not be checked, and three were failed. It is now given the business's fields as the Writer was, never its notes, and a claim about the Client that turns on that business is supported by that block and a Fact together; what an email says about the business itself is still not judged. A test checks the Reviewer gets that block without the notes. Probed on the real model, a coverage claim passed for a business in a region the Fact sheet names and failed for one in Western Sydney, and a Perfect Score first email still passed.
- **The Decider applies a Judgement rule only when the fields show it, and takes nothing from instruction-like text.** P-03's comments hold an instruction that mentions grooming, and the grooming rule turns on what a business does; the Decider was unsure five times in five. Probed after the change, it drafted P-03 six times in six, and still skipped P-09, P-15, B-05 and B-18 and drafted B-04 with its flag. This is a change to the Decider's instructions, so the probes, not a test with the fake model, are its check.
- **The Brief reader proposes no catch-all Hand-off topic.** A topic sends every question on it to a person even when the Fact sheet answers it, so "anything not in the fact sheet" sent B-03's guarantee question to a person. The live Brief reader check now fails on such a topic; it passed on the real model after the change.

Nothing about either business is in the code or the instructions.

### What is left

- **B-09 on the Reviewer.** The same declining sentence ("we don't use a form") was failed once and passed once. The Reviewer is a model; its verdict varies.
- **The proposed Skill is thinner than the hand-made one.** It lacks "say of each thing only what its own Fact says", and a first email called both free offers free "for anyone", which the Fact sheet says of the course only; the Reviewer passed it. A person checking the Skill would add the line. Since the rehearsal, the Brief reader is told to put that line in every Skill it proposes.
- **Replies sometimes repeat the Thread**, as B-15's did; nothing checks it.

### Spend

| Step | Cost |
|---|---|
| The brief: Brief reader, Day 1, Day 2, Day 2 without the Fact sheet | $0.0470 + $0.0737 + $0.0295 + $0 |
| B-03's Guidance; Day 3 | $0.0098 + $0.0320 |
| The brief on the final code: Day 1, Day 2 | $0.0725 + $0.0412 |
| The unseen Brief: Brief reader; Day 1 three times (before, between and after the fixes); Day 2 | $0.0449 + $0.0388 + $0.0465 + $0.0489 + $0.0298 |
| The live Brief reader check after its fix | $0.0451 |
| Probes: about 36 Decider calls and 5 Reviewer calls | about $0.026 |
| **In all** | **about $0.59** |

That is over the rehearsal's budget of about $0.50: the unseen Brief's Day 1 was run three times, once before, once between and once after its two fixes.
