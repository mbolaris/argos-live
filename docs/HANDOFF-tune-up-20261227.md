# Handoff: Tune-up memory, live progress, and verdict view (Round 10)

Branch: `ui/tune-up` (base `0c70f56`, worktree `work/tune-up`)
Attributed to: coding agent (implementation and checks), following the Round 10 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `e3d3326` — `Show present setup and past results on every Tune-up choice` (`runtime/argoslive/web/static/tuneup.html`, `runtime/argoslive/web/static/tuneup.js`, `runtime/argoslive/web/static/places.css`)
2. `64484c2` — `Add live question grid, timing estimate, and polite announcements during Tune-up` (`runtime/argoslive/web/static/tuneup.html`, `runtime/argoslive/web/static/tuneup.js`, `runtime/argoslive/web/static/places.css`)
3. `226e39d` — `Show structured verdict facts, aligned diff marks, and next steps` (`runtime/argoslive/web/static/tuneup.html`, `runtime/argoslive/web/static/tuneup.js`, `runtime/argoslive/web/static/places.css`)
4. `fc66f5f` — `Add What you tried history list with newest five shown and older setups folded` (`runtime/argoslive/web/static/tuneup.html`, `runtime/argoslive/web/static/tuneup.js`, `runtime/argoslive/web/static/places.css`)
5. `379975f` — `Polish Tune-up verdict layout, error styling, wording, and browser checks` (`runtime/argoslive/web/static/tuneup.html`, `runtime/argoslive/web/static/tuneup.js`, `runtime/argoslive/web/static/places.css`, `scripts/smoke-places-browser.mjs`)
6. This commit — `docs/HANDOFF-tune-up-20261227.md` (committed last as the completion signal).

## What changed

### 1. Every choice shows what is known about it (`/tuneup`)
- Added a `#present` summary beside the model picker showing the chosen model's present setup, its score on the 20-question test (with cut-off count when `> 0`) and date, or `Not tested yet`.
- Upgraded every setting button into a compact card showing `In use now`, `Not tried`, or what an earlier single-change test found from `model.past` where `row.dial === dial` (for example: `18 of 20, 3 more than now. Better. Dec 27.`).
- Entries with `dial: null` (multiple differences or different context) never appear on choice buttons. When the present setup has not been tested (`verdict: null`), the button shows the score and date plus `Present setup needs a test first.` with no verdict word.
- Selecting a previously tried choice changes the submit button to `Test this change again`.
- Handled `null` variety as `model’s own` and missing `thinking` as `model decides for itself`; never labels either as `unchanged`.

### 2. A test you can follow
- Added a compact live panel (`#job-live`) with active side badge, question number (`Question N of 20`), native `<progress>` bar, elapsed time (tracked in `sessionStorage` keyed by `job.id`, labeled `On this page` when joined mid-run), rough remaining time based on `model.seconds` (or `time left is not known yet` without an earlier run), and an explicit note when `As it is` was reused from an earlier test.
- Replaced loose dots with an aligned 20-column matrix (`1..20` header, `As it is`, `With your change`) on desktop and paired 10-column rows at `<= 840px` so the same question stays in the same column with zero sideways scrolling at `360px`.
- Placed `Stop` in the top job header with no confirmation prompt.
- Added a visually hidden polite live region (`#announce`) that announces only test start, side change, and test completion/stop — never individual question polls or elapsed ticks.
- Preserved the active screen on failed refreshes during a running test, showing a clear retry notice in `#trouble` without clearing `#job` or `#sides`. Guarded `load(true)` so it cannot hide a running test.

### 3. The verdict
- Ordered clearly: verdict word from `verdict.call` only (`Better`, `Worse`, `Too close to call`), explanation line preserving both scores and fixed/broke summary (`full` and `Too close to call` caveats included), structured `#verdict-facts` strip (both scores with times, fixed/broke counts, speed, and cut-off counts looked up from matching `model.past` entries when present), non-final comparison caveat plus the Argos-own-tests warning when `job.model` matches `data.tested`, aligned 20-column picture with a `Difference` row (`▲ Fixed`, `▼ Broke`, `✓ Same`, `· Miss`) and numbered legend below, and next-step buttons.
- Next steps include `Keep this change`, `Leave it as it was`, and `Try another <setting>` (returning to setup with that model selected and setting highlighted, without pre-picking a value). When kept and `job.model` matches `data.chat`, adds `Check it on a longer test` linking to Test results (`argos.href('lab')`). Starts nothing.
- Styled `#trouble` with `.adv-error` so initial `503` and runtime errors match the rest of Argos.

### 4. What you tried
- Added `#past-section` below the choices listing every entry in `model.past`, sorted newest first when dates are present while preserving server order on ties/missing dates.
- Shows difference from `model.now` (including `context` when it differs), score (plus `cut off` when `> 0`), verdict badge strictly when `entry.verdict` is non-null, time, and date.
- Entries with multiple differences list all of them and explicitly note `More than one difference — not a comparison of one change.` Different-context entries state `Different context — not a comparison of one change.`
- Displays the newest 5 rows and places the rest inside a closed `<details id="past-older-fold">` (tested with 40 entries). Syncs `fold.open` safely without fighting the async `toggle` event.
- Kept the top `#kept` banner and `Undo it` button intact; switching models clears any picked choice, resets the older-setups fold, and refreshes present summary, choices, and history.

## What was left alone and data gaps

- No changes to `tuneup.py`, `tuneup_puzzles.py`, scoring, evaluation, campaign, storage, or any server route. Phone remains without a `/tuneup` route as designed.
- **Live elapsed start time absent on `job`:** `job` does not include `started_at`, so elapsed time is tracked in `sessionStorage` on the client and labeled `On this page` if a user joins an already-running test without a recorded start timestamp.
- **Cut-off counts absent on `job`:** `job` does not carry per-side `cut` counts directly; the verdict strip reads them from matching `model.past` entries when available and omits the card if missing (never inventing `0`).
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  `FILES=187 PASSED=187 FAILED=0 TESTS=2059` (`1m24s`, exit `0`).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Syntax:** `node --check runtime/argoslive/web/static/tuneup.js` exited `0`.
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  **PASS** (`exit=0`). Updated `tuneup()` selector for `Off` button (which now displays status text alongside the value) and added `tuneUpPage()` covering: 12 past tests (desktop height `< 1376px`, zero overflow at `1280px` and `360px`), multi-diff exclusion from choice buttons and warning in `What you tried`, `Test this change again` vs `Test this change`, model switch clearing picked choice and updating list/choices, untested model-decides-thinking empty state, present setup untested suppressing all verdict words, 40 past tests (5 visible, `35 older setups` folded), running test (`< 1032px`), reused-side note, time-left estimate, start/side-change announcements without per-question re-announcements, failed refresh preserving running test, leaving to `/models` and returning plus reload, missing `model.seconds` honest message, stopping a test, two tests back-to-back (`better` with `cut` counts → keep → `Check it on a longer test` link → undo, then non-chat `close` + `full` → keep with no longer-test link → `Try another variety`), no forbidden words (`dial`, `job`, `unchanged`), and initial `503` error.
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (`exit=0`).
- **CSP, token, and privacy scan (`git diff 0c70f56..379975f`):**
  `0` inline `.style.`/`style=` additions, `0` literal `SESSION_TOKEN` placeholders in JS, `0` private values, hostnames, emails, personal paths, or real run IDs.

## Screenshots inspected (outside repo in `work/ui-round10-data/after/`)

All 14 captures reported `over=0`, `tiny=0` (desktop `1280×860`, narrow `360×740`):
- `d-tuneup-12past.png`: `1234px` (`1.43` screens; target `< 1.6`)
- `n-tuneup-12past.png`: `2554px` (`3.45` screens)
- `d-tuneup-empty.png`: `916px` (`1.07` screens)
- `d-tuneup-untested-now.png`: `974px` (`1.13` screens)
- `d-tuneup-40past.png`: `1261px` (`1.47` screens; target `< 1.6`)
- `d-tuneup-running.png`: `860px` (`1.00` screen; target `< 1.2`)
- `n-tuneup-running.png`: `1085px` (`1.47` screens)
- `d-tuneup-running-notime.png`: `860px` (`1.00` screen)
- `d-tuneup-verdict-better.png`: `860px` (`1.00` screen)
- `n-tuneup-verdict-better.png`: `1660px` (`2.24` screens)
- `d-tuneup-verdict-close-full.png`: `860px` (`1.00` screen)
- `d-tuneup-verdict-kept.png`: `882px` (`1.03` screens)
- `d-tuneup-failed.png`: `860px` (`1.00` screen)
- `d-tuneup-error.png`: `860px` (`1.00` screen; expected simulated `503` console log)

Visual review caught `"5 minutes run"` (fixed to `"5-minute run"`), snug padding in the 20-column difference cells (widened by narrowing the label column), uneven heights on `Check it on a longer test` (aligned to `48px`), unboxed `#trouble` error text (styled with `.adv-error`), and wording `"rather than final proof"` (changed to `"not a final answer"` after the second capture; layout unchanged and shorter). Chromium `fullPage: true` renders the `position: fixed` phone nav bar mid-image in `n-tuneup-*.png` (normal capture artifact).

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted responses only; no real Tune-up test or real model was started, and Firefox and real narrow-window Safari/Edge remain unchecked.
- Live elapsed time resets if opened in a brand-new browser tab/session (until `started_at` is added server-side to `job`).

## Next ready item

Claude review of `0c70f56..HEAD` on `ui/tune-up` before merging or pushing; optional future server addition of `started_at` and per-side `cut` counts directly on `job`.

## Review by Claude (2026-12-27)

The layout, the choice cards, the aligned question grid and the list of past setups stayed as built. Changed in review:

- **Too close to call** advised running the comparison again. The same questions with the same settings and seed mostly give the same answers, so the page now says that only a longer test could settle it, and how to run one when Argos's own tests use the model.
- **Time.** The clock came from the browser and restarted in a new tab. The estimate used an earlier run even when this one was much slower. Argos now sends `elapsed` and the time spent on each side (`spent`), and the page uses the pace of this test after three questions. While the model server is too busy to list its models, the page no longer claims that there is no earlier run.
- **Answers that ran out of room** were looked up from past setups by matching settings. The verdict now carries them (`verdict.cut`).
- **Leave it as it was** and **Try another change** went to the chat model after a reload. They now stay with the model that was tested.
- "Fixed / broke" was green or red even when the verdict was too close to call. The colour now follows the verdict.
- Before a test, the page says whether the present setup must be asked as well.
- What you tried says what the setting was and what it is now, in place of an arrow that pointed back in time. The list keeps the order Argos sends, because a live system's clock can be wrong.
- The verdict no longer repeats every number in a paragraph above the boxes. Choice cards no longer say the verdict twice.
- The keyboard keeps its place when a test starts, when it ends, and when going back to the choices. The present setup is no longer read aloud after every click. A message about one model goes away when another is chosen.
- A test case used 5 fixed and 1 broken as "Better". The real rule calls that too close, so the case now uses numbers the rule allows.

Not tried: Firefox, a real test on a real model.
