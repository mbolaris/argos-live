# Handoff: Test results overview and single-test view (Round 9)

Branch: `ui/test-results` (base `13c420e`, worktree `work/test-results`)
Attributed to: coding agent (implementation and checks), following the Round 9 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `6e3b097` — `Show all tests of one model as a compact table at the top` (`runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`)
2. `6662205` — `Open selected test beside table on desktop and under row on phone` (`runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`)
3. `37dee60` — `Shorten What changed to one line per setup with newest three shown` (`runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`)
4. `7a171b0` — `Move report polling into closed fold and keep top focused on scores` (`runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`)
5. `20047d2` — `Fit all tests table and phone overview cleanly and add browser checks` (`runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/tests.css`, `scripts/smoke-places-browser.mjs`)
6. This commit — `docs/HANDOFF-test-results-20261227.md` (committed last as the completion signal).

## What changed

### 1. All tests of one model, at a glance (`/tests`)
- Replaced the buried test picker with a compact table at the top of `/tests` for the chosen model, with one column header (`Test`, `Score`, `Range`, `Trend`, `Last`).
- Each row shows the test's plain name, version and run count, full verdict pill on line 2 beside version/runs (so labels like `Scores overlap`, `Too few runs to tell`, and `Every run after scored higher` do not clip on desktop), newest score, newest setup range (`score (1)` for single-run setups), mini trend sparkline, and short last-run date.
- Kept the two groups (`Room to improve` and `Near the top`) with their rule and sort order stated in words (lowest percentage first inside `Room to improve`; most recently run first inside `Near the top`).
- Added a dynamic count sentence above the table computed from the data (no cross-test total score).
- Kept older versions and `model-only` runs inside the closed `Older versions and model-only runs` fold, never mixed into current rows or counts.

### 2. One test, opened from its row
- Clicking a row opens that test beside the table on desktop and directly under its row on phone, highlights the selected row, updates `?test=` via `history.pushState`, and supports Back (`popstate`).
- With no `?test=` in the URL, phone starts with no test open; desktop opens the first row of `Room to improve` without changing the URL.
- A `?test=` value that is not saved displays `#sh-missing-note` honestly and leaves `#sh-detail-panel` hidden instead of silently opening another test.
- Reading order inside the opened test: newest runs headline/comparison, chart, `Run it again` controls, and `What changed`. Single-run details (`settings`, older/newer run, `Compare`) sit inside a closed `#sh-run-detail-fold`.
- Scroll position and keyboard focus on the selected row are read just before redrawing after a refresh so scrolling during a fetch is not undone.
- Switching tests while a comparison request is loading calls `leaveComparison()`, incrementing `compareSeq` so stale responses cannot reappear or leave `?before=`/`?after=` in the URL.

### 3. What changed, shorter
- One compact line per setup showing run range, run count, score range, changes, `More than one thing changed` when applicable, verdict badge, closest comparison note when present, and `See what changed` inside that same row.
- Shows the newest 3 setups and folds the rest inside `#sh-older-stretches-fold`, keeping 23-setup histories compact.

### 4. The rest of the page and layout fit
- Moved `#hp-disclosure` (`Harder practice set`) and `#orbit-disclosure` (`More comparison reports`) to closed folds at the bottom.
- Moved `#status` (`Reports drive unavailable`) and `#pause` (`Pause updates`) inside `#orbit-disclosure` and gated `/api/tests` polling on `#orbit-disclosure` being open (starting on `toggle` when opened).
- Kept one `Last test:` line naming the test and date/time, and kept `left_out` and `limitations` visible below the table without opening any fold.
- Widened desktop `main` to `max-width: 1240px`, removed the duplicate table header, tightened row/fold spacing, placed `Model` and `Refresh` side by side on phone, and hid secondary closed-summary `.adv-status` labels on phone.

## What was left alone and notes

- No changes to `score_history.py`, scoring, evaluation, campaign, storage, or any server route.
- Pre-existing inline width assignment `fill.style.width` on line 402 of `runtime/argoslive/web/static/tests.js` (from `4759785`, Harder Practice bar fill) was left untouched; zero new inline styles were added.
- Pre-existing empty/error state buttons (`Try again` and `Go to Run a test`) were left as-is.
- Pre-existing missing package: `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  12-way sweep reported `FILES=187 PASSED=186 FAILED=1 TESTS=2057`, with `test_faceoff.py` hitting a transient loopback `ConnectionAbortedError: [WinError 10053]`. Re-running `py -3.14 -B -m unittest tests.test_faceoff` alone passed: `Ran 8 tests in 0.733s — OK` (**187/187** files passing).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Syntax:** `node --check runtime/argoslive/web/static/tests.js` exited `0`.
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  **PASS** (`57s`, exit `0`). Updated `advanced()` for desktop default selection (lowest-score `Room to improve` row without changing URL), phone closed start opening under the tapped row, and Back navigation; updated `runAgain()` to open `/tests?test=long-jobs`, pass `?test=long-jobs` on phone, and verify unknown `?test=no-such-test` shows `#sh-missing-note` with `#sh-detail-panel` hidden; updated `compareRuns()` to open `/tests?test=long-jobs` and open `#sh-run-detail-fold` before clicking `Compare`; added `testResultsPage()` covering 23 setups (3 visible, `20 older setups` closed), 1-run test without compare button, `null` setting showing `not recorded`, two versions plus `model-only` kept in the closed fold, single-test model count, lazy `/api/tests` polling only after opening `#orbit-disclosure` (waiting for the async `toggle` response), no causal claims (`helped`/`hurt`/`caused`), visible `left_out`/`limitations`, scroll and keyboard focus preservation during delayed refresh, discarding a stale comparison when switching tests while loading, dead `?test=` message, `?test=quick&again=1`, empty runs, and `503` error clearing stale count.
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (exit `0`).
- **CSP, token, and privacy scan (`git diff 13c420e..20047d2`):**
  `0` new `.style.`/`style=` additions, `0` literal `SESSION_TOKEN` placeholders in JS, `0` private values, hostnames, emails, personal paths, or real run IDs.

## Screenshots inspected (outside repo in `work/ui-round9-data/after/`)

Initial captures showed verdict/date clipping inside a narrow 6th column and height over budget (`1649px` desktop, `2516px` phone). Switching to a 5-column grid with the full verdict pill on line 2 and removing the duplicate header resolved all clipping and brought both viewports within budget. All 7 refreshed captures reported `over: 0`, `tiny: 0`, `errs: 0` (desktop `1280×860`, phone `360×740`):
- `d-tests-real.png`: `1510px` (`1.76` screens; target `< 1.8`)
- `d-tests-23-setups.png`: `1487px` (`1.73` screens; target `< 1.8`)
- `d-tests-missing.png`: `1357px` (`1.58` screens)
- `m-tests-real.png` (phone, no test open): `1873px` (`2.53` screens; target `< 3.0`)
- `m-tests-open.png` (phone, one test open under row): `3102px` (`4.19` screens)
- `d-tests-empty.png`: `860px` (`1.00` screen)
- `d-tests-error.png`: `860px` (`1.00` screen)

Note: Chromium `fullPage: true` renders the `position: fixed` phone bottom nav bar mid-image in `m-tests-real.png` and `m-tests-open.png`; this is a normal capture artifact.

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted real records only; no real test or real model was started, and Firefox and iPhone Safari remain unchecked.
- `d-tests-real.png` sits at `1510px` (`1.76` screens), leaving modest headroom under the `1548px` (`1.8` screens) target.
- `m-tests-open.png` is `3102px` (`4.19` screens) when a test is expanded inline on phone.

## Next ready item

Claude review of `13c420e..HEAD` on `ui/test-results` before merging or pushing; optional spot-check in Firefox and iPhone Safari.

## Review by Claude (AI review, 2026-12-27)

Reviewed `13c420e..6bfe792` by reading every change and using the page with real saved scores at both sizes. The table, the order, the shorter setup lines and the closed report section were kept as built. Fixed in the review commit:

- **Phone: opening a second test broke the page.** The open test sits inside its row, and rebuilding the list removed it from the page before it was filled again. The checks opened only one test, so they passed.
- **Older versions reopened as the current one.** The address names only the test. Back and reload now use the version and model kept in the browser's history.
- **A failed refresh removed the scores on screen.** They now stay, with a note.
- **The view after a choice.** The tapped row stays where it was and keeps keyboard focus. A low row on a desktop brings the opened test into view. Back, and links opened on the phone, bring the open test into view.
- **A linked test that only another model has** was closed by the next status update. Choosing another model now also removes the old test from the address.
- **Labels in the table** did not say what they compare. One line says so, and rows whose label says higher or lower also say when more than one thing changed.

Each has a check in `scripts/smoke-places-browser.mjs`, except the desktop scroll and the "things changed" text, which were checked with real data. With the longest history open, the desktop page is 1.9 screens. Not tried in Firefox or on a real phone.
