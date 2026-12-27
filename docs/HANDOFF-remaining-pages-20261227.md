# Handoff: Remaining pages redesign (2026-12-27)

Branch: `ui/remaining-pages` (cut from `origin/main` at `3634aaa`).  
Worktree: round-two isolated worktree (nothing pushed, no PR opened, main checkout untouched).  
Author: coding agent (implementing the owner's round-two redesign brief).  
Reviewer: Claude (pending review before anything is pushed).

## Commits on this branch

1. `d265f7a` — `Bring Settings page in line with Home, Play and Models`
2. `1b709fc` — `Bring Archive search and Archive map in line with Home, Play and Models`
3. `75dc984` — `Bring Phone controls page in line with Home, Play and Models`
4. `24da152` — `Style Archive search results and empty-state buttons`
5. `3b64d72` — `Fold older and repeated items on Compare models and Practice runs`
6. `fd0c0a8` — `Bring Guided missions in line with Home, Play and Models`
7. `22dbb33` — `Keep Archive map title on desktop and extend browser smoke`

## What changed on each page

### 1. Settings (`/settings`)
- Files: `runtime/argoslive/web/server.py`, `runtime/argoslive/web/static/index.html`, `runtime/argoslive/web/static/app.js`, `runtime/argoslive/web/static/workspace.css`, `runtime/argoslive/web/static/workspace.js`, `runtime/argoslive/web/static/places.css`, `tests/test-assistant-ui.mjs`.
- `server.py` injects `places.css` only when `path == '/settings'`.
- Added visible `<header id="settings-header">` with `<h1>Settings</h1>` and `#settings-answer` (hidden on `/` via `workspace.css`).
- `#settings-answer` observes `#assistant-chat-state` and `argos-activity` using `friendlyModel()` plus the exact tag, so the opening sentence never contradicts `Assistant setup needed` (for example, `"Chat Model (chat-model:30b) is configured for chat, but chat setup is not finished yet."`).
- Reordered sections in DOM and Tab order: Assistant → Models → Where your data lives → Extra capabilities → Your computer.
- Wrapped reboot check/storage choice (`#settings-storage-details`), capabilities (`#settings-capabilities-details`), and hardware (`#settings-hardware-details`) in `<details open>` collapsed only on `body[data-view="settings"]` with live item counts (`Show extra capabilities (10)`, `Show computer details (8)`).
- Styled `body[data-view="settings"]` in `places.css` to match Home, Play and Models (flat `#070d15`/`#101d2b`, serif headings, amber `#f2b45a` accent, `>= 44px` buttons, hidden duplicate `.models-back-link`).
- Replaced `"warm-up reply verified"` / `"passed its warm-up reply"` / `"Warm-up confirms one local reply"` in `app.js` and `tests/test-assistant-ui.mjs` with `"first reply checked"` / `"answered its first reply check"` / `"That confirms one local reply"`. Left `"Cancel warm-up"` untouched because `scripts/smoke-assistant-trial.mjs` checks it.
- Before → after checklist: Assistant start/stop/model selection/readiness (visible first), Models get/remove/switch/rollback (visible second), storage/reboot choice (folded under Where your data lives), extra capabilities (folded with count), hardware details (folded with count). All controls, warnings, and confirmations preserved.
- Measured height (synthetic fixture): `3.2` desktop screens (`1280×860`), down from `4.5`.

### 2. Archive search (`/archive`) and Archive map (`/atlas`)
- Files: `runtime/argoslive/web/static/archive.html`, `archive.css`, `archive.js`, `atlas.html`, `atlas.css`, `atlas.js`, `workspace.js`.
- `/archive`: aligned title, `<h1>`, and breadcrumb to `Archive search`; removed duplicate header bar, slogan heading, uppercase eyebrows, teal glow, and grid background; placed search box first; added `#archive-answer` in `applyStatus()` saying plainly when the archive drive is disconnected and what to do; folded `"Ways to browse this archive"` into a closed `<details class="adv-details">`.
- Kept all IDs, `referrerpolicy="no-referrer"`, `<meta name="referrer" content="no-referrer">`, 7 topic chips, Kiwix search/language controls, article attribution/truncation/close buttons, and `"Offline Knowledge Archive"` footer text required by `tests/test_archive_page.py`.
- Follow-up fix `24da152`: styled rendered result cards and empty-state controls (`.empty-state`, `.empty-state-actions`, `.secondary-action`, `.clear-btn`, `.result-title`, `.result-title button`, `.result-arrow`, `.tag`, `.source-grid`, `.source-grid code`) with `>= 44px` targets and `>= 13px` labels. Verified visually in both unavailable and populated-result states.
- `/atlas`: aligned title, `<h1>`, and breadcrumb to `Archive map`; removed old header/eyebrow/glow/grid styling and `<13px` text; put `#status` directly under `<h1>`; updated unmounted/error text in `atlas.js` to say `"this computer"` instead of a hardcoded hostname.
- Fixed a real desktop bug found by the extended browser smoke: `workspace.js` was overwriting `/atlas`'s title and breadcrumb with `"Archive search"` on desktop. `nameAdvancedPage()` now keeps `"Archive map"` when `window.location.pathname === '/atlas'`.
- Before → after checklist: search form, Kiwix full-text link and language picker, archive/index/Kiwix/vector status, 7 topic chips, curated guide results with source/license/path attribution and missing-attribution warnings, article reader with close/truncation notice, Archive map link, browsing tips (folded). All preserved.

### 3. Phone controls (`/controls`)
- Files: `runtime/argoslive/web/static/controls.html`, `controls.css`, `controls.js`.
- Dropped the `"Argos Live"` header line above `<h1>`; switched from `monitor.css` + `navigation.css` to `workspace.css` + `places.css` + `controls.css`.
- Placed `#end` (`Disconnect`) in `.adv-head-actions`; used `.adv-answer` for `#session`; wrapped `#code` in `#code-wrap` with serif amber digits.
- Fixed `<a href="/">Live feed</a>` to `<a href="/watch">Live tests</a>`.
- Replaced `"Shakedown"` / `"lap"` / `"Live feed"` with plain words (`Test`, `Test size`, `Start test`, `Recover test on desktop`, `Live tests`).
- Uses `friendlyModel()` with exact tag in `#phone-model` and chat thread.
- Preserved pairing, security headers, and read-only boundaries (`X-Argos-Phone`, `X-Phone-Key`, `redirect: 'error'`, `sessionStorage`).
- Checked visually in unpaired, waiting, paired, and expired states (`errors: []`, `over: 0`).

### 4. Shorter phone pages: Compare models (`/arena`) and Practice runs (`/practice`)
- Files: `runtime/argoslive/web/static/places.css`, `arena.html`, `arena.css`, `arena.js`, `practice.html`, `practice.css`, `practice.js`.
- Extended `places.css` with shared `.adv-details.adv-fold`, `.adv-summary-label`, `.adv-summary-meta`, `.adv-model-stack`, and `.adv-model-tag` instead of duplicating them in page stylesheets.
- **Compare models (`/arena`):**
  - Sorted `active` runs descending by `updated` before deciding newest vs older (and noted when update times are absent).
  - Keeps running runs (or newest 2 on phones / 3–6 on desktop when idle) visible under `Latest activity`; folds remaining runs into closed `<details id="live-older-fold">` with counts of older runs plus any critical flags, run issues, and incomplete runs.
  - Wraps `Before and after` (`#comparisons-fold`) so it starts closed on phones (`<= 780px`) and open on desktop, showing pair count plus critical and `"not comparable"` badges in the summary.
  - Keeps the first 4 test rows visible in `All tests` on phones (`<= 780px`) and folds the rest into `#matrix-more-fold` (auto-opening if the selected suite is inside it) with critical, issue, and mixed-setting badges.
  - Wraps `Detailed model cards` (`#scores-cards-fold`) so it starts closed on phones when `>= 2` models are shown in the side-by-side summary table above it (stays open for single-model suites), with critical, safety, and issue badges.
  - Preserves user open/close toggles across refresh using a `data-syncing` guard so programmatic `.open` updates do not overwrite user state.
  - Shows `friendlyModel()` with exact tag beneath it on raw `provider/model:tag` identifiers across activity cards, repeat pairs, suite summary table, and detail cards; shows friendly names in `#model-legend` (exact tag in `title`). Formats slug-style suite titles via `formatSuiteTitle()`.
  - Changed `"Inspect follow-up suite ↓"` from legacy `.btn` (31px) to `.adv-btn` (>= 44px), and fixed `"1 incomplete run has had..."` singular/plural grammar.
  - Measured on a heavy synthetic mock (36 active runs + 1 replaced, 12 suites, 3 raw-tag models, 4 repeat pairs, critical/safety/issue/incomplete flags): **`3.57` phone screens** at `390×844` (owner's un-folded baseline was `8.7`), `over: 0`, `tiny: 1`, `small: 1`, `errors: []`.
- **Practice runs (`/practice`):**
  - Sorted `live.runs` with running queues first and ascending `updated_age_s` (newest first). Keeps running queues (or newest 1 on phone / 2 on desktop when idle) visible; folds older queues into `#live-older-fold` with counts of routing violations, step errors, and stale queues (proper singular/plural grammar).
  - Wraps `Other test sets by model` (`#suites-panel`) so it starts closed on phones (`<= 780px`) and open on desktop, showing row count plus critical and timeout/run-failure badges.
  - Sorted `runs` descending by `recorded` before splitting `Run history`: shows newest 4 on phones (6 on desktop) and folds older runs into `#history-older-fold` with critical-failure count badge.
  - Added tagged count to `Types of mistakes` summary (`24 tagged across 14 runs`).
  - Made mobile `Run history` rows tighter by putting review/offline tags on a full-width row underneath rather than stacking into the Date column.
  - Uses `friendlyModel()` with exact tag beneath it for raw `provider/model:tag` names and `formatSuiteTitle()` for slug-style suite names.
  - Measured on a heavy synthetic mock (14 runs, 12 suite rows, 6 live queues, 3 raw-tag models, critical failures, routing violations, step errors, stale queues): **`3.29` phone screens** at `390×844` (owner's un-folded baseline was `7.2`), `over: 0`, `tiny: 1`, `small: 1`, `errors: []`.
- Before → after checklist: nothing removed on either page. Every older run, queue, repeat pair, suite row, matrix row, card, critical flag, warning, caveat, and exact ID remains present either directly or inside a labeled `<details>`.

### 5. Guided missions (`/`, opened as `/#mission`)
- Files: `runtime/argoslive/web/static/index.html`, `runtime/argoslive/web/static/style.css`, `scripts/smoke-journey-browser.mjs`.
- Looks and words only: no new event handlers, no changed `id`s, no changed confirmation order, no edits to `app.js`.
- Changed `<h1>` from `"Mission control"` to `"Guided missions"` to match the menu name (`Models › Guided missions`). Updated `scripts/smoke-journey-browser.mjs:47` from `'Mission control'` to `'Guided missions'` while keeping the assertion.
- Removed the duplicate `"Flight Deck ↗"` pill button from the header (kept `.setup-link`, which `smoke-mission-focus.mjs` clicks).
- Converted `"OPTIONAL PRACTICE TRIAL..."` kicker to sentence case, and updated `"Mission Control"` / `"Shakedown"` in `.lab-nav` to `"Guided missions"` / `"Run a test"`.
- Appended calm `body:not([data-view="settings"])` styles to `style.css` matching `places.css` (flat `#070d15`/`#101d2b`/`#0a1420`, serif headings, amber `#f2b45a` primary buttons/links/focus ring, outlined secondary buttons, neutralized uppercase/small-caps labels, `>= 13px` labels on main flow, `>= 44px` button height, zero cyan glow shadows). Preserved `#cc-next` grid responsiveness and `.ssh-recovery-card` state rules.
- Visually inspected `d-home-mission.png`, `d-home-improve-title.png`, `work/journey-first-trial.png`, `work/dashboard-home-ready-desktop.png`, and `work/dashboard-home-ready-phone.png`.

### Browser smoke extension
- File: `scripts/smoke-places-browser.mjs`.
- Extended `advanced` to check `/settings` (desktop), `/archive` (desktop), `/atlas` (desktop and phone), `/controls` (phone), and `/#mission` (desktop): verifies single visible `<h1>`, matching menu name/title (for all except `/` as noted below), and `360px` fit with zero horizontal overflow.

## What was left alone and why

- **`/deck` (Flight deck) and `prototype.html`:** Explicitly excluded by the brief until the owner decides whether to keep them.
- **`<title>Mission control · Argos Live</title>` on `/`:** Kept intentionally because `scripts/qemu-managed-check.py:314` (`LAB_TITLE`), `tests/test_qemu_private_diagnostics.py:242-248,283`, and `workspace.js` rely on that exact window title to recognize the main page during image startup checks.
- **Pre-existing server name in `archive.js` (`describeArchiveStatus()`):** Left untouched so the VM-evaluated slice tested by `tests/test-archive-atlas-ui.mjs` stays unchanged.
- **Shared shell minor metrics:** Every mobile page reports `tiny: 1` from the shared bottom-nav health label in `workspace.css` (`12px`), and every Advanced page reports `small: 1` from `#argos-trail a` (`41px` height from `padding: 10px 0` in `workspace.css`). The collapsed desktop activity strip on `/` accounts for the `tiny: 6` / `small: 3` reported on `/#mission` and `/#improve-title` in `take-shots.mjs`. Shared `workspace.css` was left untouched here to stay scoped to the pages in this round.
- **`/#improve-title` length (`6.7` desktop screens in `take-shots.mjs`):** Restyled calmly via `style.css` without restructuring `index.html`/`app.js`.

## Checks run and real results

### Python unit tests (`PYTHONPATH=runtime;tests`)
- `py -3.14 -m unittest test_play test_archive_page test_workspace test_remote_monitor test_qemu_private_diagnostics -v`
  → `Ran 63 tests in 7.616s — OK (skipped=3)` (the 3 skipped tests are `'Owner-only Linux diagnostic reads'`).

### Node unit tests
- `node --test tests/test-assistant-ui.mjs tests/test-archive-atlas-ui.mjs tests/test-workspace-format.mjs tests/test-arena-ui.mjs`
  → `ℹ tests 23 | ℹ pass 23 | ℹ fail 0` (note: `test-workspace-format.mjs` also re-ran after the `workspace.js` `/atlas` fix → `4/4 pass`).

### Browser smoke tests (Chromium proxy; `ARGOS_PYTHON` set to `py -3.14` executable; at most 3 concurrent)
- `node scripts/smoke-mission-first.mjs` → PASS (all checks including `320px` overflow, Watch `<= 160px`, Storage `<= 150px`/`<= 300px`).
- `node scripts/smoke-mission-focus.mjs` → PASS (`1m6s`).
- `node scripts/smoke-assistant-trial.mjs` → PASS (`29s`).
- `node scripts/smoke-journey-browser.mjs` → PASS (`26s`).
- `node scripts/smoke-proctor-match.mjs` → PASS (`52` checks, `1m5s`).
- `node scripts/smoke-dashboard-browser.mjs` → PASS (`30s`).
- `node scripts/smoke-exam-room-browser.mjs` → PASS (`19/19` checks).
- `node scripts/smoke-places-browser.mjs` (extended) → PASS (`11s`).
  - First run caught `desktop /atlas does not use its menu name`, fixed in `workspace.js`, re-run passed.

### Screenshots (`../ui-round2-shots/after/`, outside repo)
- `node ../ui-round2-shots/take-shots.mjs ../ui-round2-shots/after`:
  - `d /settings 200 {"title":"Settings · Argos Live","h1":"Settings","over":0,"screens":3.2,"small":1,"tiny":0}`
  - `d /#mission 200 {"title":"Mission control · Argos Live","h1":"Guided missions","over":0,"screens":1,"small":3,"tiny":6}`
  - `d /archive 200 {"title":"Archive search · Argos Live","h1":"Archive search","over":0,"screens":1.2,"small":2,"tiny":0}`
  - `d /models 200 {"title":"Models · Argos Live","h1":"Models","over":0,"screens":1.3,"small":2,"tiny":0}`
  - `m /controls 200 {"title":"Phone controls · Argos Live","h1":"Phone controls","over":0,"screens":1,"small":1,"tiny":1}`
  - `m /atlas 200 {"title":"Archive map · Argos Live","h1":"Archive map","over":0,"screens":1,"small":1,"tiny":1}`
  - `m /models 200 {"title":"Models · Argos Live","h1":"Models","over":0,"screens":1.9,"small":1,"tiny":1}`
  - `m /arena 200 {"title":"Compare models · Argos Live","h1":"Compare models","over":0,"screens":1.7,"small":1,"tiny":1}`
  - `m /practice 200 {"title":"Practice runs · Argos Live","h1":"Practice runs","over":0,"screens":1.2,"small":1,"tiny":1}`
  - `d /deck 200 {"title":"Flight deck · Argos Live","h1":"Ready to chat","over":0,"screens":2.3,"small":4,"tiny":99}` (untouched)
  - `d /#improve-title 200 {"title":"Mission control · Argos Live","h1":"Guided missions","over":0,"screens":6.7,"small":3,"tiny":6}`
  - `m /deck 200 {"title":"Flight deck · Argos Live","h1":"Ready to chat","over":0,"screens":4.5,"small":1,"tiny":96}` (untouched)
- Additional populated Playwright captures inspected: `d-archive-data.png`, `d-archive-results.png`, `m-arena-heavy.png`, `m-practice-heavy.png`, `d-arena-heavy.png`, `d-practice-heavy.png`, `m-controls-{unpaired,waiting,paired,expired}.png`, and smoke screenshots `work/journey-first-trial.png`, `work/dashboard-home-ready-{desktop,phone}.png`.
- Privacy scan across added non-doc lines in `git diff origin/main..HEAD` found no hostnames, local paths, email addresses, or real tokens (only `@media` rules and the `__SESSION_TOKEN__` placeholder).

## Remaining uncertainty

- **Real owner data heights on `/arena` and `/practice`:** Heavy synthetic mocks measured `3.57` and `3.29` screens at `390×844` (`4.46` and `4.37` at `360×740`), but real review notes, longer run IDs, or many simultaneous active runs could add vertical height. Spot-check on the owner's machine after review.
- **Browser parity:** All browser checks ran in headless Chromium; Firefox and real iPhone Safari rendering (especially fixed bottom navigation and `<details>` marker alignment) still need a live check.
- **Shared shell sizes:** Raising `.argos-health .argos-workspace-label` to `13px` and `#argos-trail a` to `>= 44px` height in `workspace.css` is a good small follow-up if zero `tiny`/`small` counts are desired across all pages.
- **Unfinished decision:** Owner still needs to decide whether to keep, redesign, or remove `/deck` (Flight deck) and `prototype.html`.

## Next ready item

Claude review of `ui/remaining-pages` (`origin/main..HEAD`) before merging or pushing, followed by a quick live check on desktop Firefox and iPhone Safari with the owner's real `/arena` and `/practice` records.
