# 18: The dashboard behaves like an app

Read first: the spec (`.scratch/partner-outreach/spec.md`, the section "Dashboard") and `docs/reference/dashboard-design.md`.

**What to build:** The dashboard fills the browser window like an app. The page itself never scrolls; only the parts that hold long content scroll, each on its own.

**Blocked by:** 12, 16, 17

**Status:** ready-for-agent

- [ ] The shell (sidebar and top bar) fills the window's height and stays in place; the page never shows a vertical scrollbar, at any window height
- [ ] Threads: the list of Businesses, the Thread picked and the panel beside it each scroll on their own; the filters above the list stay in view while it scrolls
- [ ] Picking another Thread shows it from its top, without moving the list
- [ ] Setup: its content scrolls inside its own area under the top bar
- [ ] The sidebar scrolls on its own only if its content is taller than the window
- [ ] Nothing is cut off: every part can still be reached by scrolling its own area, at small and large window sizes
- [ ] Every screen added later (Runs, in ticket 13) follows the same rule
- [ ] The smoke tests still pass; the layout is checked in a browser at a small and a large window size
- [ ] The built files are rebuilt and committed

## Comments

**2026-12-20, from Liam on seeing the dashboard.** "The whole thing has vertical scroll; only the components that need it should have vertical scroll. It should behave like an app."
