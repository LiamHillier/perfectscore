# Partner Outreach

Introducing a credit repair business to local businesses that meet people with credit problems, and carrying on the email conversation with each, with a person approving every email.

## Language

### Who is contacted

**Client**:
The business the outreach is run for, such as Perfect Score. Each Client has its own rules, Fact sheet and memory, and nothing is shared between Clients.
_Avoid_: Tenant, customer, the business

**Prospect**:
One row in an incoming list: a named contact at a business, with its id, type, postcode, email and email source. Its email cell must give exactly one address, and its id must be one that no earlier row of the list and no other Business's Thread has.
_Avoid_: Lead, contact, row

**Business**:
An organisation that could refer people, identified by its email domain. A domain and its subdomains are the same Business, such as `x.example` and `mail.x.example`. Several Prospects can belong to one Business; only one is ever contacted.
_Avoid_: Company, partner, account

**Thread**:
The whole email conversation with one Business, from the first email onward, named by the id of the Prospect first drafted for. A file naming a Thread names it ignoring case and surrounding space, and one id names one Business's Thread. A Thread has at most one Draft waiting at a time.
_Avoid_: Conversation, chain

**Claimed**:
A Business that has a Draft in the approval queue. A Claimed Business is never drafted for a second time.

**Contacted**:
A Business whose approved Draft has been written to the Outbox, or whose contact made outside the pipeline was logged (by another agent, through the MCP server). A Business is Contacted at most once outside its own Thread.
_Avoid_: Sent, emailed

**Stop**:
A Business's request not to be contacted, in any wording. A Stop is permanent, applies to the whole Business, and is never answered.
_Avoid_: Unsubscribe, opt-out, removal

**Suppressed**:
A Business that must never be contacted, because of a Stop or the do-not-contact list.

### Rules

**Field rule**:
A rule decided exactly from a Prospect's fields, such as its type or postcode.

**Judgement rule**:
A rule written as a plain sentence that the Decider applies, naming the rule and giving a one-line reason.

**Guarantee**:
A rule that holds for every Client and cannot be changed by a Client's rules: never contact a Business twice, a Stop is permanent, the do-not-contact list is honoured, nothing reaches the Outbox unapproved, and no Fact sheet means no Drafts.

### Approval

**Approval queue**:
The Drafts waiting for a person to approve or reject.

**Outbox**:
The record of approved Drafts. Nothing is sent from it; being written to it is what makes a Business Contacted.

### What is said

**Fact sheet**:
The only source of answers about the credit repair business. Anything it does not cover cannot be said in an email, unless a person supplies it as Guidance on a Hand-off.

**Fact**:
One named entry in the Fact sheet, such as the booking time.

**Facts in force**:
The Fact sheet as the pipeline works from it: the Fact sheet file with every dated Fact change up to the latest date run applied, so a missed earlier date run late never goes back to a detail a change replaced. A Draft holds only while every Fact it used is still in force with the detail it was written from.

**Draft**:
A proposed email in a Thread, awaiting a person's approval. It is a first email, a reply or a Follow-up, decided once when it enters its Thread. It records which Facts it used, any Guidance it was written from, and whether a person edited its text (keeping the Writer's original).
_Avoid_: Message, email (for something not yet approved)

**Follow-up**:
A Draft written when its Thread's latest message is the Client's own approved email, so it follows that email up instead of answering a new reply, as when a person answers a Hand-off after the reply Draft for the same reply was approved. It does not repeat what that email said.

**Hand-off**:
A reply, or part of a reply, passed to a person because the Fact sheet does not cover it, with a one-line summary. A person closes it with a note, or answers it with Guidance.
_Avoid_: Escalation, ticket

**Hand-off topic**:
A subject named in a Client's rules file, such as referral fees or call-backs, that is never answered from the Fact sheet: a question on one always becomes a Hand-off.

**Follow-up owed**:
An open Hand-off on a question from a reply that an approved email answered. That email told the Business a member of the team would follow up on it, so it still needs a person: a Follow-up drafted from Guidance on it, or closing it with a note when they were answered another way, such as by phone.
_Avoid_: Open (for a Hand-off whose reply has been answered)

**Guidance**:
What a person types on a Hand-off to tell the Writer what to say. It is the person's own answer, used for that one Draft only; it never becomes a Fact.
_Avoid_: Context, input, instructions, note (a note closes a Hand-off without an email)

### Who does the work

**Decider**:
The role that reads a Prospect or a reply and decides what happens to it, with a one-line reason.

**Writer**:
The role that writes a Draft from the Fact sheet, the Thread and the business rules, and from a person's Guidance when answering a Hand-off.

**Reviewer**:
The role that checks a Draft against the Fact sheet, and any Guidance it was written from, for claims neither supports. A Draft that fails goes to a person instead of the approval queue.

**Brief reader**:
The role that reads a Brief and proposes a new Client's rules, identity and Skill for a person to check before the Client is created. It never supplies the data: the Brief's CSV blocks are copied by code.

### Making a Client

**Brief**:
A business's description in the owner's brief shape: its business rules as prose, and its data as CSV blocks (business lists, Fact sheet, do-not-contact list, Fact changes, replies) under headings naming each day. Pasted whole to make a new Client, or in part to add later days.
_Avoid_: Config, onboarding document
