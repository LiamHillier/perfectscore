# 17: Editing a waiting Draft

Read first: the spec (`.scratch/partner-outreach/spec.md`, the section "Editing a Draft"), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

Design: the Threads board in the linked design (`docs/reference/dashboard-design.md`) has no Edit action. Draw it in the design's style, beside Approve and Reject.

**What to build:** A person can change a waiting Draft's text by hand before approving it. The edit is saved only if it passes the same code checks as any Draft; the Writer's original is kept, and the Draft is shown as edited by a person. This adds a core function, an `edit` command, an API endpoint, and an Edit action under a waiting Draft on the Threads screen.

**Blocked by:** 04, 05, 12

**Status:** resolved

- [x] One core function edits a Draft: it takes the Draft, the new body and the time; the command line and the API read the clock and pass it in
- [x] Only a queued Draft can be edited; editing an approved, rejected, withdrawn or failed Draft is refused with a reason, and so is a Draft whose Business is Suppressed
- [x] Only the body is edited: code keeps the subject and appends the exact unsubscribe line, so neither can be edited away
- [x] Every code check from ticket 04 runs on the edited text; a failed check refuses the edit with the check and its reason, and the Draft stays as it was
- [x] The Reviewer is not re-run; the Draft keeps its Reviewer verdict, shown as applying to the Writer's version
- [x] The Writer's original text, the edited text and the time of the edit are stored on the Draft; editing again replaces the edited text and keeps the original
- [x] The Facts used and any Guidance stay recorded as the Writer's
- [x] Approving an edited Draft writes the edited text to the Thread and the Outbox
- [x] An edited Draft that is replaced (a Fact change, a new reply on its Thread, or Guidance on its Thread's Hand-off) is withdrawn like any other; the new Draft is the Writer's, and the withdrawal reason says the edits were not carried over
- [x] `edit <client> <draft>` takes the new body from a file or standard input; `queue` and `thread` show that a Draft was edited by a person
- [x] API: an edit endpoint over the core function; a refusal returns its reason
- [x] Threads screen: Edit sits beside Approve and Reject under a waiting Draft and opens the body in a text box with Save and Cancel; the subject and unsubscribe line are shown but cannot be edited; a refused edit shows its reason beside the buttons in the design's style; after saving, the "written from" line says the Draft was edited by a person, and the "checked against" line says the code checks passed on the edit and the Reviewer passed the Writer's version
- [x] Tests: an edit that passes is saved, and approving it writes the edited text to the Outbox; an edit that adds promise wording, removes the Client's name or asks for customer details is refused and the Draft is unchanged; editing a Draft that is not queued is refused; an API test through FastAPI's test client; the screen's smoke test covers editing
- [x] The built files are rebuilt and committed
- [x] The README says how editing keeps to the brief: the person who changed the words approves them, code still enforces the Guarantees and the fixed checks, and the Draft shows which version came from the Writer

## Comments

**2026-12-20, editing a Draft.** Liam noted the design has no way to edit a drafted reply and asked for one. Three ways were offered: edit the text directly; edit directly and re-run the Reviewer; or ask the Writer to change it through Guidance. He chose editing the text directly, with the code checks re-run and the Reviewer not re-run. The spec's out-of-scope line on hand-written emails was narrowed to match. Decisions taken without asking, to be overruled if wrong: any queued Draft can be edited (first emails as well as replies); a failed Draft is still fixed through its Hand-off with Guidance, not by editing; edits are not carried over when a Draft is replaced.

Resolved on the `partner-outreach` integration branch: merged in `98545d8`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
