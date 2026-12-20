# Design rulings: for Liam to confirm or overrule

The dashboard design ([dashboard-design.md](dashboard-design.md)) and the spec disagreed in eighteen places. Each was settled by one rule: the spec sets behaviour, the design sets look. The dashboard composes its text from stored fields; nothing is stored only for display. Every ruling below is provisional until Liam confirms or overrules it.

Each entry gives the disagreement, then the ruling.

1. **Outbox rows.**
   Disagreement: the spec puts recipient, subject and time on an Outbox row; the design shows Prospect id, Business name, kind and approval time, with no recipient or subject.
   Ruling: the design's layout, carrying the spec's fields: Business name with Prospect id, recipient, subject, kind (first email, reply or follow-up) and time approved, in the order approved.

2. **Lines beside a Draft.**
   Disagreement: the spec gives three lines (why drafted, checked against, written from); the design adds a fourth (the Reviewer's verdict) and a "Now" line under the Hand-off.
   Ruling: exactly three lines, with the Reviewer's verdict part of "checked against"; no "Now" line, except the "what will happen" line above a Hand-off's actions.

3. **Failed Draft.**
   Disagreement: the spec never folds a failed check into the three lines; the design's "Checked" line says which check failed.
   Ruling: a failed Draft is shown in full with its own failure block (which check, and why), marked not approvable, with its Hand-off beneath; the three lines are not used for it.

4. **Top bar.**
   Disagreement: the spec shows the latest run's date and status; one design board shows "Latest run stopped" with no date.
   Ruling: always the latest run's date and status, a stopped run included ("Run of 22 Dec 2026 stopped").

5. **Resolved Hand-off.**
   Disagreement: the spec shows a resolved Hand-off with its note; the design shows its summary and "Resolved", not the note.
   Ruling: its summary, and the note it was closed with (or the Guidance, when approving a Draft resolved it).

6. **Empty box.**
   Disagreement: the spec needs text in the box for both Hand-off actions; the design's prototype closes a Hand-off with an empty box.
   Ruling: both actions stay disabled until the box has text.

7. **Action label.**
   Disagreement: the spec says "Rewrite the Draft with this" only while a Draft waits; the prototype keeps it after that Draft is approved or rejected.
   Ruling: the label follows the Thread's current state: "Rewrite the Draft with this" while a Draft waits, "Draft again from this" under a failed Draft, "Draft the first email from this" on a Prospect's Hand-off, otherwise "Draft a reply from this".

8. **Runs: "What it did" and the note under the cost table.**
   Disagreement: the design shows per-role sentences and per-run notes built from breakdowns the spec does not store.
   Ruling: compose them from the stored calls, tokens and cost per role and the run's counts by outcome; leave out any sentence those cannot give.

9. **Stop detail.**
   Disagreement: the design names the matched keyword and how the Stop was caught; the spec stores no keyword.
   Ruling: show the Stop decision's one-line reason, which names the matched keyword for a keyword Stop; its rule ("Stop keyword" or "Stop (Decider)") says how it was caught.

10. **Question counts.**
    Disagreement: the design counts covered and uncovered questions per reply; the spec's memory does not name them.
    Ruling: each reply Draft stores the questions it answers and each Hand-off its uncovered question; the counts come from those.

11. **Rule labels for Guarantees and other outcomes.**
    Disagreement: the design labels every decision's rule; the spec names only Field rules.
    Ruling: every decision stores a rule name: a Field rule's name from the rules file, or a fixed generic name defined once in code ("Do-not-contact list", "One contact per Business", "Suppressed", "Stop keyword", "Model error" and so on); nothing Client-specific.

12. **Cost outside runs.**
    Disagreement: the spec has `runs` print the cost of drafting from Guidance outside runs on its own line; the Runs screen design has no place for it.
    Ruling: the Runs screen shows one line under the run list with those calls, tokens and cost, the same total `runs` prints.

13. **Setup's Field column.**
    Disagreement: the design shows the brief's column headings; whether the column shows the field name or the Client's heading is unstated.
    Ruling: the field name the rules use; the column mapping stays in the rules file.

14. **Changed Fact.**
    Disagreement: the design shortens the new and earlier details; the brief's change row cannot be shortened mechanically.
    Ruling: show the change date and the earlier detail word for word ("Was: Free reviews are currently booked within 2 business days."), from the stored Facts in force.

15. **Skill on Setup.**
    Disagreement: the spec shows the Skill's body as written; the design shows a structured, folded preview.
    Ruling: the body as written, folded, with "Show the whole file" one click away.

16. **Alert banner.**
    Disagreement: the spec shows a stopped run's alert and its file's path; the design shows a banner for the latest run only.
    Ruling: the banner is shown for whichever stopped run is picked.

17. **Status colours.**
    Disagreement: the spec makes a stopped run an error and deferred items a warning; the design colours both amber.
    Ruling: stopped uses the design's danger red; deferred stays amber.

18. **Time zone.**
    Disagreement: reply times are in the brief's +10:00, approval times come from the real clock, and the spec does not say which zone the dashboard shows.
    Ruling: times are shown in the browser's own time zone, in the design's date format.
