# Handoff: Opt-in Autonomous Harder Practice in Auto Climb

Branch: `codex/argos-ui-quality` (base `42c463d`). Pure Python stdlib, no new dependencies, existing normal Auto Climb flows unchanged.

## Changed / Added Paths
- [generate_harder_practice_fixture.py](../scripts/generate_harder_practice_fixture.py) — offline generator producing the public practice-only runtime fixture (SHA-256 per-field hashes only; zero plaintext answer keys or held-out/transfer items). Supports `--check`.
- [harder-extension-practice.json](../runtime/argoslive/data/assistant-trials/harder-extension-practice.json) — committed 30-task public extension fixture (`tasks_sha256` `537aff74...`, `fixture_sha256` verified on load).
- [harder_practice.py](../runtime/argoslive/harder_practice.py) — fixture loader + integrity checks, exact typed JSON scorer matching `scripts/harder_pilot/verify.py`, 4 bounded prompt-only prefix strategies (`verify-constraints`, `step-by-step-arithmetic`, `enumerate-feasible-options`, `single-json-discipline`), Argos strategy selection prompt/parser (with truthful `controller-fallback` if Argos's JSON reply is invalid), and paired exact/partial comparison.
- [auto_climb.py](../runtime/argoslive/auto_climb.py) — adds opt-in `start_harder_practice()` and `_run_harder_practice_session()` alongside untouched normal climbs:
  - Tool-free OpenClaw baseline on all 30 public questions → Argos chooses 1 bounded prompt prefix from aggregate failure counts (recording `chosen_by`, `rationale`, `prediction`, prompt/reply/prefix hashes) → 30 s preview countdown with `Try now` / `Skip` / `Pause` / `Stop` → paired same-30 retest using the ephemeral prompt prefix only.
  - Never modifies `AGENTS.md`, `openclaw.json`, `state.json`, or models; never accesses/consumes `exposure-inventory.json` or validation partitions; never promotes candidates; never counts toward `saturated_curricula` or owner improvement.
  - Fails closed on active workload, paused session, un-undone prior changes, download budget > 0, `max_experiments != 1`, identity/config/`AGENTS.md` drift, model mismatch, fixture drift, or incomplete/corrupt saved baseline/retest records.
- [server.py](../runtime/argoslive/web/server.py) — adds `POST /api/auto-climb/start-harder-practice` with strict header-token auth and bounded JSON validation (`400` malformed/extra fields, `409` `Refused`).
- [tests.js](../runtime/argoslive/web/static/tests.js), [tests.css](../runtime/argoslive/web/static/tests.css), [app.js](../runtime/argoslive/web/static/app.js) — adds opt-in button & status inside `#hp-climb-focus` (never auto-starts; manual `/tests` practice remains zero-network) and truthful `mode === 'harder-practice'` labels/deltas/gains/regressions/practice-only run IDs inside Auto Climb views.
- [test_harder_practice_auto_climb.py](../tests/test_harder_practice_auto_climb.py) & [test_harder_practice_ui.py](../tests/test_harder_practice_ui.py) — offline generator parity, scorer parity, full mock API flow, negative controls, and Python 3.11 AST checks.

## Verification & Refresh
```bash
python3 -B scripts/generate_harder_practice_fixture.py --check
PYTHONPATH=runtime python3 -B -m unittest tests/test_harder_practice_auto_climb.py tests/test_harder_practice_ui.py tests/test_auto_climb.py tests/test_auto_climb_api.py -v
```

## Notes / Uncertainty
- No SSH, deployment, GPU run, or push performed yet; paused for review.
- Real-model strategy-selection formatting rate and latency on 61 tool-free OpenClaw turns are unmeasured until an authorized live run.
