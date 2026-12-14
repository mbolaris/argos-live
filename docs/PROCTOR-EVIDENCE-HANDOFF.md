# Proctor evidence-level UI handoff

Date: 2026-12-14  
Branch: `codex/proctor-evidence-level` (based on `origin/main` at `2090eb4`)

## Change

- `runtime/argoslive/proctor_match.py` projects only recognized calibration states from saved runs.
- `runtime/argoslive/web/static/match.js` adds an evidence card to completed and partial result reveals. It distinguishes a fixed-test score, missing or uncalibrated status, and physical acceptance not represented by that result.
- `runtime/argoslive/web/static/match.css` styles the card for desktop and narrow screens.
- `tests/test_proctor_match.py` covers the calibration projection and result-boundary copy.
- `docs/NOW.md` records the mixed managed-smoke evidence for the exact tested ISO.

## Checks

- `py -3 -m unittest discover -s tests -p test_proctor_match.py -v` — 12 passed.
- `node --check runtime/argoslive/web/static/match.js` — passed.
- `git diff --check` — passed.
- Playwright CLI preview — score reveal inspected at desktop and 390 px phone width; document width stayed 390 px with no horizontal overflow.

## Evidence and remaining limits

On the same ISO SHA, the initial managed smoke failed with `INVALID_ANSWER_FORMAT`; its repeat completed the bundled Qwen3 0.6B practice form 6/6. Calibration remains `uncalibrated`; the repeat did not attest model weights and did not establish physical acceptance. See run IDs 49312467474 and 49369426146 in `docs/NOW.md`.

The UI copy was checked against a disposable local fixture, not deployed to Toronado yet. The matching `docs/CONTRIBUTING-ARGOS.md` named in the supplied AGENTS instructions is absent from this checkout; implementation rules were taken from `docs/BACKLOG.md` and the owner’s direct assignment.

## Next

After review and merge, build and deploy the dashboard runtime update to Toronado, then inspect the same score reveal on the physical phone layout. Keep further real-model Proctor repetitions as a separate reliability check; do not change scoring or call a practice result calibrated or physically accepted.
