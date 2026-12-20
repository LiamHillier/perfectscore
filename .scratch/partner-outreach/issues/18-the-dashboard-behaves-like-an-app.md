# 18: The dashboard behaves like an app

Read first: the spec (`.scratch/partner-outreach/spec.md`, the section "Dashboard") and `docs/reference/dashboard-design.md`.

**What to build:** The dashboard fills the browser window like an app. The page itself never scrolls; only the parts that hold long content scroll, each on its own.

**Blocked by:** 12, 16, 17

**Status:** resolved

- [x] The shell (sidebar and top bar) fills the window's height and stays in place; the page never shows a vertical scrollbar, at any window height
- [x] Threads: the list of Businesses, the Thread picked and the panel beside it each scroll on their own; the filters above the list stay in view while it scrolls
- [x] Picking another Thread shows it from its top, without moving the list
- [x] Setup: its content scrolls inside its own area under the top bar
- [x] The sidebar scrolls on its own only if its content is taller than the window
- [x] Nothing is cut off: every part can still be reached by scrolling its own area, at small and large window sizes
- [x] Every screen added later (Runs, in ticket 13) follows the same rule
- [x] Every action that cannot be undone asks for confirmation first, in one confirmation dialog in the design's style: Approve, Approve all, Reject (and, from ticket 13, "Close without an email"). The dialog says what will happen in plain words, naming the Business or the number of Drafts (for example "Approve all 3 waiting Drafts? Each is written to the Outbox file and its Business becomes Contacted. Nothing is sent."). Enter confirms and Esc cancels; the A and R keys open the same dialog
- [x] Actions that leave a Draft waiting for review (saving an edit, drafting from Guidance) do not ask
- [x] A refusal from the API after confirming still shows its reason beside the buttons, as before
- [x] The smoke tests still pass; the layout is checked in a browser at a small and a large window size
- [x] The built files are rebuilt and committed

## Comments

**2026-12-20, from Liam on seeing the dashboard.** "The whole thing has vertical scroll; only the components that need it should have vertical scroll. It should behave like an app."

**2026-12-20, confirmations.** Liam approved all by accident on a demo copy and asked for confirmation dialogs. Decision taken without asking, to be overruled if wrong: one rule, every action that cannot be undone asks first; actions that leave a Draft waiting for review do not.

Resolved on the `partner-outreach` integration branch: merged in `c5f3447`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
