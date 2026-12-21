# UI Review Handoff — 2026-12-20

- **Branch:** `feat/ui-review-neon` (cut from `origin/main` at `1e41f2b`)
- **Author / Proposer:** Coding agent (UI review pass)
- **Scope:** Desktop dashboard (`runtime/argoslive/web/`), phone workspace (`remote_monitor.py`, `phone_workspace.py`, `workspace.js`/`workspace.css`), Argos Library (`scripts/offline_archive/library/static/`), and Model Arena viewer (`scripts/model-arena/index.html`).
- **Viewports audited:** `390x844` (iPhone) and `1440x900` (Desktop), 20 pages × 2 viewports = 40 before/after screenshot pairs.

---

## Ranked Findings & Changes

### 1. [P0] Desktop navigation split-brain & unreachable pages
- **What hurt the user:** Desktop pages split between two different menus: `index.html`, `shakedown.html`, `monitor.html`, `tests.html`, `archive.html`, `atlas.html`, and `controls.html` rendered the legacy top bar (`navigation.js`), while `home.html`, `arena.html`, `evolution.html`, and `practice.html` rendered the left workspace sidebar (`workspace.js`). Navigating from `Home` (`/home`) to `Test lab` or `Archive` abruptly replaced the sidebar with the top bar and hid `Arena`, `Evolution`, and `Practice`. Conversely, `Evaluate` (`/shakedown`) was completely missing from `workspace.js`, and desktop `Watch` pointed to `/#watch` instead of `/monitor`.
- **Changed:**
  - `runtime/argoslive/web/server.py`: Swapped `/navigation.js` → `/workspace.js` and `/navigation.css` → `/workspace.css` when serving desktop HTML pages (matching `phone_workspace.py`, while keeping `/navigation.js` and `/navigation.css` served for standalone compatibility and tests).
  - `runtime/argoslive/web/static/workspace.js`: Added `evaluate` (`/shakedown`) to desktop routes, routed desktop `watch` to `/monitor`, updated `activeKey()` for `/shakedown` and `/monitor`, and aligned labels (`Test lab`, `Controls` on phone).

### 2. [P0] Dead end & visual disconnect in Model Arena (`/model-arena/`)
- **What hurt the user:** Model Arena is linked from Argos's phone menu (`More → Model Arena`) but had no link back to Argos (`/`), trapping mobile users in a dead end. Its palette (`#080e1c` with purple radial glow, light-cyan active pills), model colors, and 36px suite buttons also differed from Argos.
- **Changed:**
  - `scripts/model-arena/index.html`: Added a 44px `← Argos` back pill (`href="/"`) in the header, aligned surfaces/typography/accents with Argos's shared dark palette (`#070d15`, `#0e1824`, `#65d3c5`) and model identity colors (`#b996ff`, `#58e1cc`, `#f5b86e`), and raised suite tab buttons to `min-height: 44px` and small labels to `12px` (`0` small taps and `0` tiny text remaining). Preserved `SNAPSHOT` path resolution and read-only behavior.

### 3. [P0] Shakedown (`/shakedown`) broke dark mode under Light OS theme
- **What hurt the user:** `shakedown.css` included `@media (prefers-color-scheme: light)` with a white `#f4f7f8` canvas while every other Argos page and navigation rail is dark-only, producing a jarring white page beneath a dark nav bar on light-theme systems.
- **Changed:**
  - `runtime/argoslive/web/static/shakedown.css`: Standardized onto Argos's shared dark console tokens (`--argos-bg`, `--argos-panel`, `--argos-accent`) and raised buttons, selects, summaries, and back links to `min-height: 44px`.

### 4. [P1] Cramped phone bottom navigation bar & `More` popover (`workspace.css` / `workspace.js`)
- **What hurt the user:** On `390x844`, bottom nav labels and the `More` trigger used `9px` text, and the `More` popover inherited the narrow vertical stacked button layout (`138px` wide, `9px` labels) instead of a readable menu list, with no outside-click or `Escape` dismissal.
- **Changed:**
  - `runtime/argoslive/web/static/workspace.css`: Raised mobile bottom nav labels to `11px`, styled `.argos-workspace-secondary-links` as a `196px` popover with horizontal 44px rows and `13px` labels, and added `overflow-y: auto` on the desktop rail.
  - `runtime/argoslive/web/static/workspace.js`: Added outside-click and `Escape` dismissal for the mobile `More` popover.

### 5. [P1] Touch targets (< 44px), tiny text (< 12px), and mobile wrapping across Argos views
- **What hurt the user:** Multiple pages had sub-44px controls on phone and unreadable `9px–10px` labels; `tests.html` orphaned `No result` on a second line away from its swatch; `archive.css` left a stray dot on mobile when `.offline-mark` collapsed to `font-size: 0`; `atlas.html` used `|` instead of `·` in `<title>`.
- **Changed:**
  - `runtime/argoslive/web/static/tests.html` & `tests.css`: Wrapped legend swatches + labels in `.legend-item` so swatches never orphan, aligned dark palette tokens, and bumped `#tracks button`, `#replay`, `button`, and `select` to `min-height: 44px`.
  - `runtime/argoslive/web/static/practice.css`: Added `min-height: 44px` to `select` and `a.minor`, and prevented mid-word header breaks in the Failure categories `.grid`.
  - `runtime/argoslive/web/static/evolution.css`: Raised `.btn`, `select`, `.btn-sq`, and `.tp-chip` to `min-height: 44px`, and `.eyebrow` / `.pill` / `.tag` to `11.5px`.
  - `runtime/argoslive/web/static/home.css`: Raised `.button` and `.text-link` to `min-height: 44px`, and micro-labels from `10px` to `11.5px`.
  - `runtime/argoslive/web/static/monitor.css`: Aligned dark tokens, bumped `.machine-details > summary` to `min-height: 44px`, and raised `.pill`, `.facts span`, and `.metric small` to `12px` (`0` small taps remaining).
  - `runtime/argoslive/web/static/archive.css`: Aligned dark tokens, raised `.topic-chip`, `.close-article`, and mobile `.back-link` to `min-height: 44px`, hid `.offline-mark` cleanly on narrow phones (`<= 620px`), and bumped `.eyebrow` to `12px`.
  - `runtime/argoslive/web/static/style.css`: Added `overflow-x: clip`, header wrapping, and tighter mobile main padding (`16px`).
  - `runtime/argoslive/web/static/atlas.html`: Standardized `<title>` separator to `Archive map · Argos Live`.

### 6. [P2] Argos Library (`/library/`) visual cohesion & back-navigation clarity
- **What hurt the user:** Behind the phone relay, the injected `Argos` return link (`a.argos`) rendered as plain muted text next to the search box, easy to overlook, and `--ink`/`--panel` sat slightly off Argos's `#070d15`/`#0e1824` surfaces.
- **Changed:**
  - `scripts/offline_archive/library/static/style.css`: Aligned `--ink`, `--panel`, `--line`, `--text`, and `--soft` with Argos's dark console surfaces (preserving the warm `--lamp` amber accent, book spines, and paper reading mode) and styled `.argos` as a clear 44px `← Argos` pill matching Argos's teal accent (`#65d3c5`).

---

## What Was Left & Why
- **Redundant legacy page headers** (`Argos Live` brand row on `tests.html`, `practice.html`, `archive.html`, `shakedown.html`, `controls.html`): Left in place so standalone/direct-link views and existing DOM structure remain intact; worth a dedicated cleanup pass if standalone mode is retired.
- **Residual small links inside collapsed/deep tables** (`desktop-index` hidden workbench controls, `evolution` inline event badges, `library` bookcase spines): Book spines are intentionally narrow proportional graphics; workbench controls live inside collapsed `<details>`.
- **Dynamic `index.html` right-edge clipping count (`6` at `390x844`)**: Caused by horizontally scrollable `.lab-nav` pill strip inside the collapsed workbench; `overflow-x: clip` prevents page-level horizontal scroll (`overflowX: 0`).
- **Naming harmonization between `Watch` (nav) vs `Live feed` (H1) and `Arena` vs `Model Arena`**: Kept existing page H1s and test-asserted route labels intact to avoid breaking bookmarks or test contracts; a future copy pass can unify `Watch` / `Live feed` copy across all templates.

---

## Before / After Screenshot Pairs

Saved outside the repo checkout under `work/ui-review-shots/before/` and `work/ui-review-shots/after/` (40 pairs total, `390x844` and `1440x900` for each):

| Page | 390×844 Pair | 1440×900 Pair |
|---|---|---|
| Desktop index (`/`) | `before/desktop-index_390x844.png` → `after/desktop-index_390x844.png` | `before/desktop-index_1440x900.png` → `after/desktop-index_1440x900.png` |
| Desktop home (`/home`) | `before/desktop-home_390x844.png` → `after/desktop-home_390x844.png` | `before/desktop-home_1440x900.png` → `after/desktop-home_1440x900.png` |
| Desktop Shakedown (`/shakedown`) | `before/desktop-shakedown_390x844.png` → `after/desktop-shakedown_390x844.png` | `before/desktop-shakedown_1440x900.png` → `after/desktop-shakedown_1440x900.png` |
| Desktop monitor (`/monitor`) | `before/desktop-monitor_390x844.png` → `after/desktop-monitor_390x844.png` | `before/desktop-monitor_1440x900.png` → `after/desktop-monitor_1440x900.png` |
| Desktop Test lab (`/tests`) | `before/desktop-tests_390x844.png` → `after/desktop-tests_390x844.png` | `before/desktop-tests_1440x900.png` → `after/desktop-tests_1440x900.png` |
| Desktop Arena (`/arena`) | `before/desktop-arena_390x844.png` → `after/desktop-arena_390x844.png` | `before/desktop-arena_1440x900.png` → `after/desktop-arena_1440x900.png` |
| Desktop Evolution (`/evolution`) | `before/desktop-evolution_390x844.png` → `after/desktop-evolution_390x844.png` | `before/desktop-evolution_1440x900.png` → `after/desktop-evolution_1440x900.png` |
| Desktop Practice (`/practice`) | `before/desktop-practice_390x844.png` → `after/desktop-practice_390x844.png` | `before/desktop-practice_1440x900.png` → `after/desktop-practice_1440x900.png` |
| Desktop Archive (`/archive`) | `before/desktop-archive_390x844.png` → `after/desktop-archive_390x844.png` | `before/desktop-archive_1440x900.png` → `after/desktop-archive_1440x900.png` |
| Phone Home (`/`) | `before/phone-home_390x844.png` → `after/phone-home_390x844.png` | `before/phone-home_1440x900.png` → `after/phone-home_1440x900.png` |
| Phone Watch (`/watch`) | `before/phone-watch_390x844.png` → `after/phone-watch_390x844.png` | `before/phone-watch_1440x900.png` → `after/phone-watch_1440x900.png` |
| Phone Test lab (`/tests`) | `before/phone-tests_390x844.png` → `after/phone-tests_390x844.png` | `before/phone-tests_1440x900.png` → `after/phone-tests_1440x900.png` |
| Phone Archive map (`/atlas`) | `before/phone-atlas_390x844.png` → `after/phone-atlas_390x844.png` | `before/phone-atlas_1440x900.png` → `after/phone-atlas_1440x900.png` |
| Phone Controls (`/controls`) | `before/phone-controls_390x844.png` → `after/phone-controls_390x844.png` | `before/phone-controls_1440x900.png` → `after/phone-controls_1440x900.png` |
| Phone Arena (`/arena`) | `before/phone-arena_390x844.png` → `after/phone-arena_390x844.png` | `before/phone-arena_1440x900.png` → `after/phone-arena_1440x900.png` |
| Phone Evolution (`/evolution`) | `before/phone-evolution_390x844.png` → `after/phone-evolution_390x844.png` | `before/phone-evolution_1440x900.png` → `after/phone-evolution_1440x900.png` |
| Phone Practice (`/practice`) | `before/phone-practice_390x844.png` → `after/phone-practice_390x844.png` | `before/phone-practice_1440x900.png` → `after/phone-practice_1440x900.png` |
| Phone Library (`/library/`) | `before/phone-library_390x844.png` → `after/phone-library_390x844.png` | `before/phone-library_1440x900.png` → `after/phone-library_1440x900.png` |
| Phone Library Models (`/library/models`) | `before/phone-library-models_390x844.png` → `after/phone-library-models_390x844.png` | `before/phone-library-models_1440x900.png` → `after/phone-library-models_1440x900.png` |
| Phone Model Arena (`/model-arena/`) | `before/phone-model-arena_390x844.png` → `after/phone-model-arena_390x844.png` | `before/phone-model-arena_1440x900.png` → `after/phone-model-arena_1440x900.png` |

---

## Tests Run

1. **Python unit tests:**
   ```
   py -3 -m unittest tests.test_workspace tests.test_dashboard tests.test_remote_monitor tests.test_phone_controls tests.test_archive_library tests.test_model_arena_viewer tests.test_archive_page tests.test_test_view
   ```
   Result: **Ran 84 tests in 16.594s — OK (skipped=1)** (0 failures, 0 errors; the 1 skip is a platform-specific POSIX test present on `origin/main`).

2. **Node JS tests:**
   ```
   node --test tests/test-home-reviews.mjs tests/test-arena-answer-preview.mjs tests/test-auto-climb-watch.mjs tests/test-model-download-status.mjs tests/test-selection-outcomes.mjs
   ```
   Result: **33 tests — 33 passed, 0 failed** (198.8ms).

3. **Browser DOM & console audit (headless Chrome, 40 page renders):**
   - **0 console errors** across all 40 renders.
   - **0 horizontal page overflow** (`overflowX <= 0`) across all 40 renders.
   - All Argos desktop and phone pages now render unified `workspace` navigation.

---

## Remaining Uncertainty
- Screenshots were captured against synthetic local fixtures (no live archive SSD, model drive, or active run logs attached), so populated states for Practice failure matrices, Library Models cards, and live running campaigns were verified via CSS/layout inspection rather than live production data.
- iOS Safari safe-area insets (`env(safe-area-inset-bottom)`) were verified in CSS and headless Chrome 390×844 emulation, not on a physical iPhone over Tailscale.

---

## Follow-up After CI (PR 304): Browser Smoke Fixes

CI job `schema-and-recovery` (`Browser dashboard smoke (Chromium proxy for Firefox ESR)` in `.github/workflows/openclaw-compatibility.yml`) failed at `scripts/smoke-dashboard-browser.mjs:603` waiting for `#argos-nav`. Running the full smoke suite locally against Playwright Chromium surfaced two real workspace-menu bugs in addition to the stale locator:

### Fixes Made
1. **Mobile `More` popover clipped by `overflow-y: auto` (`runtime/argoslive/web/static/workspace.css`):**
   - `overflow-y: auto` on `.argos-workspace-nav` was inherited by the fixed bottom bar at `<= 700px`, clipping `.argos-workspace-secondary-links` so taps on secondary items (`Test lab`, `Settings`) intercepted `<main>` underneath.
   - Moved `overflow-y: auto` strictly inside `@media (min-width: 701px)` so the desktop rail scrolls while the mobile bottom bar keeps `overflow: visible`.
2. **Hash navigation `#workbench` disclosure guarantee (`runtime/argoslive/web/static/workspace.js`):**
   - Updated `followSectionHash()` so navigating to `#chat`, `#assistant-status`, or `#models-title` always opens `#workbench` when present (preserving the guarantee that `Chat` and `Settings` never land in a collapsed panel), and added `#assistant-status` to `activeKey()`.
3. **Updated smoke locators (`scripts/smoke-dashboard-browser.mjs`):**
   - Updated the `360x780` touch navigation loop to target `#argos-workspace-nav` (`Evaluate`, `Watch`, `Test lab`, `Chat`, `Settings`, `Archive`, `Home`), opening `.argos-workspace-secondary > summary` (`More`) when a link is in the secondary drawer, and preserving all assertions (`a[aria-current="page"]`, zero horizontal overflow, and `#workbench` open for `Chat` and `Settings`).

### Full CI Browser Smoke Results (Local Playwright Chromium)
Every command from the workflow's `Browser dashboard smoke` step was executed locally:

| Step / Script | Result |
|---|---|
| `unittest discover -s tests -p test_proctor_exam_room.py -v` | **PASS** — Ran 3 tests, OK |
| `node scripts/smoke-dashboard-browser.mjs` | **PASS** — `EXIT=0` |
| `node scripts/smoke-proctor-match.mjs` | **PASS** — 52 checks, `EXIT=0` |
| `node scripts/smoke-exam-room-browser.mjs` | **PASS** — 19 checks, `EXIT=0` |
| `node scripts/smoke-journey-browser.mjs` | **PASS** — `EXIT=0` |
| `node scripts/smoke-mission-first.mjs` | **PASS** — all checks passed, `EXIT=0` |
| `node scripts/smoke-mission-focus.mjs` | **PASS** — `EXIT=0` |
| `node scripts/smoke-assistant-trial.mjs` | **PASS** — `EXIT=0` |

---

## Follow-up: Interactive Flight Deck Redesign (`home.html` / `home.css` / `home.js`)

In response to feedback wanting a cooler, high-level view of what is going on that is easy to explore, Mission Control (`/home` on desktop, `/` on phone) was redesigned from a long stack of repetitive empty/status boxes into an interactive **Argos Flight Deck**:

### What Changed
1. **Interactive System Map & Station Readout (`#sys-map` + `#inspector`):**
   - Replaced the decorative static orbit graphic with a live constellation map around the **ARGOS** core hub connecting all 6 real subsystems: **Assistant**, **Watch · Live**, **Model Arena**, **Evolution**, **Practice**, and **Archive**.
   - On desktop, SVG telemetry spokes glow/animate (respecting `prefers-reduced-motion`) when live or selected; on phones (`<= 760px`), the map collapses into a clean 2-column tappable station grid (`>= 44px` tap targets) with the `Change → Evaluate → Grade → Decide → Archive` loop caption on one row.
   - Selecting any station (or clicking the center core hub) immediately updates the **Station Readout** panel with verified metrics, progress meter (when a run is active), plain-English status, and direct jump links.
   - Only shows `Check service` (amber) on Assistant when a model is actually reported offline; otherwise shows honest `Unconfirmed` (slate). Humanizes Evolution verdicts (e.g., `awaiting_review` → `Awaiting review`).
   - Added a non-blocking `/api/atlas` fetch so the Archive node shows real SSD mount state, ZIM book count, curated guide count, and free space.
2. **Compact Clickable Go / No-Go Strip (`#snapshot-grid`):**
   - Condensed the verbose 6-cell snapshot + 3-card status row into a single 6-cell horizontal strip above the fold where every cell clicks through to its station readout or log tab.
3. **Tabbed Exploration Deck (`.explore-deck`):**
   - Organized lower content into keyboard-accessible tabs (`Overview`, `Timeline & replay`, `Models & compare`, `Mission log`) with live item counts, eliminating endless vertical scrolling while preserving every existing DOM ID and hook (`#journey-track`, `#journey-detail`, `#comparisons`, `#review-picker`, `#skills-grid`, `#timeline`).
   - Added an **Explore Workspace** launchpad inside `Overview` showing one-line descriptions and direct links to every Argos tool (desktop- and phone-aware via `window.argosWorkspace.href`).
4. **Refined Flight-Control Styling (`home.css`):**
   - Subtle CSS blueprint grid background (zero external assets), tighter above-the-fold spacing, crisp typography (`>= 11px` labels), and smooth progress meter spacing.

### Screenshots (outside checkout)
Saved under `work/ui-review-shots/flight-deck/`:
- `desktop-home-idle_1440x900.png` & `phone-home-idle_390x844.png`
- `desktop-home-live_1440x900.png` & `phone-home-live_390x844.png`
- `desktop-home-timeline_1440x900.png`

### Verification
- `node --test tests/test-home-reviews.mjs tests/test-arena-answer-preview.mjs tests/test-auto-climb-watch.mjs tests/test-model-download-status.mjs tests/test-selection-outcomes.mjs` → **33/33 passed**
- `py -3 -m unittest tests.test_workspace tests.test_dashboard tests.test_remote_monitor tests.test_phone_controls tests.test_archive_library tests.test_model_arena_viewer` → **77 tests — OK (skipped=1)**
- `node scripts/smoke-dashboard-browser.mjs` → **PASS** (`EXIT=0`)

---

## Follow-up: Live Hardware Telemetry, Model Standings, Arena Spotlight & Rail Polish

Extended the Flight Deck experience and unified the surrounding stations so the whole Argos app feels like one cohesive flight-control console:

### What Changed
1. **Flight Deck Live Hardware Strip, Model Standings & Quick-Filter (`home.html` / `home.css` / `home.js`):**
   - Added a clickable **Live Hardware Telemetry Strip** (`#hw-strip`) pulling `/api/telemetry` (GPU temp/utilization/VRAM bar, assistant tok/s & TTFT, available RAM bar, CPU load/uptime/root disk free), jumping straight to `Watch#machine`.
   - Added a manual `↻` refresh button (`#deck-refresh`) in the topbar.
   - Added a visual **Model Standings** bar chart (`#overview-standings`) directly on the `Overview` tab whenever graded Arena scores are present; clicking any model opens `Models & compare`.
   - Added real-time station filtering (`#launchpad-filter`, press `/` anywhere to focus, `Enter` to open top match, `Esc` to clear) in the **Explore Workspace** launchpad.
2. **Model Arena Interactive Spotlight & Quick Jump Bar (`arena.html` / `arena.css` / `arena.js`):**
   - Converted `#model-legend` items into interactive **Model Spotlight** toggle buttons — selecting a model highlights it and dims other models across live cards, matrix columns, and deep-dive scorecards.
   - Added a 44px **Arena quick-jump bar** (`Live`, `Suite matrix`, `Deep dive`, `Flight Deck →`), fixed phone home link (`/` instead of `/home`), and aligned the blueprint grid background and 44px control heights.
3. **Shared Workspace Rail & Mobile Active State (`workspace.js` / `workspace.css`):**
   - Organized the desktop rail with crisp `OPERATIONS` and `LAB & HISTORY` section labels and a glowing left accent indicator on the active route.
   - Added a top active indicator bar on mobile tabs and highlighted the mobile `More` button (`.has-active`) whenever a secondary page (`Evolution`, `Test lab`, `Practice`, `Controls`, `Model Arena`) is open.
4. **Workbench Bridge & Station Cohesion (`index.html`, `style.css`, `practice.html`, `practice.css`, `monitor.css`):**
   - Added a `Flight Deck ↗` pill in the desktop Workbench (`/`) header without disturbing any existing workbench controls or smoke tests.
   - Wrapped `practice.html` legend items in `.legend-item` so swatches never orphan on mobile, and aligned the subtle blueprint grid across `monitor.css` and `practice.css`.

### Screenshots (outside checkout)
Updated under `work/ui-review-shots/flight-deck/`:
- `desktop-home-live_1440x900.png`, `desktop-home-explore_1440x900.png`, `desktop-home-idle_1440x900.png`
- `desktop-arena-live_1440x900.png`, `desktop-index_1440x900.png`
- `phone-home-live_390x844.png`, `phone-home-idle_390x844.png`, `phone-evolution-more-active_390x844.png`

### Verification (Full Suite)
- **Node JS tests:** `33/33 passed`
- **Python unit tests:** `py -3 -m unittest tests.test_workspace tests.test_dashboard tests.test_remote_monitor tests.test_phone_controls tests.test_archive_library tests.test_model_arena_viewer tests.test_archive_page tests.test_test_view tests.test_proctor_exam_room` → **Ran 87 tests — OK (skipped=1)**
- **All 7 CI Playwright browser smoke scripts:**
  - `scripts/smoke-dashboard-browser.mjs` → **PASS** (`EXIT=0`)
  - `scripts/smoke-proctor-match.mjs` → **PASS** (52 checks, `EXIT=0`)
  - `scripts/smoke-exam-room-browser.mjs` → **PASS** (19 checks, `EXIT=0`)
  - `scripts/smoke-journey-browser.mjs` → **PASS** (`EXIT=0`)
  - `scripts/smoke-mission-first.mjs` → **PASS** (`EXIT=0`)
  - `scripts/smoke-mission-focus.mjs` → **PASS** (`EXIT=0`)
  - `scripts/smoke-assistant-trial.mjs` → **PASS** (`EXIT=0`)



