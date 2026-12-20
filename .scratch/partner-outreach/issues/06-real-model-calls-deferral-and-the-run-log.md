# 06: Real model calls, deferral and the run log

Read first: the spec (`.scratch/partner-outreach/spec.md`), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `docs/reference/brief.md` for the data.

**What to build:** The pipeline runs against the real Anthropic API. One failed or invalid model response defers that item only, and a re-run picks it up. Every run records counts, tokens per role and cost, and `runs` lists them.

**Blocked by:** 03

**Status:** resolved

- [x] A real implementation of the model interface uses the Anthropic Python SDK with structured output validated by pydantic; check the current SDK documentation before writing the call
- [x] The API key and the model ID for each role come only from the environment file, with no defaults in code; an example file documents them (Decider `claude-haiku-5-5`; Writer and Reviewer `claude-sonnet-5-5`)
- [x] The SDK is imported in one place only
- [x] An API error, or output that fails validation, gives that item no Draft and a decision "deferred: model error"; the rest of the run continues
- [x] A run with deferred items finishes with a warning status and its own exit code
- [x] A deferred item is not marked processed; running the same date again processes only deferred items
- [x] Each run records: the Prospects and replies read, counts by outcome, calls and tokens in and out per role with the model used, cost per role and in total, and status (completed, completed with deferred items, stopped); the dashboard's Runs screen shows all of these (ticket 13)
- [x] `runs` lists past runs with those figures, and the run report ends with them
- [x] A small set of live-model checks, marked so the default test run skips them, replays Day 1 against the real model and asserts outcomes only, not wording
- [x] A real Day 1 run queues six Drafts that pass the checks from ticket 04 if it has landed

## Comments

Resolved on the `partner-outreach` integration branch: merged in `cdfd479`; the code-review fixes merged in `586582f`. `uv run scripts/check.py` passes at that commit.
