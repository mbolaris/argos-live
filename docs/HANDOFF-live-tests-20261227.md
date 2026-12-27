# Handoff: Live tests page for following one test (2026-12-27)

Branch: `ui/live-tests` (based on `056d8cd` `Show tests started outside the app as running`).
Worktree: round-five isolated worktree (nothing pushed, no PR opened, main checkout untouched).
Author: coding agent (implementing the owner's round-five brief).
Reviewer: Claude (pending review before anything is pushed).

## Commits in this round

1. `2ee591f` — `Redesign Live tests running view for at-a-glance tracking`
2. `c5a204e` — `Report run outcome on end and simplify idle Live tests`
3. `9c5b82a` — `Remove repeated sections and tighten Live tests layout`
4. `181c0b1` — `Format live test titles and placeholder model cleanly on Home`
5. `3ffbc4a` — `Tighten Live tests layout and hide duplicate stage text`
6. `9229119` — `Extend smoke-places-browser for Live tests and Home titles`
7. This handoff document (`docs/HANDOFF-live-tests-20261227.md`), committed last.

## What changed

### 1. When something is running (`monitor.html`, `monitor.css`, `monitor.js`, `workspace.js`)
- Extended `argosWorkspace.formatSuiteTitle()` and `argosWorkspace.suiteKey()` in `workspace.js` to handle `ability · <test>`, `speed · <step>`, `Lap N of M · <test>`, `Shakedown lap`, `Shakedown queue`, and `Preparing queue` so Live tests and Home share one formatter.
- Replaced the crowded running header with an across-the-room hero block: source label (`Started from Run a test`, `Started from Test queue`, `Started as a Campaign`, `Started by Auto Climb`, `Started outside the app`), friendly test title + exact raw id in 13px text, friendly model name + exact tag in 13px text, large `"Question 9 of 24"` / `"7 right so far"` counts, thick 14px progress bar, and a 3-fact glance strip (`Running for`, `Time left`, `Now`).
- **Time left estimate (`computeLiveEta`):**
  - At 5 or more answers: uses steady stage pace from `etaTracker` or (for single-test `command-run` and `lap`) `elapsed_seconds / done * (total - done)`, labeled `"From this run’s pace"`. For multi-stage `campaign`, `auto-climb`, and `queue` without steady stage samples yet, falls back to the last complete run's duration instead of dividing the full multi-stage clock by stage count.
  - Under 5 answers: looks up the last complete timed run for the same test and model in `/api/score-history` and labels `"Based on last run (about X minutes)"`.
  - When neither exists: `"Time left not known"`.
  - Rounded to calm minutes/hours (minimum `"About 1 minute"`) — never a countdown to the second.
- **Same-point comparison:** `#benchmark` appears only when `activity.prior_best` is provided by the backend (matching questions at the same point). Never compares a half-finished score against a finished score.
- **Stop controls (in-page confirmation, no browser dialog):**
  - Desktop offers `Stop test` for `lap` (`/api/shakedown/lap/cancel`), `queue` (`/api/shakedown/queue/cancel`), `campaign` (`/api/proctor-campaign/stop`), and `auto-climb` (`/api/auto-climb/stop`), all with empty POST bodies and double-click guard.
  - `command-run` shows no stop button and explains plainly: `"Started outside the app (for example, a baseline script). It can’t be stopped from here."`
  - Phone (`data-watch-only`) shows no stop button and states where the run started and `"You can’t stop tests from a phone."`
- **Campaign and Auto Climb caveats:** keeps held-out question redaction rule visible right inside the hero card and hides held-out IDs everywhere.
- **Screen-reader announcements:** dedicated `#watch-live-announcer` (`aria-live="polite"`) announces only on start, stop/cancelling, end, and every 5 answers rather than on every 5-second poll. Removed `aria-live="polite"` from the whole hero card.
- Kept all existing helper anchors inside `monitor.js` intact so `tests/test-monitor-ui.mjs` stays passing untouched. No session token placeholder appears in any `.js` file.

### 2. When a test ends, and when nothing is running
- Tracks `lastActiveRun` when a test is running. On transition to idle (with no conflict), gathers candidate `run_id`s strictly from `activity.run_id` (if sent by the backend) plus desktop `/api/shakedown/lap` or `/api/shakedown/queue` `steps[].run_id`, reloads `/api/score-history`, and reports the matching run by exact `run_id` with a link to Score history.
- If a run matches only an incomplete row in `recent_results`, reports that it ended without completing and was not added to Score history.
- If no matching `run_id` is found in Score history or `recent_results` (or no `run_id` was reported), says plainly that it ended and no saved result was found — **never** borrows another run's score.
- Removed the idle `#coverage-ring`, `#round-summary`, `"24/24 attempted"`, and ended-test bars. Idle shows one short sentence with the last result (friendly names and Score-history-style date), `"See in Score history"`, and desktop `"Run a test"`. Empty state and feed-error state hide stale panels and explain what to do next.

### 3. Repetition removed, moved, and tightened
| Old Live tests item | Action | Where the same fact lives now |
| --- | --- | --- |
| `Previous complete run` vertical bar strip (`#prior-rounds`) | Removed | Score history (`/tests`) chart and setups list |
| `Personal bests` section (`#personal-bests`) | Removed | Score history (`/tests`) headline and test picker |
| Duplicate `Score over time` chart, legend, and list in `Model insights and trends` | Removed | Score history (`/tests`) interactive SVG chart and run details |
| Selected test report, category changes between matched runs, and filterable `Where it missed` explorer (with held-out hidden counts) | Moved into closed `<details id="insights-section">` labeled **`More about past tests`** | Live tests → `More about past tests` |
| `Last five results` | Compacted inside `<details id="recent-details">` (open when idle, closed by default while running; preserves manual toggle) | Each row links directly to its test in Score history, with a `Details` button opening the existing `#run-sheet` dialog |
| `Skills in everyday terms`, `Reasoning and SAT-style results`, `Compare two models`, `Hardware and temperature` | Kept, all closed by default | Empty folds render as non-opening `.adv-fold-empty` rows with an honest summary line (no empty box opens). Legacy `Load from saved runs` on Compare only shows when `recent_results.length >= 2` |
| Trouble spots `"Last saved round"` skills list | Tucked inside a closed `<details id="trouble-saved-fold">` inside `#trouble-spots` | One tap away during a live run without inflating the hero card |

- Friendly model names (`friendlyModel`) and test titles (`formatSuiteTitle`) are used across headings, recent results, skills, exams, More about past tests, Compare dropdowns, `#run-sheet`, and hardware assistant info (with exact tags in 13px muted text where needed). Dates use `toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })` to match Score history.
- Desktop uses a 2-column grid for the 5 bottom fold rows (`>= 800px`), keeping desktop idle and all running states under 1.5 screens (`1.0`–`1.49` screens at `1280×860`).

### 4. Home (`home.js`)
- One-line change in `paint()`: filters out the backend placeholder `'See Watch'` before calling `argos.friendlyModel()`, and relies on `argosWorkspace.formatSuiteTitle()` so running titles read cleanly (e.g., `"Testing Qwen3.8: Long jobs."`, `"Testing a model: Speed test."`, `"Testing Qwen3.8: PC administrator."`, `"Testing Qwen3.8: Lap 1 of 3 · Long jobs."`). Nothing else on Home changed.
- Added unit assertions for those formats in `tests/test-workspace-format.mjs`.

## What was left alone and why

- `runtime/argoslive/score_history.py`, `runtime/argoslive/web/live_run.py`, `runtime/argoslive/web/remote_monitor.py`, all server routes, scoring, evaluation, campaign, storage, download, and assistant start/stop logic — unchanged per brief.
- Security checks (CSP, token, Host, Origin, pairing, `Tailscale-User-Login`) — unchanged.
- `openclaw-plugin/argos-improve` — unchanged (missing optional `typebox` package).
- No real test was started and no real model was contacted.

## Backend data gaps noticed (not changed here)

- **`activity.run_id` missing on `/api/monitor/watch`:** Neither `live_run.current()` (`command-run`) nor `remote_monitor._activity_snapshot()` (`campaign`, `auto-climb`, `lap`, `queue`) includes `run_id` on the `activity` payload returned by `/api/monitor/watch`. On desktop, Live tests can fetch `run_id`s from `/api/shakedown/lap` and `/api/shakedown/queue` when a run finishes, while `command-run`, `campaign`, `auto-climb`, and phone `/watch` cannot match a finished run by `run_id` without exposing `run_id` on `activity` in `live_run.py` / `remote_monitor.py`. When no `run_id` is available, the UI safely reports that the run ended and no saved result was matched rather than borrowing another run's score.

## Checks run and real results

### Full Python suite (`PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, one file per process, 12 workers)
- Ran every `tests/test_*.py` except `test_hands_off_runtime_update`:
  `FILES=187 PASSED=184 FAILED=3 TESTS=2051 SKIPPED=127 ELAPSED=77.8s`
- Re-ran each of the 3 failures alone:
  - `test_controller_bridge` (`69` tests, `27` skipped, `1` error), `test_ssh_recovery` (`14` tests, `1` error), `test_ssh_recovery_api` (`3` tests, `1` error): all 3 fail identically with `ValueError: System OpenSSL is required for Ed25519` because `openssl` is not on `PATH` in this Windows shell (pre-existing environment gap, unrelated to UI changes).
- All UI and changed-file tests passed (`test_live_run`, `test_remote_monitor`, `test_workspace`, `test_evolution`, `test_dashboard`, `test_qemu_private_diagnostics`, etc.).

### Node unit tests (`node --test tests/*.mjs`)
- `tests 96 | pass 95 | fail 1` (`1864.6ms`).
- Sole failure is pre-existing: `tests/test-improvement-plugin.mjs` (`ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- `tests/test-monitor-ui.mjs` (`15/15`) and `tests/test-workspace-format.mjs` (`4/4`) both pass.

### Browser smoke tests (Chromium; at most 3 concurrent)
- Grep confirmed `smoke-places-browser.mjs` and `smoke-dashboard-browser.mjs` are the only smoke scripts referencing `/monitor`, `/watch`, `/home`, `monitor.html`, or `monitor.js`.
- `node scripts/smoke-places-browser.mjs` → **PASS** (`25s`). Includes new `liveTests()` covering all 5 activity kinds, under/over 5 answers, no earlier run, stop confirmation on `lap`, run ending with matching `run_id`, run ending without matching `run_id` (verifying it does NOT borrow `20 of 24`), idle with no ring/`attempted`, empty state with non-opening folds, 503 feed failure, phone `/watch` with no stop button at `360px`, and Home `"Right now"` title formatting. Also updated `runAgain()`'s Home link check to verify against `/api/activity`'s actual newest complete run instead of hardcoding `test=quick` (`long-jobs` is dated one day later in `serve-places-fixture.py`).
- `node scripts/smoke-dashboard-browser.mjs` → **PASS** (`30s`).

### Screenshots inspected (stored outside the repo in `work/ui-round5-data/after/`)
- Desktop (`1280×860`) and phone (`360×740`) captures with intercepted `real-score-history.json` (zero real run IDs committed) and synthetic watch states: `d-idle.png`, `m-idle.png`, `d-lap-under5.png`, `d-cmd-over5.png`, `m-cmd-over5.png`, `d-campaign.png`, `d-autoclimb.png`, `d-queue.png`, `d-empty.png`, `d-error.png`, `m-lap-phone.png`, `d-ended-saved.png`, `d-ended-missing.png`, `d-stop-confirm.png`.
- All reported `over: 0`, `tinyCount: 0`, `errs: []`.
- Measured heights (screens = `scrollHeight / innerHeight`):
  - Desktop (`860px`): `d-idle` `1.18`, `d-lap-under5` `1.32`, `d-queue` `1.35`, `d-campaign` `1.38`, `d-autoclimb` `1.38`, `d-cmd-over5` `1.49`, `d-empty` `1.00`, `d-error` `1.00`.
  - Phone (`740px`): `m-idle` `1.87`, `m-lap-phone` `2.04` (`31px` over 2.0 screens), `m-cmd-over5` `2.37` (includes both `prior_best` bars and `trouble-spots` note).
- First capture pass caught a stray `—` line under `long-jobs`, duplicate stage text (`ability · long-jobs` / `ability · long jobs` and `pc admin`), `"Load from saved runs"` showing when there were zero saved runs, and tall running cards; all were fixed, re-captured, and visually confirmed (`3ffbc4a` also hides the trailing duplicate `pc admin` in `queue`).
- Privacy and token-placeholder scan across `git diff 056d8cd..HEAD -- ':(exclude)docs/*'` returned `0` matches.

## Remaining uncertainty

- Only intercepted requests and headless Chromium were exercised. No real test run was started, and desktop Firefox and a real iPhone Safari remain unchecked (in particular fixed bottom navigation and `<details>` toggle behavior).
- Phone running height is `2.04` screens on `lap` (just above `2.0`) and `2.37` screens on `command-run` when both same-point comparison bars and trouble spots are visible at once.
- `d-queue` duplicate stage fix (`rawNorm.includes(stageClean)`) was applied after the last `capture-round5.mjs` run and verified by `smoke-places-browser.mjs` (not re-screenshotted).
- Pre-existing gaps: `openssl` missing from Windows `PATH`, `typebox` missing for `test-improvement-plugin.mjs`, and `real-score-history.json` `left_out` counts remain `19 incomplete`, `6 with a different question set`, `13 unreadable`.

## Next ready item

Claude review of `056d8cd..HEAD` on `ui/live-tests` before merging or pushing; optionally consider exposing `run_id` on `/api/monitor/watch`'s `activity` object so `command-run`, `campaign`, `auto-climb`, and phone `/watch` can match finished runs by `run_id` directly.

## Review by Claude (2026-12-27)

Accepted, with these corrections:

- **A finished baseline was reported as "No saved result was found".** The page had no run id to look for. `/api/monitor/watch` now sends the running test's `run_id`, for every kind that has one, on desktop and phone.
- **A campaign or a run of several tests ended with one arbitrary score.** The page took the first saved run that matched. A campaign now says it ended and links to its decision; several tests are all named with their scores.
- **Campaign and Auto Climb had a stop button.** The brief limited stopping to tests started from the app. They now say so, and a campaign links to its own controls.
- **"Time left" for a campaign, queue or Auto Climb covers only the current test.** The note says that now.
- Tests started outside the app can be compared with the best earlier run at the same point. The progress file now records the question set's version for this.
- Trouble spots appears only when it can say which questions were missed. Plainer wording for the current step, streaks and comparison. The finished result is shown once, not twice.

Checks: 187 Python files, one failure (`test_faceoff`, a dropped local connection under load; it passed three times alone), 14 of 15 JavaScript files (`typebox` is missing here), all eight smoke scripts that open these pages. Viewed on desktop and phone in five states. Not checked: a real run, Firefox, a real iPhone.
