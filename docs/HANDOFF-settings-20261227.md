# Handoff: Settings redesign (Round 13)

Branch: `ui/settings` (base `90b1af8`, worktree `work/settings`)
Attributed to: coding agent (implementation and checks), following the Round 13 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `101c951` — `Make Settings assistant card show one clear state and main action` (`index.html`, `workspace.css`, `app.js`, `workspace.js`, `places.css`)
2. `47c2de5` — `Group Settings into five one-line sections and preserve view state` (`index.html`, `workspace.css`, `app.js`, `workspace.js`, `places.css`)
3. `b338fb8` — `Clarify Settings model actions and fold download card details` (`index.html`, `workspace.css`, `app.js`, `places.css`)
4. `825be42` — `Tighten Settings copy, use GB sizes and shared dates` (`index.html`, `workspace.css`, `app.js`, `places.css`)
5. `2d09786` — `Polish Settings states and add Round 13 browser checks` (`app.js`, `index.html`, `places.css`, `scripts/smoke-places-browser.mjs`)
6. This commit — `docs/HANDOFF-settings-20261227.md` (committed last as the completion signal).

All changes are scoped strictly to `body[data-view="settings"]` via `places.css`, `workspace.css` (`body:not([data-view="settings"])`), `setupSettingsView()` in `workspace.js`, and `isSettingsView()` guards in `app.js`. Zero Python files, server routes, request bodies, modal review contents/behaviors, or other views sharing `index.html` (`/#mission`, `/#improve-title`, `/#benchmarks-title`) were altered.

## What changed

### 1. The assistant, first and in one place
- Added `#settings-state-badge`, `#settings-models-line`, and `#settings-action-why` inside `#settings-assistant-card`, driven by `deriveSettingsAssistantState()` in `app.js` without changing `deriveAssistantState()`, `checkSelectionConfirmGuard()`, `formatSelectionDialogContent()`, or `modelSourceLabel()`.
- One plain state label agrees everywhere on the page (`Ready`, `Starting`, `Stopping`, `Stopped`, `Needs setup`, `Startup failed`, `Not answering`, `Switching model`, `Running a test`). Contradictory `/api/startup` `phase: 'ready'` data no longer displays `Ready.` or claims a model is configured when `/api/status` reports `not-configured` or is unreachable.
- Names the model that answers chat and the model used for tests (stated once when identical: `Chat and tests: Qwen3 (8b)`, or separately when different: `Chat: Chat Model (30b) · Tests: Qwen3.8 (27b)`).
- Shows one enabled primary button for what makes sense now (`Talk to Argos`, `Start Assistant`, or `Stop Assistant`, with `Stop Assistant` secondary while ready). Disabled buttons are never shown as the main action; `#settings-action-why` states why instead.
- `#startup-progress` is shown only while startup or stopping is actively in progress, and `#startup-controls` no longer renders an empty divider line when idle.

### 2. Five sections, one line each
- Wrapped `Assistant`, `Models`, `Storage`, `Extra capabilities`, and `Your computer` in single-line folded `<details class="settings-section-fold">` panels on `/settings` (kept unfolded/transparent on `/` via `workspace.css`). Folded height with 12 models installed is `860px` (`1.00` screen at `1280×860`, well under `1.3` screens / `1118px`).
- Closed summary lines report real data only and explicitly mark unknown parts:
  - `Assistant`: state and model line (or `full tags and startup details`).
  - `Models`: distinct local model count and total known GB size (saying `size unknown` / `(N sizes unknown)` whenever `catalog_manifest_match` is false or catalog data is absent), plus owner-action notices (`download running`, `1 failed download`, `1 interrupted download`, `1 paused download`, `switching model now`, `switch restored previous model`, `switch failed`, `storage needs attention`, `incomplete`, `unreadable`).
  - `Storage`: location kind, free space in GB (or `free space unknown`), encryption state (or `encryption unknown`), plus `lost at reboot`, `not confirmed yet`, `nearly full`, `reboot check needs attention`, or `Models drive missing or needs attention`.
  - `Extra capabilities`: real count from `/api/capabilities` (e.g., `4 optional · 2 need tools`).
  - `Your computer`: RAM and GPU with VRAM in GB (or `RAM unknown` / `GPU unknown`), plus `model service not answering` when Ollama is unreachable.
- Moved `#download-controls` and `#selection-controls` into an open `#settings-active-jobs` banner near the top strictly while a download or switch is active (moving nodes only when their parent changes so focus stays intact); returned them to `Models` otherwise. Hidden empty `#installed-models-heading`, `#model-jobs-heading`, and empty-state notes when a list is empty; renamed non-active `#model-jobs-heading` to `Recent downloads`.
- Preserved open folds (outer sections and per-card `<details data-fold-key>`), keyboard focus, and `window.scrollY` across `refreshLive`, `refreshModels`, `refreshStorage`, and `refresh`, and restored focus to the triggering button when review modals (`storage-review`, `download-review`, `selection-review`) close — even if a background poll rebuilt the list while the modal was open.
- Hash navigation for `#models-title`, `#storage-title`, `#capabilities-title`, `#hardware-title`, `#reboot-check`, and `#assistant-status` opens the matching folds in both `setupSettingsView()` and `focusSection()`.

### 3. Getting and changing models
- Added `#settings-models-actions` at the top of `Models` with `Change the chat model` (plus compact `#settings-switch-target` select when 2+ eligible local models exist), `Get a new model` (opens `#settings-curated-details`), and `All models →` linking to `/models`. `Change the chat model` invokes the existing `openSelectionReview()` modal with no rewired logic or request changes.
- Compacted download cards on `/settings` via `renderSettingsDownloadCard()` to lead with friendly name + role label, purpose (`rationale || description`), GB download size, `GPU` fit badge, and `Drive` fit badge (computed from real `/api/storage` or `/api/status` free bytes, or `Drive: unknown` when unavailable), with exact bytes, full tag, license, parameters, quantization, context length, and CPU/GPU estimates folded inside `Details`. Specialist models remain in `#catalog-panel` after `#settings-curated-details`.

### 4. Words, GB, dates, and `Verdana` width safety
- Shortened general baseline advice on `/settings` to one line linking to `Run a test` (`/shakedown`) and kept fit-estimate caveat once beside downloads.
- Formatted Settings sizes in decimal GB/MB/KB (converting `MiB/s` to `MB/s` using `1.048576` rather than relabeling), dates via `toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })`, and model names via `argos.friendlyModel` plus the tag suffix after `:` (so same-family models like `Qwen3 (8b)` vs `Qwen3 (14b)` stay distinct without opening `Full tag`).
- Kept desktop section titles on one line under `Verdana` (`flex: 0 0 195px`), capped `#settings-switch-target` width inside flex containers (`0` overflow at `390px`), and shortened `All installed models →` to `All models →` with tighter mobile button padding so `#settings-models-actions` stays within 2 rows at `390px` with `Verdana`.

## What was left alone and data gaps

- Zero changes to Python files, routes, request bodies, modal review texts, scoring, evaluation, campaign, or storage rules.
- **No per-model disk size on `/api/models`:** `present_models()` returns manifests and file presence without on-disk byte sizes. Settings computes known size from matching catalog entries (`catalog_manifest_match === true`) and honestly says `size unknown` for unmatched or uncatalogued models.
- **No `storage_free_bytes` on `/api/models`:** Drive fit on download cards reads real `free_bytes` from `/api/storage` (or `/api/status`) and says `Drive: unknown` when unavailable.
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` on `PATH`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  `FILES=187 PASSED=187 FAILED=0 TESTS=2065 SECS=77.4` (exit `0`).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Syntax:** `node --check` exited `0` on `runtime/argoslive/web/static/app.js`, `runtime/argoslive/web/static/workspace.js`, and `scripts/smoke-places-browser.mjs`.
- **Browser smoke suites (run after Python completed, max 3 at once):**
  - `node scripts/smoke-places-browser.mjs` — **PASS** (exit `0`, `2m9s`). Kept existing `settings()` check verbatim and added `settingsRound13()` obeying real Python shapes across: ready/starting/stopped/failed/setup-contradiction/offline, same vs different chat and test models, 0/1(unknown-size)/12 models (`height < 1118px`), download running/paused/failed/completed, switch running/rolled-back, storage unknown/encrypted/nearly-full/missing-drive, empty-heading suppression, hash links (`#models-title`, `#storage-title`, `#capabilities-title`, `#hardware-title`, `#reboot-check`), refresh keeping open fold/focus/scroll, twice-each action button Cancel returning focus with 0 POSTs, and same-origin `Verdana` width + 2-row-max checks at `1280` and `390`.
  - `node scripts/smoke-dashboard-browser.mjs` — **PASS** (exit `0`, `31s`).
  - `node scripts/smoke-assistant-trial.mjs` — **PASS** (exit `0`, `29s`).
  - `node scripts/smoke-mission-first.mjs` — **PASS** (exit `0`).
  - `node scripts/smoke-mission-focus.mjs` — **PASS** (exit `0`, `1m6s`).
  - `node scripts/smoke-proctor-match.mjs` — **PASS** (exit `0`, `1m5s`, `52` checks).
- **CSP, token, privacy, and Python-untouched scan (`git diff 90b1af8`):**
  `0` added `.style.`/`style=` hits, `0` added session token placeholders in JS, `0` privacy hits, `0` Python files changed.

## Screenshots inspected (outside repo in `work/ui-round13-data/after/`)

All 34 final captures (`17` states at `1280×860` and `390×740`, plus `Verdana` captures for `ready-12`) reported `over=0` and `errs=0`:
- Desktop folded (`1280×860`): `d-ready-12.png`, `d-ready-12-verdana.png`, `d-ready-diff-models.png`, `d-starting.png`, `d-stopped.png`, `d-failed.png`, `d-setup-needed.png`, `d-offline.png`, `d-download-failed-rollback.png`, `d-storage-issues.png`, `d-storage-unknown.png`, `d-storage-encrypted-full.png`, `d-models-zero.png`, `d-models-one-unknown.png` — all **`860px` (`1.00` screen)**.
- Desktop active banners: `d-switch-running.png` (`923px`, `1.07` screens), `d-download-running.png` (`995px`, `1.16` screens).
- Desktop expanded models: `d-ready-12-models-open.png` (`3484px`, `4.05` screens; single-row model action bar, distinct `Qwen3 (8b)` / `(14b)` / `(30b)` titles, `Details` folded).
- Narrow (`390×740`): `n-ready-12.png` / `n-ready-12-verdana.png` (`874px`, `1.18` screens), `n-starting.png` (`842px`), `n-stopped.png` (`875px`), `n-failed.png` / `n-setup-needed.png` (`911px`), `n-offline.png` (`935px`), `n-ready-diff-models.png` (`919px`), `n-download-failed-rollback.png` / `n-storage-unknown.png` (`895px`), `n-storage-issues.png` / `n-storage-encrypted-full.png` / `n-models-zero.png` / `n-models-one-unknown.png` (`874px`), `n-switch-running.png` (`1171px`), `n-download-running.png` (`1387px`), `n-ready-12-models-open.png` (`6877px`, `over=0`).

Visual inspection caught and led to fixes in `2d09786` for:
1. Empty horizontal divider line inside `#settings-assistant-card` from `#startup-controls` padding/border when idle.
2. Same-family models all reading `Qwen3` without their size suffix.
3. Contradictory `Chat and tests: Qwen3` under `Needs setup` and `Not answering` when `/api/startup` disagreed with `/api/status`.
4. `Startup failed` state badge saying `Needs setup` while the summary said `Startup failed`.
5. `Extra capabilities` wrapping onto two lines at `1280px` under `Verdana`.
6. `40px` horizontal overflow from `#settings-switch-target` at `390px` when `Models` was open, and `#settings-models-actions` wrapping to 3 rows under `Verdana` at `390px`.
7. Desktop `#settings-switch-target` pushing `Change the chat model` onto a second row instead of one crisp horizontal action bar.

(Chromium `fullPage: true` renders the `position: fixed` phone bottom nav bar mid-image in narrow captures; this is a normal capture artifact.)

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted feeds only; no real download, model switch, storage change, start/stop, or model call was executed.
- Firefox and physical narrow-window Edge/Safari rendering remain unchecked.
- Real live-system `/api/models` responses with non-catalog models or partial-download recovery should be spot-checked by the owner during normal desktop use.

## Next ready item

Claude review of `90b1af8..HEAD` on `ui/settings` before merging or pushing.

## Review and corrections (Claude, 2026-12-27)

The layout, the five folded sections and the refresh handling stayed as built. The page was then drawn with a real machine's model and storage data, which showed faults that the fixture could not.

Server (small, read-only views):
- `present_models()` compared stored manifests with the registry's exact bytes and counted a missing registry record as a missing model file. Ollama 0.40 rewrites manifests and lists such records, so models that worked were called incomplete and could not be chosen. It now uses the existing `check_local_manifest()` rule and ignores the two record types when it checks files. A switch still verifies every file's SHA256.
- Each installed model now has `size_bytes`, so the page shows a real total and no longer depends on the catalog.
- `/api/startup` has `chat_has_own_model`. When the main assistant has its own model setting, a switch changes the model used for tests and not chat. The button then says "Change the test model" and names the model that chat keeps. The brief was wrong to call it "Change the chat model" in every case.

Page:
- RAM and graphics memory were shown in decimal units, so a 24 GB card read 25.8 GB. Files and drives stay decimal.
- During first setup the page said "Needs setup" while setup was running.
- "Only one local model is ready to switch to" also appeared when there was none.
- Old, unreadable download records and failed downloads of a model that has since arrived kept the closed Models line amber. Both are left out of that line; the section still mentions records that need review.
- The model list was rebuilt at every refresh, and an open "Full tag" on a running download closed.
- Stop and Start follow the server's own rule again.
- "Nearly full" means under 20 GB or under 5%, not 10%. "Boot card" is now "Boot drive".
- The first section repeated the line above it. It is now "Assistant details".

Each has a check in `scripts/smoke-places-browser.mjs` or a unit test.

Checks after the corrections: 187 Python files, 2,067 tests, 0 failures. Node 95 of 96 (`typebox` is not installed here). Browser: places, dashboard, mission-first, mission-focus, assistant-trial and proctor-match pass. Not checked: Firefox, and a real switch, download, start or stop.
