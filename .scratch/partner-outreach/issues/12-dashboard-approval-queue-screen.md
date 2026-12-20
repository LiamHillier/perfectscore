# 12: Dashboard: Approval queue screen

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

Stack reference: the damis-eval dashboard (React on Vite, TanStack Router and Query, Tailwind, shadcn/ui, API types generated from the OpenAPI document). No React framework.

**What to build:** `serve` starts one Python process that serves both an API and the built dashboard. Its first screen is the Approval queue: each Draft with its recipient, text, the Facts it used and its check results, with approve and reject buttons that go through the same core function as the command line.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] `serve` starts FastAPI, which exposes the API and serves the dashboard's built files; no Node is needed at run time
- [ ] The dashboard's built files are committed, and one documented command rebuilds them
- [ ] API: list the queue, approve a Draft, reject a Draft, each for a named Client; they call the core's public interface and hold no logic of their own
- [ ] There is no endpoint that starts a run
- [ ] TypeScript API types are generated from the OpenAPI document, not hand-written
- [ ] All dashboard data goes through TanStack Query; no raw fetch calls in components
- [ ] The queue screen shows every queued Draft with recipient, Business, text, Facts used and check results
- [ ] Approve and reject update the screen, and an approved Draft appears in the Outbox file
- [ ] A refused approval (withdrawn Draft, Suppressed Business) shows its reason
- [ ] API tests through FastAPI's test client: the queue lists, approve writes the Outbox, approving a withdrawn Draft is refused
