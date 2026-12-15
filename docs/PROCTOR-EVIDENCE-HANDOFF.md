# Proctor evidence-level UI handoff

Date: 2026-12-15
Original branch: `codex/proctor-evidence-level` (PR #271, merged to `main`)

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

The first approved selective runtime deployment to Toronado failed its one-run health check before any model turn (`controller_turns: 0`, no saved evaluations). The campaign failure log identifies the cause: the controller launch gate rejected the migrated Workshop policy. Toronado runs OpenClaw 2026.12.5, which stores the safe `autonomous.mode: off` setting under `plugins.entries.skill-workshop.config`; the gate expected the pre-2026.12 `skills.workshop` location. This was a version-schema mismatch, not a model result.

The approved rollback restored the three dashboard files from the verified snapshot, cleared the override, and returned Argos to ready/idle. The baseline runtime digest is `02a08ec600bd15959d037abff505b1e5fdabc7c8275090cfecde1f831eab34b0`; no reboot occurred. Detailed device evidence is in `work/hands-off/selective-deploy-outcome-20261215.md` (local ignored handoff).

The matching `docs/CONTRIBUTING-ARGOS.md` named in the supplied AGENTS instructions is absent from this checkout; implementation rules were taken from `docs/BACKLOG.md` and the owner’s direct assignment.

## Next

The follow-up compatibility fix is being developed on `codex/workshop-policy-compat-20261215`. It writes and validates Workshop policy according to the installed OpenClaw schema and versions private profiles by policy schema so the migrated profile remains preserved. Focused policy, profile, and launch-gate tests pass on Windows. Review and merge this fix before requesting a new owner approval for a single guarded Toronado deployment; the dashboard patch is currently not live there. After a successful health check, inspect the saved score reveal on desktop and phone. Keep further real-model Proctor repetitions separate; do not change scoring or call a practice result calibrated or physically accepted.
