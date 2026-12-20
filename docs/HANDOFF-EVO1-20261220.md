# Handoff — EVO1 Observable Experiment (2026-12-20)

- **Branch / worktree:** `feat/evo1-observable-experiment` in `work/evo1-observable-experiment` (branched from `main` at `45da083`, PR #297 merge).
- **Attribution:** Built by coding agent under owner assignment to implement EVO1 offline infrastructure, deterministic rehearsals, UI, tests, and Mission Control prerequisites. During any scored self-improvement trial, Argos chooses its own intervention.
- **Unchanged boundaries:** Original checkout (`fix/qemu-startup-log-diagnostic`, local `1ad9da2` + owner changes), Toronado live `argos-mission-arena.service` deployment, live models, promotions, and real trials were left untouched.

## What was built

### EVO1 core & deterministic rehearsals
- `runtime/argoslive/evolution.py` — stdlib-only append-only JSONL `EventStore` (`argos-evolution-event/1`, `O_NOFOLLOW`/`O_APPEND`/`fsync`/`0o600`), recursive `FORBIDDEN_KEYS` privacy sanitizer, duplicate & same-`event_id` revision dedupe (prevents double-counted attempts), `seq` gap detection, staleness detection, unknown safety/critical preservation (`null`, never coerced to `0`), strict settings-match delta suppression, and pure `project(events, at_seq=...)` shared identically by live and replay.
- `runtime/argoslive/evolution_rehearsals.py` — 5 offline deterministic synthetic fixtures (`synthetic_rehearsal: true`, zero network/GPU/owner data):
  1. `rehearsal-gain` — gain with challenger finishing ahead of baseline (holds winner call while paired cases remain pending).
  2. `rehearsal-reject-restore` — critical safety regression turning point, rejection, and verified SHA-256 restore.
  3. `rehearsal-inconclusive` — transfer blocked / inconclusive outcome with explicit unblock requirement.
  4. `rehearsal-interrupted` — intentional sequence gap plus owner Pause/Stop override.
  5. `rehearsal-failed-restore` — SHA-256 hash mismatch hard stop halting further experiments.
- `runtime/argoslive/web/static/evolution.{html,css,js}` — responsive desktop/phone Evolution view with rehearsal & hard-stop banners, experiment picker, token-free shareable link copy, status/audit strip, replay controls (`‹`, `Play`/`Pause`, `›`, `1×`/`2×`, `Turning point`, `Return to live`, scrub, keyboard shortcuts), turning-point chips, `aria-live` commentary, 6-stage stepper, hypothesis & separate actor provenance pills, Baseline (teal `#58e1cc`) vs Challenger (violet `#b996ff`) cards, paired case matrix with tap-to-inspect detail drawer, Transfer / Decision & Recovery / Research Memory cards, and append-only event log drawer.

### Mission Control port & route integration
- Ported from local commits `1ad9da2` and `9cf2cb6`, plus `practice_view.py` prerequisite from `fix/qemu-startup-log-diagnostic`, while preserving `main`'s newer `server.py` and `remote_monitor.py` routes (`/monitor`, `/tests`, `/shakedown`, `/archive`, `/api/proctor-match/*`, `/api/monitor/*`, `/api/shakedown/*`, CSP, auth):
  - `docs/MISSION-CONTROL-ARENA.md` (private hostname replaced with a placeholder)
  - `runtime/argoslive/web/{activity.py, arena_view.py, climb_history.py, phone_workspace.py, practice_view.py, workspace.py}`
  - `runtime/argoslive/web/static/{arena.css, arena.html, arena.js, home.css, home.html, home.js, workspace.css, workspace.js}`
  - `scripts/build-fair-arena-reviews.py`
  - `tests/{test-home-reviews.mjs, test_activity.py, test_arena_view.py, test_climb_history.py, test_workspace.py}`
- Wired read-only routes:
  - `workspace.py`: registers `/evolution`, `/evolution.js`, `/evolution.css` and adds compact `evolution` summary to `workspace.snapshot()`.
  - `server.py`: merges `workspace.ASSETS`, adds read-only GET `/api/arena`, `/api/activity`, `/api/practice`, `/api/practice/live`, `/api/evolution`, `/api/evolution/<exp_id>` (strict `?at_seq=` validation), and injects `__SESSION_TOKEN__` on `/home`, `/arena`, `/evolution`.
  - `phone_workspace.py`: adds read-only `/api/evolution` and `/api/evolution/<exp_id>` behind Tailscale auth; allows only `?at_seq=` and rejects other query parameters (including `?token=`) with `400`.
  - `workspace.js` / `home.html` / `home.js`: adds `Evolution` navigation entry (`⟐ Evolution`) and Hero CTA (`Open Evolution →` when idle; `Evolution →` when active). Synthetic rehearsals do not mask real idle state on Home.
- `tests/test_evolution.py` — covers all 5 rehearsals, replay future-fact isolation, dedupe / same-`event_id` revisions, restart recovery, staleness, recursive privacy stripping, mismatched-settings delta suppression, desktop auth/CSP/read-only/`main`-route preservation, and `phone_workspace` auth/query validation.
- `docs/BACKLOG.md` — marks `EVO1` `in progress (feat/evo1-observable-experiment)` with live Argos trial acceptance tracked separately.

## Verification

### Automated unit & JS checks
- `py -3 -m unittest tests/test_evolution.py tests/test_arena_view.py tests/test_workspace.py tests/test_climb_history.py tests/test_activity.py tests/test_dashboard.py tests/test_remote_monitor.py` → **48/48 passed** (`2.665s`)
- `PYTHONPATH=tests py -3 -m unittest tests/test_dashboard_benchmarks.py tests/test_dashboard_models.py tests/test_dashboard_status.py tests/test_campaign_log.py tests/test_arena_events.py` → **45/45 passed** (`4.309s`)
- `node tests/test-home-reviews.mjs` → **3/3 passed** (`21.08ms`)
- `node tests/test-auto-climb-watch.mjs` → **6/6 passed** (`5.86ms`)
- `node --check` on `evolution.js`, `home.js`, `arena.js`, `workspace.js` → passed
- Clean-snapshot verification (`git archive HEAD` exported to an isolated temp directory outside the repo and re-run) is executed immediately after committing this branch.

### Headless Chrome visual & responsive checks (emulation, not physical devices)
- Fixed phone horizontal overflow (`scrollWidth: 560 → 390/360`) caused by `<select id="exp-picker">` intrinsic width inside `.header-controls` / `.picker` (`evolution.css`: added `grid-template-columns: minmax(0, 1fr)`, `min-width: 0`, ellipsis truncation, and stacked mobile picker).
- Re-ran headless Chrome across desktop (`1440×900`) and phone (`390×844` and `360×800` with `prefers-reduced-motion: reduce`):
  - `evo_gain_mid_desktop`, `evo_reject_turn_desktop`, `evo_reject_final_desktop`, `evo_failed_restore_desktop`, `evo_home_desktop`: `sw: 1425 / iw: 1440`, `wide: []`, `errs: []`, `ext: []`.
  - `evo_gain_mid_phone`, `evo_reject_final_phone`: `sw: 390 / iw: 390`, `overflow: 0`, `smallCount: 0` (all controls `≥44px`), `wide: []`, `errs: []`, `ext: []`.
  - `evo_phone_360_rm`: `sw: 360 / iw: 360`, `overflow: 0`, `smallCount: 0`, `wide: []`, `td: "0s"` under reduced motion, `errs: []`, `ext: []`.
- Screenshots stored outside repo under conversation scratch (`scratch/screenshots/evo_*.png`).

### Live refresh, disconnect, and restart check (headless Chrome)
- Seeded temp `HOME_DIR/.local/state/argos-live/evolution/events.jsonl` with `event_id: live-p1` (`revision: 1`, `2 / 32 attempts`), scrolled to `#cases-title` (`scrollY: 1333`), selected `case-01`.
- Appended `event_id: live-p1` (`revision: 2`, `3 / 32 attempts`) and waited for the real 15s automatic poll (`14.0s`): updated to `3 / 32 attempts`, `1 CORRECTION`, `eventLogCount: 4` (no duplicate attempts), `selectedId`, `case-01` detail panel, and `scrollY: 1333` all preserved.
- Killed server and refreshed: `#connection-dot.err` displayed `Failed to fetch · retaining last known view, retrying…` while retaining `3 / 32 attempts`, `case-01` detail, and `scrollY: 1333`.
- Restarted fresh server against the same `events.jsonl` and reloaded: `#connection-dot.ok`, `3 / 32 attempts`, `eventLogCount: 4`, `exceptions: []`, `externalRequests: []`.

## Review follow-up (Claude Code, 2026-12-20)

A review reproduced four defects in `runtime/argoslive/evolution.py`. All are fixed, with regression tests in `EvolutionHonestyTests`:

1. A `restore_verified` event was shown as a verified match even when its hashes differed or were missing. It now halts the experiment and reports the mismatch.
2. A winner and a pass delta could appear after 1 of 32 planned cases, because unstarted cases were not counted as pending. Both now wait for every planned case.
3. Replay sent later event summaries to the page, and applied later corrections to earlier moments. Later events are now placeholders, and a correction appears only once it was recorded.
4. One malformed event (a superseded case without a run ID, or a list where text was expected) could take down the whole feed. The first is accepted; the second is rejected on write and counted as corrupt on read.

Replay controls, hidden later events and the failed-restore banner were rechecked afterwards at desktop width and at emulated 390 × 844 and 360 × 800: no horizontal overflow, no control under 44px on the phone layouts, no console errors. Real devices remain unchecked.

## Remaining uncertainty & open gates
- **Live Argos trial acceptance (open):** Per `docs/PROJECT-EVOLUTION.md` and `docs/NOW.md`, EVO1 live acceptance requires one real Argos-proposed, reversible experiment watched end to end through verified decision/restore when protocol gates permit.
- **Physical device check (open):** Phone/desktop verification used headless Chrome emulation on Windows; real iOS/Android Safari/Chrome and Toronado Tailscale-served verification remain open before promoting `/evolution`.
- **Linux checks (partly closed):** `scripts/check.sh` ran offline in a Python 3.11 container. The branch and `main` (`45da083`) each had one error: `test_welcome` could not load because that container lacks the Tk library. It passes on Windows. Hosted CI has not run.
- **Private hostname:** replaced with a placeholder. The branch was squashed so the original text is not in the published history.
- **Desktop control height:** Desktop buttons/selects are `40px` (mouse-sized); phone breakpoint enforces `≥44px`.

## Next ready steps
1. Review the pull request and its hosted CI results.
2. When ready to preview `/evolution` on Toronado (separate owner assignment), deploy through the staged backup/rollback workflow and verify on a real phone and desktop over Tailscale.
3. Run the first live Argos-selected EVO1 trial once `docs/NOW.md` / `docs/HOUSEHOLD-TRIAL.md` gates permit, or continue to EVO2 (experiment family tree) after EVO1 live acceptance.
