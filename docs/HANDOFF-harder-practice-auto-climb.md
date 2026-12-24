# Handoff: Opt-in Autonomous Harder Practice in Auto Climb

Branch: `codex/argos-ui-quality` (base `dbbde20`). Pure Python stdlib, no new dependencies, existing normal Auto Climb flows unchanged.

## Changed / Added Paths
- [generate_harder_practice_fixture.py](../scripts/generate_harder_practice_fixture.py) — offline generator producing the public practice-only runtime fixture (SHA-256 per-field hashes only; zero plaintext answer keys or held-out/transfer items). Supports `--check`.
- [harder-extension-practice.json](../runtime/argoslive/data/assistant-trials/harder-extension-practice.json) — committed 30-task public extension fixture (`tasks_sha256` `537aff74...`, `fixture_sha256` verified on load).
- [harder_practice.py](../runtime/argoslive/harder_practice.py) — fixture loader + integrity checks, exact typed JSON scorer matching `scripts/harder_pilot/verify.py`, 4 bounded prompt-only prefix strategies (`verify-constraints`, `step-by-step-arithmetic`, `enumerate-feasible-options`, `single-json-discipline`), strict Argos strategy selection parser (no fallback strategy execution), `is_valid_saved_choice()`, `validate_scored_item()`, and paired exact/partial comparison.
- [auto_climb.py](../runtime/argoslive/auto_climb.py) — adds opt-in `start_harder_practice()` and `_run_harder_practice_session()` alongside untouched normal climbs:
  - Tool-free OpenClaw baseline on all 30 public questions → Argos itself chooses 1 bounded prompt prefix from aggregate failure counts (recording `chosen_by: "argos"`, `rationale`, `prediction`, prompt/reply/prefix hashes) → 30 s preview countdown with `Try now` / `Skip` / `Pause` / `Stop` → paired same-30 retest using the ephemeral prompt prefix only.
  - Invalid Argos choice replies stop cleanly as `blocked` (`invalid-argos-choice`, history `verdict: "no-strategy-chosen"`) with zero retest and no controller fallback execution; tampered or fallback saved choices are refused on resume (`invalid-saved-choice`).
  - Missing or mismatched `configured_model` is always treated as a config mismatch and fails closed at start and during runs (for both real `OpenClawRunner` and mock runners). Real `OpenClawRunner` runs additionally require a verified `sha256:<64 hex>` live served digest at start, on every turn, at suite completion, and matching on both saved baseline and retest runs; every turn reply must carry the matching `model` field.
  - Every saved suite item is validated via `validate_scored_item()` so `checks`, `fields_passed`, `fields_total`, `passed`, `field_score`, `parse_status`, and `failure_reason` agree.
  - Interrupted retests preserve `retest_approved`, `retest_reserved`, and `retest_run_id` so resume continues from saved progress without redoing scored turns or spending `max_experiments` twice; corrupt or mismatched records fail closed (`incomplete-retest` / `evidence-mismatch`). Stopping mid-retest ends incomplete with no paired comparison and an explicit message.
  - Normal `start()` is refused while a `harder-practice` session is `paused`.
  - Budget exhaustion is checked after every turn (including turn #30 of baseline and retest), after the choice turn, and before final comparison so last-turn expiry stops as `budget-exhausted` with no next phase or comparison verdict.
  - Never modifies `AGENTS.md`, `openclaw.json`, `state.json`, or models; never accesses/consumes `exposure-inventory.json` or validation partitions; never promotes candidates; never counts toward `saturated_curricula` or owner improvement.
- [server.py](../runtime/argoslive/web/server.py) — adds `POST /api/auto-climb/start-harder-practice` with strict header-token auth and bounded JSON validation (`400` malformed/extra fields, `409` `Refused`).
- [tests.js](../runtime/argoslive/web/static/tests.js), [tests.css](../runtime/argoslive/web/static/tests.css), [app.js](../runtime/argoslive/web/static/app.js) — adds opt-in `Run harder practice` button & status inside `#hp-climb-focus` (never auto-starts; keeps `No changes kept` and 30-second skip preview context; manual `/tests` practice remains zero-network), reuses `app.js`'s existing 2s `/api/auto-climb` poll via minimal `argos-auto-climb-state` / `argos-auto-climb-state-request` events (no separate 4s poll in `tests.js`; disables when unavailable; keeps launch errors visible across refreshes), and renders truthful `mode === 'harder-practice'` labels/deltas/gains/regressions/practice-only run IDs inside Auto Climb views.
- [test_harder_practice_auto_climb.py](../tests/test_harder_practice_auto_climb.py) & [test_harder_practice_ui.py](../tests/test_harder_practice_ui.py) — offline generator parity, scorer parity, full mock API flow, strict Argos-choice rejection, `OpenClawRunner` verified-digest enforcement, `validate_scored_item()`, interrupted retest pause/resume/stop, paused-harder `start()` guard, last-turn budget expiry, negative controls, and Python 3.11 AST checks.

## Verification & Refresh
```bash
python3 -B scripts/generate_harder_practice_fixture.py --check
PYTHONPATH=runtime:tests python3 -B -m unittest tests/test_harder_practice_auto_climb.py tests/test_harder_practice_ui.py tests/test_auto_climb.py tests/test_auto_climb_api.py tests/test_auto_climb_tiers.py tests/test_auto_climb_tier3.py tests/test_dashboard.py -v
```

## Notes / Uncertainty
- Helium implemented and deployed through ba1d99c on codex/argos-ui-quality. Codex reviewed and verified the rollout on December 24, 2026 UTC. The live server and app patches preserve Toronado-specific changes. This was a runtime deployment only. Boot media and upstream branches were unchanged.
- Only Argos desktop restarted after idle checks. The seven deployed files matched the intended bytes. Chat returned, qwen3.8:27b stayed selected and the launcher reported ready. Private rollback copies are under `/var/backups/argos-harder-practice-20261224T085917Z-ba1d99c` on Toronado.
- Codex checked 43 existing Auto Climb tests, 48 harder practice tests, 938 scorer parity cases and a mocked browser experiment. The 12 integration tests also passed with the patched host server in a temporary copy. Next, measure a live opt-in trial before drawing performance conclusions. Recheck runtime persistence after the next boot.
- Real-model strategy-selection formatting rate and latency on 61 tool-free OpenClaw turns are unmeasured until an authorized live run.
