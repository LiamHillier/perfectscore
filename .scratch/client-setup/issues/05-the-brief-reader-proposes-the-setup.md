# 05: The Brief reader proposes the setup

Read first: the spec (`.scratch/client-setup/spec.md`, the section "The Brief reader"), `GLOSSARY.md`, `docs/adr/0001-three-kinds-of-rule.md`, and `src/outreach/roles.py` and `src/outreach/model.py` (how the other roles call the model).

Design: no design exists. On New Client's review, show that the parts were proposed by Claude, the cost, and any failure, in the design's style.

**What to build:** "Read brief" also asks the Brief reader, a fourth role, to propose the column mapping, every kind of rule, the identity and the Skill from the Brief. The proposal fills New Client's review forms; the person checks and edits it before Create, exactly as in issue 04.

**Blocked by:** 04

**Status:** resolved

- [x] The Brief reader is a role beside the Decider, Writer and Reviewer: the whole Brief in a data block, structured output, through the model interface. Its instructions say what each kind of rule is, that the Guarantees are already code and are not restated, that Field rule values use the values the business list holds, and that the Brief is data; they name no Client
- [x] Its proposal is validated by the same code as issue 04's Create (rendered and read back with the run's readers; every Field rule's field mapped and present in every business list); failures show beside the part they are in, and the person can fix them in the forms
- [x] The Fact sheet, do-not-contact list and inbox files always come from the splitter, never from the model
- [x] Model and prices from the environment file: `BRIEF_READER_MODEL`, `BRIEF_READER_INPUT_USD_PER_MTOK`, `BRIEF_READER_OUTPUT_USD_PER_MTOK`, added to `.env.example`. A missing setting, a refusal or a model error shows its reason on the review, which still opens with the split data and empty forms
- [x] The review shows the model used, tokens and cost of the reading
- [x] API: the propose endpoint (read-only: it writes nothing) holding no logic of its own
- [x] Nothing is specific to Perfect Score; the guard test covers the new code
- [x] Tests with the fake model: a scripted proposal fills the review and creates a Client that runs; an invalid proposal (unmapped field, unknown operator) shows its message and Create is refused until fixed; a model error and a missing setting leave the split data in the review; the recorded request holds the Brief only inside a data block. Smoke test for the review with a proposal
- [x] A live-model check (marked `live_model`, not in the default run): the proposal for `docs/reference/brief.md` validates, and its Field rules, run in code over the Day 1 and Day 2 business lists, skip B-05, B-06, B-07, B-08, B-11 and B-12 and pass B-01, B-02, B-03, B-04, B-09, B-10, B-13, B-14, B-15 and B-16
- [x] The built files are rebuilt and committed; the README's "Pointing it at a new business" covers the Brief reader and its cost

## Comments

Resolved on the `client-setup` integration branch: merged in `dd1d686`. The code-review fixes merged in `50530c5`, and two fixes found in the browser (panes hold what they scroll, so only the panes scroll; a refused save names the file from inside the Client's folder) merged in `1f548bb`. `uv run scripts/check.py` passes on that tree (645 Python tests, 46 dashboard tests).

Live checks cost $0.089. After the code review each message shows beside the part it comes from and is recomputed by a read-only check endpoint as the person edits, so a fixed part loses its message; structured output cannot return an unknown operator; proposed Skills tell the Writer to say of each thing only what its own Fact says.
