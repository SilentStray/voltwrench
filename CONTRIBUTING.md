# Contributing

Thanks for helping make independent EV repair safer and more open.

## Ground rules
1. **Never commit manufacturer content** — no manual pages, extracts, illustrations, screenshots of manuals,
   databases, indexes or evaluation outputs containing manual text. Test fixtures must be written by you and
   use invented values (see `backend/tests/fixtures/README.md`).
2. **No invented specifications** anywhere — code, prompts, docs, catalog. A value needs a source.
3. **Safety changes need tests** in `backend/tests` and, where relevant, a case in an evaluation suite.
4. Community repair knowledge must be labelled `authority: community` and is never presented as a manufacturer procedure.

## Workflow
Feature branch → pull request → CI green (`pytest`, frontend build, content guard) → review. Keep `ROADMAP.md`,
`COVERAGE.md` and `TEST_PLAN.md` in sync with what actually works. Significant decisions get an ADR in `docs/adr`.

## Most useful contributions right now
* Evaluation suites for Model S/X/3/Y/Cybertruck manuals (questions + expected *references*, not copied text).
* Parser support for the Electrical Reference and collision-repair formats.
* Model benchmarks on different hardware (`voltwrench eval … --out`), published as numbers only.

## Development setup
See README → "From source". Run `pytest` in `backend/` and `npm run build` in `frontend/`.
