# Handoff: Score history and round-two follow-ups (2026-12-27)

Branch: `ui/score-history` (contains round two plus `7dbf9f9` `Add a read-only score history from saved runs`).  
Worktree: round-three isolated worktree (nothing pushed, no PR opened, main checkout untouched).  
Author: coding agent (implementing the owner's round-three brief).  
Reviewer: Claude (pending review before anything is pushed).

## Commits in this round

1. `b15e5f7` — `Add Score history to Test results and link from Models`
2. `23bf8ae` — `Expose read-only score history on phone server and extend smoke`
3. `9143761` — `Apply all seven Settings review items`
4. `92b61b3` — `Fix shared nav sizes, Improve breadcrumb, and Archive notice`
5. `269d5a4` — `Update Improve breadcrumb check in dashboard smoke`

## What changed

### 1. Score history first on Test results (`/tests`) and link from Models
- Files: `runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.css`, `runtime/argoslive/web/static/tests.js`, `runtime/argoslive/web/static/models.html`, `runtime/argoslive/web/static/models.js`.
- Placed `<section id="score-history">` first under the `Test results` heading; moved the existing 30-question `#harder-practice` panel into a closed `<details id="hp-disclosure" class="adv-details">` right below it (preserving `id="harder-practice"` before `id="visuals"` and `id="spotlight"` as required by `tests/test_harder_practice_ui.py`), with Qwen4 comparison reports folded below that.
- **No changes to `score_history.py`**, scoring, evaluation, or data counts. All new CSS selectors are scoped with `body.hp-tests-page` to satisfy `tests/test_harder_practice_ui.py`.
- **Headline sentence:** Opens on the current test whose newest run is most recent (for the chat model when available, normalized without leading `ollama/`, falling back to `lines[0].model`). Computes the headline directly from `points` and checks timestamp ordering before writing `"latest run"`. Handles single-run tests cleanly (`"Mission ops: 38 of 40 on the only saved run."`).
- **Inline SVG chart (no library, real SVG text):** Runs left to right, y-axis `0..total`, one dot per run, light stretch bands covering lowest to highest score (with subtle hue plus verdict wording), connecting line within each stretch, dashed vertical setup-change lines, and plain-word boundary labels (`Answer limit X → Y tokens`, `Context X → Y tokens`, `Thinking on/off`, `Temperature`, `New instructions`, `Different model file`, `Other settings`, with `null` rendered as `"not recorded"` and never `"0"`). Non-overlapping two-lane label placement falls back to `S<k>` matching the stretch list (with full text in `<title>`) when stretches are dense.
- **Single run and 184 runs:** Single run centers the dot with score label positioned cleanly below when near the top of the plot (`d-tests-1run.png`). Tests with `> 30` runs widen inside `.sh-chart-scroll` (`overflow-x: auto`) and auto-scroll right to the newest runs (`grid-template-columns: minmax(0, 1fr)` on `.sh-main` prevents grid expansion), keeping `over: 0` at `1280×900`, `390×844`, and `360×740`.
- **Point inspection (hover, tap, and keyboard):** Roving `tabindex` on dots with `ArrowLeft`/`ArrowRight`/`ArrowUp`/`ArrowDown`/`Home`/`End`/`Enter`/`Space`, plus `← Older` / `Newer →` 44px buttons. Shows run number, score and percentage, date in the viewer's own time zone, stretch verdict, and all recorded settings (`not recorded` when `null`). Chart carries `role="img"`, `aria-label`, `<desc>`, and `aria-describedby="sh-stretches-title"`.
- **Stretches list (newest first):** Uses the exact required verdict phrases (`Every run after scored higher`, `Every run after scored lower`, `Scores overlap`, `Too few runs to tell`, `First runs saved`). Shows all changes per boundary, adds `"More than one thing changed"` when `changes.length >= 2`, never claims a change caused/helped/hurt/improved a score, folds older stretches beyond the newest 5 with higher/lower badge counts, and prints `left_out` counts plus `data.limitations` verbatim in 13px text.
- **Test picker:** Groups current assistant test versions into `Room to improve` (newest run `< 90%`) and `Near the top` (`>= 90%`), each with friendly name, version, run count, newest score, and inline SVG sparkline. Includes a model menu when `> 1` model is present (friendly name + exact tag). Folds older versions and `model-only` lines into a closed `<details>` with count (opens automatically if selected).
- **Empty, loading, and error states:** Clear messages with `Try again` and `Go to Run a test` (desktop).
- **Existing question list overlap fix:** Changed `.hp-task-list` in `tests.css` from shrinking flex column to `display: grid; gap: 8px; align-content: start;` and added `flex: 0 0 auto` on `.hp-root .hp-task-row`. Verified visually in `d-tests-hp-list.png` — names show their second line and score badges no longer overlap rows below.
- **Models link:** Added `"See score history"` (`#to-score-history`) right beneath the tested-model duty section on `/models`.

### 2. Read-only `/api/score-history` on the phone server
- Files: `runtime/argoslive/web/remote_monitor.py`, `tests/test_remote_monitor.py`, `scripts/serve-places-fixture.py`, `scripts/smoke-places-browser.mjs`.
- Added GET-only `/api/score-history` right next to `/api/tests` in `RemoteMonitorHandler` (behind the existing `self.authorized()` check and `parsed.query` rejection). Fails closed with `503` if `self.server.store` is missing. Access controls, CSP, Host/Origin, and `Tailscale-User-Login` checks are unchanged.
- Extended `tests/test_remote_monitor.py` to test `/api/score-history`: 403 without login, 200 with login and schema `argos-score-history/1`, 400 with query parameters, 405 on POST.
- Added synthetic saved ability runs (`long-jobs` and `quick`, covering all five verdicts and a two-change boundary) to `scripts/serve-places-fixture.py` (shared by desktop and phone servers).
- Extended `scripts/smoke-places-browser.mjs` to check the headline sentence, all five exact verdict strings, `"More than one thing changed"`, picking another test, keyboard `ArrowLeft` updating `#sh-point-detail`, phone `/tests` at `360px`, and the `"See score history"` link on `/models`.

### 3. Settings review items (all 7 from `ui-remaining-REVIEW.md`)
- Files: `runtime/argoslive/web/static/index.html`, `runtime/argoslive/web/static/app.js`, `runtime/argoslive/web/static/workspace.js`, `runtime/argoslive/web/static/places.css`.
1. Moved `Downloaded models` and `Downloads in progress` ahead of `Curated upgrade candidates`, and wrapped `Curated upgrade candidates` in `<details id="settings-curated-details" class="settings-fold" open>` collapsed on `/settings` with live count (`Curated upgrade candidates (5)`).
2. Added `None yet.` notes (`#installed-models-empty`, `#model-jobs-empty`) toggled via `syncEmptyHeading()` so neither heading is left bare when empty, loading, or unavailable.
3. Removed `"At most three "` from the curated candidates description.
4. Added `modelCard()` in `app.js` using `friendlyModel()` for bundled, installed, job, catalog, and curated model cards, with the exact tag in 13px `.model-card-tag` underneath.
5. Removed `"(collapsed by default)"` from the `Compatibility & specialist models` summary.
6. Adjusted `body[data-view="settings"] .card p` (`margin: 6px 0 0`) and `.model-card-tag` (`margin: 0 0 6px`) so vertical spacing inside model cards is balanced.
7. Updated `focusSection()` in `app.js` to open ancestor `<details>` of both `target` and `control` plus the matching Settings fold (`settings-storage-details`, `settings-capabilities-details`, `settings-hardware-details`), and added hash-based fold opening in `workspace.js`.

### 4. Small shared fixes
- Files: `runtime/argoslive/web/static/workspace.css`, `runtime/argoslive/web/static/workspace.js`, `runtime/argoslive/web/static/archive.js`, `tests/test-archive-atlas-ui.mjs`.
- Raised `#argos-trail a` to `min-height: 44px` (`display: inline-flex; align-items: center; padding: 0;`) and phone bottom-bar `.argos-health .argos-workspace-label` to `13px` in `workspace.css`.
- Made `/#improve-title` breadcrumb report `Guided missions` in `workspace.js` so it matches the page's `<h1>Guided missions</h1>` without changing `<title>`, IDs, or handlers.
- Replaced the hardcoded server name in `archive.js` (`describeArchiveStatus()`) with `"this computer"`, and hid the duplicate `#archive-state-note` sentence when both guides and Kiwix are down and the drive is not mounted so the disconnected message appears once (in `#archive-answer`). Updated `tests/test-archive-atlas-ui.mjs` to assert `"this computer"` while keeping the existing check.

## Before and after summary

- **`/tests`:** Before — Harder practice panel first, question rows shrinking/overlapping at desktop width, no score-history view. After — Score history leads with headline sentence, stretch-banded SVG chart, interactive run details, newest-first stretch list with exact verdicts, grouped sparkline picker, and folded Harder practice set with fixed non-overlapping rows.
- **`/models`:** Added `"See score history"` link beside the tested-model scores.
- **Phone API:** Added read-only GET `/api/score-history` with the same login check as `/api/tests`.
- **`/settings`:** All seven review polish items resolved (`d-settings-review.png`).
- **Shared chrome & `/archive`:** `#argos-trail a` = `44px`, phone bottom health label = `13px` (`tiny: 0` on phone `/tests`), `/#improve-title` breadcrumb = `Guided missions`, `/archive` disconnected notice shown once as `"this computer"`.

## What was left alone and why

- **`/deck` (Flight deck) and `prototype.html`:** Explicitly excluded by the brief.
- **`<title>Mission control · Argos Live</title>` on `/`:** Kept intact for the image startup window-title check.
- **`runtime/argoslive/score_history.py`:** Unchanged per brief.
- **`#tests-answer` copy on `/tests`:** Existing `initHarderPractice()` subtitle was kept intact so Harder practice behavior stays unchanged.

## Checks run and real results

### Python unit tests (`PYTHONPATH=runtime;tests`)
- `py -3.14 -m unittest test_score_history test_harder_practice_ui test_workspace test_remote_monitor test_archive_page test_play test_qemu_private_diagnostics -v`
  → `Ran 76 tests in 10.816s — OK (skipped=3)` (the 3 skipped tests are `'Owner-only Linux diagnostic reads'`).

### Node unit tests
- `node --test tests/test-assistant-ui.mjs tests/test-archive-atlas-ui.mjs tests/test-workspace-format.mjs tests/test-arena-ui.mjs`
  → `ℹ tests 23 | ℹ pass 23 | ℹ fail 0`.

### Browser smoke tests (Chromium proxy; `<= 3` concurrent)
- `node scripts/smoke-places-browser.mjs` → PASS (`11s`). Covers desktop & phone Score history, headline sentence, all five exact verdicts, two-change boundary, picking another test, keyboard `ArrowLeft`, Models `"See score history"` link, `360px` fit, plus all round-two pages.
- `node scripts/smoke-journey-browser.mjs` → PASS (`26s`).
- `node scripts/smoke-dashboard-browser.mjs` → first re-run caught old `'Self-improvement'` breadcrumb expectation at line 696; updated to `'Guided missions'` while keeping the `#workbench` open check (`269d5a4`), re-run → PASS (`30s`).

### Screenshots inspected (outside repo, `work/ui-round3-data/after/`)
- `/tests` with the owner's real score history (no run IDs copied into the repo): `d-tests-real.png` (`over: 0`, `tiny: 0`, `small: 1` before Job 4), `m-tests-real.png` (`over: 0`), `m360-tests-real.png` (`over: 0`), `d-tests-184.png` (`over: 0`, `scrollW: 1190`, `clientW: 624`, scrolled right), `m-tests-184.png` (`over: 0`, `scrollW: 1190`, `clientW: 322`, scrolled right), `m360-tests-184.png` (`over: 0`), `d-tests-1run.png` (`over: 0`, label clear below dot), `d-tests-empty.png` (`over: 0`), `m-tests-error.png` (`over: 0`), and `d-tests-hp-list.png` (question rows show full second line and non-overlapping badges).
- First capture caught `over: 534` on `d-tests-184` (implicit grid track), touching boundary labels on `m-tests-real`, and label-on-dot in `d-tests-1run`. All three were fixed, re-captured, and re-inspected.
- Settings review capture `d-settings-review.png`: verified `curatedClosed: true`, `curatedLabel: "Curated upgrade candidates (5)"`, `jobsEmpty: "None yet."`, `storageOpened: true`.
- Shared-fixes verification: `/#improve-title` (`h1: "Guided missions"`, `trail: "Guided missions"`, `trailLinkH: 44`, `over: 0`), `/archive` (`d-archive-fixed.png`, `stateNoteHidden: true`, `hasToronado: false`, `trailLinkH: 44`, `over: 0`), phone `360×740` `/tests` (`healthFont: "13px"`, `trailLinkH: 44`, `over: 0`, `tiny: 0`).
- Privacy scan across `git diff 7dbf9f9 -- ':(exclude)docs/*'` returned zero matches for hostnames, local paths, email addresses, or tokens.

## Remaining uncertainty & data observations

- **Data left out on the owner's real score history:** `score_history.json` reported `19 incomplete`, `6 with a different question set`, and `13 unreadable` runs left out. Those counts are shown plainly beneath the stretches list; inspecting why 13 runs were unreadable is out of scope here (no changes made to `score_history.py`).
- **Browser parity:** Verified in headless Chromium only; desktop Firefox and iPhone Safari rendering (especially SVG scroll inertia and fixed bottom navigation) still warrant a quick live check.
- **Unfinished decision:** `/deck` and `prototype.html` remain untouched pending the owner's decision.

## Next ready item

Claude review of `ui/score-history` (`7dbf9f9..HEAD`) before merging or pushing, then a live spot-check of `/tests` (Score history) on desktop Firefox and iPhone Safari.

## Review by Claude (2026-12-27)

Accepted, with these corrections:
- When a setup changed in more than one way, the page now also names the newest earlier setup that differs in exactly one thing, with all of its runs. `score_history.py` works it out and the tests cover it. It still never names a cause.
- `tests.js` contained the session token placeholder, which `tests/test_dashboard.py` forbids in a served script. That test was not in the list of checks above; run every test that requests a file you changed.
- "Stretch" became "setup" in everything the owner reads.
- The harder-practice sentence moved into its own fold, so one sentence leads the page.
- On a phone the run details use two columns, and "Choose another test" jumps to the list.

Checked: all 186 Python test files (one failure, the placeholder above, fixed and rerun), the Node tests (four failures in `test-model-download-status.mjs`, first caught by CI: the tests were updated for the new cards, and an unread model list is no longer called empty; `test-improvement-plugin.mjs` needs a package missing here and runs in CI), and the eight browser checks that open these pages. Viewed on desktop and phone sizes with real saved scores. Not checked: Firefox and a real iPhone.
