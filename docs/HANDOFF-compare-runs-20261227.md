# Handoff: Compare two runs question by question (2026-12-27)

Branch: `ui/compare-runs` (based on `874bb12` `Say which questions changed between two saved runs`).
Worktree: round-six isolated worktree (nothing pushed, no PR opened, main checkout untouched).
Author: coding agent (implementing the owner's round-six brief).
Reviewer: Claude (pending review before anything is pushed).

## Commits in this round

1. `295f51a` — `Add question-by-question run comparison in Score history`
2. `5781711` — `Link to run comparison from Live tests, Run again, and setups`
3. `94ed098` — `Compact Run a test page and raise all text to 13px minimum`
4. `7071909` — `Normalize reversed compare URLs and refine single-run wording`
5. `10507d1` — `Extend smoke-places-browser for run comparisons and negative cases`
6. This handoff document (`docs/HANDOFF-compare-runs-20261227.md`), committed last.

## What changed

### 1. Run comparison in Score history (`/tests`)
- Files: `runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.css`, `runtime/argoslive/web/static/tests.js`.
- Added a `Compare with` dropdown (`#sh-cmp-target`) and `Compare` button inside `#sh-point-detail` for any test line with 2+ runs: offers the run before it (default when `idx > 0`), the best other run, and every other run of the same line.
- Always sends the older run as `before` and newer run as `after`; if a shared link arrives reversed, re-fetches older-first and normalizes the URL (`updateUrl: true` fix in `7071909`).
- Added `#sh-compare-panel` between the chart and the setup list (all new CSS selectors scoped with `body.hp-tests-page` to satisfy `tests/test_harder_practice_ui.py`; no session token placeholder in any `.js` file):
  - One always-true lead sentence (`"4 more right: 5 questions gained, 1 lost."`, `"5 fewer right: 2 questions gained, 7 lost."`, `"Same total score (20 of 30): …"`, or `"No change: every question scored the same (20 of 30)."`).
  - Held-out questions are counted in totals and called out as totals only (`"Includes 12 held-out questions (8 → 11 (3 gained, 0 lost)), which cannot be named."`) — never named or listed.
  - Unanswered questions get their own warning line when either side has `no_reply > 0` (`"4 unanswered before, 1 after. An unanswered question is not the same as a wrong answer."`), and the line is omitted when both are `0`.
  - Before (older) and After (newer) side cards with friendly model name + exact tag, score, Score-history-style date, and duration (or `"time not recorded"`).
  - Setting differences reuse `formatChange()`, never claim causation, and warn when more than one setting changed or when two different models were compared.
  - By kind of question: changed kinds sorted largest change first with sign+word pills (`+2 gained`, `-3 lost`); unchanged kinds folded into one closed `<details>` (`Unchanged kinds (N)`).
  - Questions that changed: steady flips listed first, noisy flips (that flipped within either setup's repeated runs) marked `"Varies from run to run"` and listed after. Marks `"unanswered before"` / `"unanswered after"` when flagged. Adds `"One run of a setup is too few to tell whether a flip is steady or chance."` when either side has fewer than 2 runs of its setup (`7071909`).
  - URL stores `?before=<older>&after=<newer>` (keeping `?token=` and `?test=`) so comparisons can be reopened and shared across the owner's devices. Invalid/refused HTTP 400 pairs explain plainly with no retry button while leaving the normal chart and setups visible; HTTP 5xx/network errors offer `Try again`.

### 2. `"See what changed"` entry points
- Files: `runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`, `runtime/argoslive/web/static/monitor.html`, `runtime/argoslive/web/static/monitor.css`, `runtime/argoslive/web/static/monitor.js`.
- **Run this test again (`/tests`):** shows `See what changed` beside the finished notice when the finished run has an earlier run on the same line; leaves it out on the first run.
- **Setup list (`/tests`):** adds `See what changed` beneath each setup after Setup 1 (as a sibling outside `<button class="sh-stretch">`, never nested), comparing the last run of the preceding setup with the last run of that setup.
- **Live tests (`/monitor` & `/watch`):** adds `See what changed` (`#watch-ended-compare`) linking to `/tests?test=<key>&before=<prev>&after=<cur>` when a single run ends and has an earlier run; hides it on first runs, unmatched runs, campaigns, Auto Climb, and multi-test completions.

### 3. Run a test (`/shakedown`) compaction and font floor
- Files: `runtime/argoslive/web/static/shakedown.html`, `runtime/argoslive/web/static/shakedown.css`, `runtime/argoslive/web/static/shakedown.js`.
- Keeps `#lap-launch` (`Choose what to run`, size picker when Basic tests is selected, `Run test`) right at the top.
- Folds `Scorecard` (`#scorecard-details`, hidden when empty, showing saved setup count in summary), `Public benchmark packs` (`#packs-details`, auto-opens on active download, showing `0 of 2 downloaded` in summary), and keeps `Practice exam` compact with `#exam-room-disclaimer` visible and `#exam-room-details` closed by default (auto-opening when an exam or break is active, preserving `smoke-exam-room-browser.mjs`).
- Preserves every existing function: queue, export, pinning, scorecard, packs, licence confirmations, and practice exam.
- Enforces a `13px` minimum across `small`, `button`, `select`, `summary`, `.adv-small`, `.adv-status`, and `.adv-note`.
- Desktop height dropped from `2117px` (`2.46` screens) to `894px`–`914px` (`1.04`–`1.06` screens) at `1280×860`, with `over: 0` and `small: 0`. Phone (`360×740`) is `1373px` (`1.86` screens, `over: 0`).

## What was left alone and why

- `runtime/argoslive/score_history.py`, `runtime/argoslive/web/live_run.py`, `runtime/argoslive/web/server.py`, `runtime/argoslive/web/remote_monitor.py`, all server routes, scoring, evaluation, campaign, storage, download, and assistant start/stop logic — unchanged per brief.
- Security checks (CSP, token, Host, Origin, pairing, `Tailscale-User-Login`) — unchanged.
- `workspace.css` (contains older `10px`–`12.5px` rules for the Mission Control banner, outside `/shakedown`) — left alone to avoid affecting unrelated pages.
- `openclaw-plugin/argos-improve` — unchanged (missing optional `typebox` package).
- No real test was started and no real model was contacted.

## Checks run and real results

### Full Python suite (`PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, one file per process, 12 workers)
- Ran every `tests/test_*.py` except `test_hands_off_runtime_update`:
  `FILES=187 PASSED=184 FAILED=3 TESTS=2055 SKIPPED=127 ELAPSED=77.3s`
- Re-ran the 3 failures alone:
  - `test_controller_bridge` (`69` tests, `27` skipped, `1` error), `test_ssh_recovery` (`14` tests, `1` error), `test_ssh_recovery_api` (`3` tests, `1` error): all 3 fail identically with `ValueError: System OpenSSL is required for Ed25519` because `openssl` is not on `PATH` in this Windows shell (pre-existing environment gap).
- All UI and changed-file tests passed (`test_score_history`, `test_harder_practice_ui`, `test_dashboard`, `test_dashboard_shakedown`, `test_dashboard_shakedown_queue`, `test_remote_monitor`, `test_live_run`, `test_workspace`, etc.).

### Node unit tests (`node --test tests/*.mjs`)
- `tests 96 | pass 95 | fail 1` (`1277.8ms`).
- Sole failure is pre-existing: `tests/test-improvement-plugin.mjs` (`ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- `test-monitor-ui.mjs` (`15/15`), `test-shakedown-groups.mjs` (`5/5`), and `test-workspace-format.mjs` (`4/4`) all pass.

### Browser smoke tests (Chromium; at most 3 concurrent)
- Grep confirmed `smoke-places-browser.mjs`, `smoke-dashboard-browser.mjs`, and `smoke-exam-room-browser.mjs` are the only smoke scripts referencing `/tests`, `/shakedown`, `/monitor`, `/watch`, or `/home`.
- `node scripts/smoke-places-browser.mjs` → **PASS** (`36s`). Includes new `compareRuns()` covering real backend comparison, reversed shared URL normalization, gains/losses, held-out totals without names, steady vs `"Varies from run to run"` ordering, multi-run hiding single-run caveat, no-change (no `"gained"`, no multi-setting caveat, no held-out text), two models, unanswered questions warning (and omitted when 0), 400 refusal (no retry button, normal chart preserved), 503 error (`Try again` shown, normal chart preserved), setup list button count, phone `360px` fit, plus `#watch-ended-compare` visibility on Live tests.
- `node scripts/smoke-dashboard-browser.mjs` → **PASS** (`30s`).
- `node scripts/smoke-exam-room-browser.mjs` → **PASS** (`19/19` checks).

### Screenshots inspected (stored outside the repo in `work/ui-round6-data/after/`)
- Desktop (`1280×860`) and phone (`360×740`) captures with intercepted `real-score-history.json` and `real-comparisons.json` (zero real run IDs or question IDs committed): `d-cmp-long-jobs.png`, `m-cmp-long-jobs.png`, `d-cmp-docs-loss.png`, `d-cmp-same-score.png`, `d-cmp-no-change.png`, `d-cmp-two-models.png`, `d-cmp-refused.png`, `d-cmp-error.png`, `d-shakedown.png` (note: `/shakedown` is desktop-only so `m-shakedown.png` hit the phone 404 route; phone viewport `/shakedown` overflow was measured directly on the desktop server at `360×740`, `over: 0`, `1.86` screens).
- All desktop/phone comparison captures and `d-shakedown.png` reported `over: 0`, `tiny: 0`, `errs: []`.
- First pass caught reversed URLs not normalizing the address bar and `"One run of each setup"` appearing when one side had 2 runs and the other had 1; both were fixed in `7071909` and verified by `smoke-places-browser.mjs`.
- Privacy and token-placeholder scan across `git diff 874bb12..HEAD -- ':(exclude)docs/*'` returned `0` matches.

## Remaining uncertainty

- Only intercepted requests and headless Chromium were exercised. No real test run was started, and desktop Firefox and a real iPhone Safari remain unchecked.
- Cross-model selection directly from the chart dropdown is not yet offered (the `Compare with` menu lists runs of the same line); two-model comparisons work via shared URL (`?before=&after=`) and `/api/score-history/compare`.
- `d-cmp-long-jobs.png` and `d-cmp-two-models.png` were captured before the 1-word phrasing tweak in `7071909` (`"One run of a setup..."`), which is covered by `smoke-places-browser.mjs`.
- Pre-existing gaps: `openssl` missing from Windows `PATH`, `typebox` missing for `test-improvement-plugin.mjs`, and `real-score-history.json` `left_out` counts remain `19 incomplete`, `6 with a different question set`, `13 unreadable`.

## Next ready item

Claude review of `874bb12..HEAD` on `ui/compare-runs` before merging or pushing; optional live spot-check of `/tests` comparison links and compacted `/shakedown` on desktop Firefox and iPhone Safari.

## Review by Claude (2026-12-27)

Two things were corrected before publishing:

- **A comparison stayed open after choosing another test or model**, and the page address then mixed one test with another test's runs. It now closes, and the address is cleared.
- **A kind of question that swapped one right answer for another was listed as unchanged**, because only its score was compared. Each kind now counts the questions gained and lost, and says that held-out questions are not included.

The held-out line was also reworded so its brackets no longer nest. `smoke-places-browser.mjs` covers both corrections.

Checks: 187 Python test files (2,055 tests) with no failures; 14 of 15 Node files, the other needing `typebox`, which this PC does not have; the places, dashboard and exam-room browser checks pass; six saved comparisons viewed at desktop and phone width with nothing running off the side. Not yet tried in Firefox or on a real phone.
