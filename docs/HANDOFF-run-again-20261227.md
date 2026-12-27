# Handoff: Run a test again from Score history (2026-12-27)

Branch: `ui/run-again` (based on `4a6f3af`, which follows Claude's Round 3 review `ca0b566`).
Worktree: round-four isolated worktree (nothing pushed, no PR opened, main checkout untouched).
Author: coding agent (implementing the owner's round-four brief).
Reviewer: Claude (pending review before anything is pushed).

## Commits in this round

1. `eb1afb4` — `Add Run this test again flow on Score history`
2. `2333531` — `Add longer test picker to Run a test page`
3. `ff4673c` — `Point Home View test results link to Score history`
4. `daa4a31` — `Extend smoke-places-browser for Run again and longer tests`
5. `69bda33` — `Fix modelCard and syncEmptyHeading mocks in download status test`
6. This handoff document (`docs/HANDOFF-run-again-20261227.md`), committed last.

## What changed

### 1. Run this test again on Score history (`/tests`)
- Files: `runtime/argoslive/web/static/workspace.js`, `runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.css`, `runtime/argoslive/web/static/tests.js`.
- Added shared helpers on `window.argosWorkspace` so `/tests` and `/shakedown` share one implementation instead of copying lap logic: `formatDuration(seconds)`, `normModel(raw)`, `suiteKey(raw)`, and `lap` (`WHOLE_TESTS`, `get`, `start(size, suites)`, `cancel` with empty body because the server rejects a body on cancel, `suitesOf(record)`, `describeProgress(record)`).
- Grounded `WHOLE_TESTS` summaries in repo task/benchmark descriptions:
  - `long-jobs` (24 questions): "Dossiers, planning, recovery and repair jobs."
  - `pc-admin` (25 questions): "Storage, access, network, backup and incident checks."
  - `documents-long` (40 questions): "Ten long passages: answers, quotes, not-stated and two-sentence summaries."
- Added `#sh-run-bar` with polite screen-reader live region `#sh-run-live-announcer` (announces start, cancellation, and progress milestones rather than every 1.5s poll).
- Idle desktop state (`can_start` true and line's model matches the chat model): amber `Run this test again` button beside last run time (`"The last run took about 26 minutes."` or `"The last run’s time is not known."`), plus a 1-run notice when the newest setup has `runs === 1` without promising the next run joins that setup.
- Non-startable or non-chat model state: plain one-sentence explanation and no start button.
- Phone site (`!argosWorkspace.desktop`): `#sh-run-bar` stays hidden (no button and no dead end).
- In-page confirmation (no browser dialog): shows test name/id/version, question count, model that will answer, last run time (`"About 26 minutes"` / `"Not known"`), note that a short speed test runs first and chat may be slower meanwhile, plus `Start test` and `Not now`. Guarded against double-click (`startingLap`).
- Running state: progress in words (`"Long jobs: Question 9 of 24, 7 right so far"`), link to `Live tests`, and red `Cancel` button. Detects runs started from other pages and survives reload via `checkActiveLap()` + 1.5s polling.
- Finish, cancel, and refusal handling: reloads `/api/score-history` on completion and summarizes from data (`"Finished: 20 of 24. The best run before it was 17."`); shows plain cancel notice; explains Game mode and generic HTTP 409 refusals plainly with next steps.
- Added `Time taken` to `#sh-point-detail` and `?test=<name>` deep-link support (unknown names ignored, `?token=` preserved).
- Scoped `body.hp-tests-page .sh-run-bar button.adv-btn-primary` / `.adv-btn-danger` so existing `body.hp-tests-page button` styling does not override button colors. No session token placeholder appears in any `.js` file.
- Clears confirmation/error/notice state when switching `#sh-model`.

### 2. Run a test (`/shakedown`): choose what to run
- Files: `runtime/argoslive/web/static/shakedown.html`, `runtime/argoslive/web/static/shakedown.css`, `runtime/argoslive/web/static/shakedown.js`.
- Refactored `shakedown.js` to reuse `argosWorkspace.lap`.
- Added `#lap-choice-group` radio cards: `Basic tests` (default, keeping Quick/Standard/Full) plus `Long jobs`, `PC administrator`, and `Documents long`, ordered with the most room to improve first and showing each test's last score and time from `/api/score-history` (or `"Not run yet"`).
- Hides `#lap-size-label` and `#lap-size` when a longer test is selected; updates button label and time estimate text.
- When a longer test finishes, shows `#lap-history-link` (`"See <Test> in Score history"`) linking to `/tests?...&test=<id>`.
- Preserves packs, queue, scorecard, pinning, export, and practice exam behavior.

### 3. Home (`/home`): `"View test results"` link
- File: `runtime/argoslive/web/static/home.js`.
- Updated only the `last.status === 'complete'` branch (when not a `Model comparison`) so `"View test results"` links to `/tests` with `test=<argos.suiteKey(last.title)>`. Running (`Watch live`), stale/incomplete (`Check test status`), and `Model comparison` (`/practice`) links are unchanged, as is everything else on Home.

### 4. Browser smoke extension & Round 3 Node test fix
- `scripts/smoke-places-browser.mjs`: added `runAgain()` covering confirm/`Not now`, Game mode 409 refusal, double-click `Start test` (asserts exactly one POST with `{"size":"full","suites":["long-jobs"]}`), running progress, reload while running, cancel, completion (reloads history and asserts `"Finished: 20 of 24. The best run before it was 17."`), non-chat model, phone `/tests` with hidden `#sh-run-bar` and no button, `?test=quick` and ignored `?test=no-such-test`, `/shakedown` longer-test picker with hidden size box and Score history link, and `/home` `"View test results"` link containing `/tests` and `test=quick`. Also fixed `open()` to join `token=` with `&` when the route already has a query string.
- `tests/test-model-download-status.mjs`: added `modelCard` and `syncEmptyHeading` stubs to `inventoryHarness()` to match Round 3 commit `9143761` in `app.js`, keeping all existing assertions unchanged.

## What was left alone and why

- `runtime/argoslive/score_history.py`, `shakedown/lap.py`, all server routes, scoring, evaluation, campaign, storage, download, and assistant start/stop logic — unchanged per brief.
- Security checks (CSP, token, Host, Origin, pairing, `Tailscale-User-Login`) — unchanged.
- `/deck` and `prototype.html` — unchanged.
- `openclaw-plugin/argos-improve` — unchanged (its optional `typebox` npm dependency is not installed in this checkout).
- No real test was started and no real model was contacted.

## Checks run and real results

### Full Python suite (`PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, one file per process, 12 workers)
- Ran every `tests/test_*.py` except `test_hands_off_runtime_update`:
  `FILES=186 PASSED=182 FAILED=4 TESTS=2040 SKIPPED=127 ELAPSED=77.8s`
- Re-ran each of the 4 failures alone:
  - `test_journey_regressions`: **PASS** (`Ran 4 tests in 2.594s — OK`). The parallel run hit a transient Windows loopback `ConnectionAbortedError: [WinError 10053]`.
  - `test_controller_bridge` (`69` tests, `27` skipped, `1` error), `test_ssh_recovery` (`14` tests, `1` error), `test_ssh_recovery_api` (`3` tests, `1` error): all three failed identically with `ValueError: System OpenSSL is required for Ed25519` because `openssl` is not on `PATH` in this Windows PowerShell environment (pre-existing environment prerequisite, unrelated to UI changes).
- All UI and changed-file tests passed in the suite, including `test_dashboard`, `test_harder_practice_ui`, `test_score_history`, `test_remote_monitor`, and `test_workspace`.

### Node unit tests
- `node --test tests/test-model-download-status.mjs` → `7/7 pass` (`99.8ms`).
- `node --test tests/test-*.mjs` → `95 tests | 94 pass | 1 fail`. The sole failure is pre-existing: `tests/test-improvement-plugin.mjs` (`ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).

### Browser smoke tests (Chromium; at most 3 concurrent)
- `node scripts/smoke-places-browser.mjs` → **PASS** (`11s`).
- `node scripts/smoke-dashboard-browser.mjs` → **PASS** (`30s`).
- `node scripts/smoke-exam-room-browser.mjs` → **PASS** (`19/19` checks).
- A grep across `scripts/smoke-*.mjs` confirmed those three are the only smoke scripts referencing `/tests`, `/shakedown`, `/home`, or `workspace.js`.

### Screenshots inspected (stored outside the repo in `work/ui-round4-data/after/`)
- Desktop and phone captures with intercepted real score history and synthetic lap states: `d-run-idle.png`, `d-run-confirm.png`, `d-run-active.png`, `m-run-active-desk.png`, `d-run-refused.png`, `d-run-cancelled.png`, `d-run-finished.png`, `d-run-other-model.png`, `m-run-phone.png`, `d-shakedown-basic.png`, `d-shakedown-long.png`, `m-shakedown-long.png`.
- First pass caught dark button overrides on `/tests` (`body.hp-tests-page button`) and awkward line wrapping on the confirmation `Last run time` row; both were fixed, re-captured, and visually confirmed.
- Privacy and token-placeholder scan across `git diff 4a6f3af..HEAD -- ':(exclude)docs/*'` returned zero matches.

## Remaining uncertainty & observations

- **HTTP 409 wording:** When a lap/queue is already busy (as opposed to Game mode), the server returns a generic 409 message (`"Shakedown lap could not be started or cancelled"`). `tests.js` translates that plainly into guidance mentioning another running test or Game mode; a more specific server error string would let the UI be more exact without changing any server route here.
- **Real score history `left_out` counts:** The intercepted `real-score-history.json` still reports `19 incomplete`, `6 with a different question set`, and `13 unreadable` runs left out (unchanged; `score_history.py` untouched).
- **Live runs and browsers:** Only intercepted lap requests and headless Chromium were exercised. No real test run was started, and desktop Firefox and a real iPhone Safari remain unchecked.
- **Environment gaps in this checkout:** `openssl` is absent from `PATH` (3 Ed25519 SSH recovery Python tests error), and `typebox` is absent (`tests/test-improvement-plugin.mjs`).

## Next ready item

Claude review of `4a6f3af..HEAD` on `ui/run-again` before merging or pushing, followed by a live spot-check of `/tests`, `/shakedown`, and `/home` on desktop Firefox and iPhone Safari.

## Review by Claude (2026-12-27)

Accepted, with these corrections:
- The result of a finished run is now found by its run id. Before, any run that finished made the page repeat the newest saved score, even when that run was not in the history. The browser check had the same gap: it finished a run without adding one and still expected "20 of 24".
- The runner now records which tests it was asked to run, so the page no longer calls the owner's own run "another test" while the speed test runs.
- The panel and the test picker redraw only when something changed, and keep keyboard focus.
- When the model is already busy, the page says so instead of "did not finish cleanly".
- Tests now hold the page's list of long tests to the real ones.

Checked: 186 Python files, 14 of 15 Node files (`test-improvement-plugin.mjs` needs a package missing here and runs in CI), and seven browser checks, all passing. Viewed on desktop and phone sizes with real saved scores. No real test has been started from the page yet. Not checked: Firefox and a real iPhone.
