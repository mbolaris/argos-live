# Handoff: Models improvement loop and Tune-up layout (Round 7)

Branch: `ui/models-loop` (base `a3b7851`, worktree `work/models-loop`)
Attributed to: coding agent (implementation and checks), following the Round 7 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `0045885` — `Lead Models with the chat model, its settings, and compact health` (`models.html`, `models.js`, `places.css`)
2. `4b99de0` — `Show weak current tests and rule-based next step on Models` (`models.html`, `models.js`, `places.css`)
3. `d611ec4` — `Show the last setup change and kept Tune-up note on Models` (`models.html`, `models.js`, `places.css`)
4. `d8bbd78` — `Group other pages under Models into three goal-based sections` (`models.html`, `models.js`, `places.css`)
5. `04da961` — `Lay out Tune-up for five room sizes and support model/dial links` (`tuneup.html`, `tuneup.js`, `places.css`)
6. `c72d0a3` — `Fix primary link contrast on Models and extend browser checks` (`places.css`, `scripts/smoke-places-browser.mjs`, `scripts/smoke-dashboard-browser.mjs`)
7. This commit — `docs/HANDOFF-models-loop-20261227.md` (committed last as the completion signal).

## What changed

### 1. Chat model hero and compact health (`/models`)
- Leads with the chat model (`argosWorkspace.friendlyModel()` + exact tag in small `13px` text).
- On desktop, reads present settings from `GET /api/tuneup` (`Thinking`, `Room to answer`, `Context`, `Variety`). If Tune-up is offline or fails and a saved assistant run exists, it falls back honestly with `"As of its last test, <date>."` and never presents those as present settings.
- On phone, never calls `/api/tuneup`. Reads settings from the newest saved `assistant` run of the chat model in `GET /api/score-history` and labels `"As of its last test, <date>."` (or `"No saved assistant tests yet for this model."` when untested; never borrows another model's runs).
- Shows `"Used for tests"` beside it when `testModel` differs; collapses to `"Also used for tests."` when `normModel(chat) === normModel(test)`.
- Keeps `#health` (`Is everything working?`) as a single compact row when `state === 'ok'` and expands the full `#health-items` list with links when anything needs attention, is unknown, or Argos is not answering.
- Preserves `#to-settings`, desktop-only `#to-tuneup`, and `#to-score-history a` exact text `"See score history"`.

### 2. Weak current tests and suggested next step (`/models`)
- Filters `GET /api/score-history` to the chat model only, taking the newest version per test among `assistant` lines (falling back to other lines only if no `assistant` lines exist, labeled `Model-only`).
- Shows up to 3 weakest current tests below 90% (`newest`/`last listed` score after checking timestamp order, range over the newest setup, version), plus one summary line counting how many current tests are near the top (90% or higher) and noting any extra weak tests beyond the 3 shown.
- Each weak test links to `"See score history"` (`/tests?test=<id>`) and offers `"Run it again"` only on desktop when `line.can_start` is true. Non-startable tests and phones never offer to run a test.
- Resets in-flight compare/evolution state whenever the chat model or weakest test changes, so stale state from a previous model or test cannot leak.

### 3. What was tried last (`/models`)
- Finds the newest setup change (`stretches.length >= 2`) across current lines of the chat model, formats changes in Score history's exact wording (`Answer limit X → Y tokens`, `Context X → Y tokens`, `Thinking on/off`, `Temperature X → Y`, `New instructions`, etc.), shows the verdict in Score history's exact wording (`Every run after scored higher`, `Every run after scored lower`, `Scores overlap`, `Too few runs to tell`, `First runs saved`), and links to `/tests?test=<test>&before=<prev>&after=<cur>`.
- Checks `GET /api/evolution` (and up to 5 non-rehearsal `/api/evolution/<id>` views when `has_live_experiments` is true). Attributes to Argos with a link to `/evolution?id=<id>` only when a non-rehearsal event with `actor.role === 'argos'` references the new run ID in `evidence_refs` (`kind` is `run` or `change`). Otherwise displays `"Not recorded who made this change."` (or `"Could not check Argos experiments right now."` on feed failure).
- On desktop, shows one compact `"Kept in Tune-up: ..."` line linking `"Open Tune-up to undo"` to `/tuneup`, with no second Undo button on `/models`.

### 4. Three goal-named tool groups (`/models`)
- Groups all existing links (plus `Face-off` on desktop beside `Compare models`) into three `<details class="m-group">` sections: `Test a model`, `Look at results and choose`, and `How Argos improves itself`.
- Open by default on desktop (`>= 701px`) in a 3-column grid; closed by default on phone (`<= 700px`) to keep total page height under `2.5` screens.
- Every route continues to be gated by `argosWorkspace.route()`, so phones never link to Tune-up, Face-off, Settings, or Run a test.
- Keeps the 11 advanced entries as 4-space-indented `    ['key', ...]` lines in `models.js` to preserve `tests/test_workspace.py`. `faceoff` is appended beside `arena` via `if (argos.route('faceoff'))`.

### 5. Tune-up layout and deep link (`/tuneup`)
- Added `.setup-tuneup` scope (leaving Play's equal 3-column `.dials` padlock untouched) with `max-width: 960px` and a `minmax(0, .9fr) minmax(0, 1.45fr) minmax(0, .9fr)` grid at wide widths, stacking to one full-width column at `<= 1120px` so all 5 token sizes (`1,024`–`16,384`) sit cleanly on one row at `1024px` and wrap cleanly at `1280px` and `360px`.
- Styled current `(now)` chips distinctly with dashed teal borders (`#0f2f2c` / `#c4e8e2`, high contrast) using `.is-now:disabled` so normal submitting disables do not look like `(now)`.
- Supports `/tuneup?model=TAG&dial=room` (and `thinking`/`variety`): applies once on initial `paintSetup()`, selects matching installed model, scrolls the target `<fieldset>` into view with subtle amber highlight (`.is-linked`), clears the highlight on interaction, never pre-picks a value (`chosen` stays `null`, submit button stays disabled), and quietly ignores unknown models or dials.

### Contrast fix caught during visual inspection
- `.place main a { color: var(--amber); }` overrode `.adv-btn-primary` on `/models` (which does not use `.adv-page`), rendering amber text on an amber button background. Fixed by adding `.place main a.adv-btn` and `.place main a.adv-btn-primary, .place main a.go` in `places.css`, and added a computed-color regression check in `scripts/smoke-places-browser.mjs`.

## Rules for the suggested next step (strict priority order)

1. **`running` / `running-tuneup`:** If any entry in `activity.runs` has `status === 'running'` (or on desktop `tuneup.job.phase === 'testing'`), suggest watching it (`Watch live` → `/monitor` or `/watch`; or `Open Tune-up` if only a Tune-up job is running). Takes priority over feed errors and everything else.
2. **`feed-error`:** If `GET /api/score-history` fails, report it honestly with a `Try again` button and suggest no run or setting change.
3. **`offline` / `no-model`:** If Argos is not answering or no chat model is selected, report that plainly (offering Settings / Phone controls when Argos is answering).
4. **`no-scores`:** If the chat model has no completed tests saved, desktop offers `Run a test` (`/shakedown`); phone explains to start a test from the desktop app (no `/shakedown` link).
5. **`one-run`:** If the weakest current test has `stretches[-1].runs === 1`, explain that 1 run on the present setup is too few to tell. Desktop + `can_start: true` offers `Run it again` (`/tests?test=<id>`); non-startable tests and phones offer `See score history` only.
6. **`unanswered-room`:** If the weakest current test left `>= 2` unanswered questions on its newest run (`after.no_reply >= 2` from one read-only `/api/score-history/compare` fetch on the newest pair), desktop Tune-up is online with that model, `'room' in model.now`, and `model.now.room < maxOfferedRoom` (where `maxOfferedRoom` excludes sizes above `model.context`), suggest `Try more room to answer in Tune-up` linking to `/tuneup?model=<tag>&dial=room`. Never promises it will help.
7. **`tuneup`:** If there is a weak current test and desktop Tune-up is online with that model (and Rule 6 did not apply, e.g., `0–1` unanswered or room is already at the largest offered size), suggest `Try one change in Tune-up` linking to `/tuneup?model=<tag>` without `dial=room`.
8. **`see-change` / `weak-history`:** On phone or when desktop Tune-up is offline/unavailable with a weak test, link to `See what changed` for the newest setup change if one exists (noting Tune-up is unavailable on desktop), else `See score history` for the weakest test.
9. **`top-see-change` / `top-history`:** When all current tests are at 90% or higher, link to `See what changed` for the newest setup change if one exists, else `See score history`.

## What was left alone and data gaps

- No scoring, evaluation, campaign, storage, download, assistant start/stop, `score_history.py`, `web/tuneup.py`, `web/live_run.py`, `web/server.py`, `web/remote_monitor.py`, or server route was changed.
- **Data gap — `no_reply` missing from `score_history.report()`:** Only `GET /api/score-history/compare` returns `after.no_reply`. `/models` makes one read-only compare call for the weakest test when its newest setup has `>= 2` runs on desktop; if unavailable, Rule 6 does not trigger.
- **Data gap — change authorship:** `score_history.py` does not record who made a setup change, and `GET /api/evolution` list summaries omit `evidence_refs` and `actor`. `/models` checks up to 5 non-rehearsal `/api/evolution/<id>` views and says `"Not recorded who made this change."` whenever no verifiable Argos event matches.
- **Existing behavior in `web/tuneup.py` `undo()`:** `undo()` sets `self.job['kept'] = False` without clearing `self.job`, so revisiting `/tuneup?model=...&dial=room` after undoing still displays the old undone job card instead of `#setup`. Left untouched per brief; `smoke-places-browser.mjs` intercepts `job: null` for the deep-link check after `tuneup()` runs.
- **`tests.js` query parameter:** `/tests` reads `?test=` (and `?before=&after=`), not `?model=`, so weak-test links pass `?test=<id>`.
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  `FILES=187 PASSED=187 FAILED=0 TESTS=2056`
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  **PASS** (`46s`). Covers all 9 next-step rules plus negative cases (room already max offered, `can_start: false`, owner-role evolution event, rehearsal-only evolution feed, phone untested chat model not borrowing desktop model's settings, Tune-up offline fallback label, no causal/promise claims, amber primary link contrast), chat/test same and different, kept Tune-up change with zero Undo buttons on `/models`, phone never calling `/api/tuneup` and leaking no desktop-only links, and `/tuneup?model=...&dial=room` with good/bad values, context cap, and `1280`/`1024`/`360` widths. (One earlier parallel run hit a transient `homes()` assertion; re-running alone passed cleanly.)
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (`31s`). Updated the phone `/models` check to tap open a closed `details.m-group` disclosure before tapping the link inside it (phone groups start closed to keep height under `2.5` screens).
- **Syntax checks:** `node --check` passed on `models.js` and `tuneup.js`.
- **Privacy & token-placeholder scan (`git diff a3b7851 -- ':(exclude)docs/*'`, plus `SESSION_TOKEN` grep on `models.js` and `tuneup.js`):**
  `0` literal token placeholders in JS, `0` private hostnames, paths, emails, tokens, or real run IDs.

## Screenshots inspected (outside repo in `work/ui-round7-data/after/`)

Captured against intercepted real saved history (no real run IDs committed) and fixture states; all reported `over: 0`, `tiny: 0`, `errs: 0`:
- `d-models-real.png` (`1280×860`): `1164px` (`1.35` screens)
- `m-models-real.png` (`360×740`): `1809px` (`2.44` screens)
- `d-models-same.png` (`1280×860`, same model + Argos attribution + kept Tune-up note): `1221px` (`1.42` screens)
- `d-models-unanswered.png` (`1280×860`, Rule 6): `1164px` (`1.35` screens)
- `d-models-no-scores.png` (`1280×860`, Rule 4): `945px` (`1.10` screens)
- `d-models-error.png` (`1280×860`, Rule 2): `945px` (`1.10` screens)
- `d-models-running.png` (`1280×860`, Rule 1): `1160px` (`1.35` screens)
- `d-tuneup-1280.png` (`1280×860`): `860px` (`1.00` screen)
- `d-tuneup-1024.png` (`1024×768`): `1099px` (`1.43` screens; all 5 room sizes on one row)
- `m-tuneup-360.png` (`360×740`): `1471px` (`1.99` screens)

Refreshed desktop `/models` captures confirmed dark `#1c1406` text on amber `#f2b45a` primary buttons (`Open Tune-up`, `Run a test`, `Watch live`). Note: Chromium `fullPage: true` places the `position: fixed` phone bottom nav bar mid-image in `m-models-real.png` and `m-tuneup-360.png`; this is a full-page capture artifact.

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted responses only; no real test run was started, and Firefox and a real iPhone Safari remain unchecked.
- Because `m-models-real.png` is `1809px` (`2.44` screens) with real data (3 weak cards + last change + 3 closed groups), adding another line to the phone hero or last-change card could push it near `1850px` (`2.5` screens).

## Next ready item

Claude review of `a3b7851..HEAD` on `ui/models-loop` before merging or pushing. Optional follow-ups: clear `self.job` on `web/tuneup.py` `undo()` so reloading `/tuneup` after undo returns straight to setup, include `no_reply` directly in `score_history.report()`, and spot-check `/models` and `/tuneup` in Firefox and on iPhone Safari.

## Review by Claude (December 27, 2026)

Checked against today's real saved scores and experiment records, which stay out of the repo. Fixed in the review commit:

- **"Present setup" was not the present setup.** The page used those words for the setup of a test's newest run. Most tests were last run at 8,192 tokens and the model now has 16,384. It now says "its newest setup", and on desktop a weak test lists what changed since that run.
- **New rule, after "no saved scores":** when a weak test that can be started was last run with other settings, suggest running it again. The "more room" rule no longer uses a score made with a different room to answer. The rules after it move down by one.
- **Who made a change.** The check looked for an event by Argos that names the run. Real records never have one, and a baseline run could have matched it wrongly. The page now links an experiment only through its challenger run, and names a proposer only when the experiment's own hypothesis does. Real records leave the proposer out, and the page says so.
- **What changed last** was ordered by the newest run, so running an old setup again made it look new. It is now ordered by the first run of each setup. The heading was "What was tried last", but going back to old settings is also a change.
- **Refreshing.** The links were rebuilt every 30 seconds, which took keyboard focus away. Scores were never read again after a test ended, and a finished Tune-up test stayed "running". All three are fixed.
- **"Run it again"** went to the same address as "See score history". It now opens the question on that page (`/tests?test=…&again=1`). Only the owner's answer starts a test, and a reload does not ask again.
- The menu check in `smoke-places-browser.mjs` read the menu before it was drawn, which caused the failure that passed on a second run. It now waits, and still requires exactly one marked place.

Not checked: Firefox, a real phone, or a real test started from the new link.
