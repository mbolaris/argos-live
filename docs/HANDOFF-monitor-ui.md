# Live feed `/monitor`, `/watch`, and Flight Deck UI handoff (Pass 8)

Branch `codex/argos-ui-quality` builds on `3164a69` (`origin/main`). Local
commit only — awaiting Codex review before push or Toronado deployment.
Implemented by Helium (Antigravity) per Mike's Pass 8 approval. Static UI,
focused tests, and handoff only: no backend edits, no new routes, no new
dependencies, no Toronado interaction, no workload changes. Consumes existing
sanitized `/api/monitor/watch` `comparison.groups` only.

## Changed paths
- `runtime/argoslive/web/static/monitor.html`, `monitor.css`, `monitor.js`:
  - Preserved `settings_tag` inside `sanitizeCompareData`.
  - Added pure helpers (exported for tests): `shortSettingsSummary`,
    `compareRunTime`, `groupRunsBySeries`, `sectionScoresForRun`,
    `suiteDisplayName`, `buildModelReportCard`, `normalizeOutcomeFilterKey`,
    `buildFailureExplorer`, `buildComparisonConfidence`.
  - Added `#insights-section` (`#insights-model`, `#insights-suite`,
    `#insights-report-cards`, `#insights-rec`, `#trend-chart-wrap`,
    `#trend-legend`, `#trend-list`, `#explorer-category`, `#explorer-outcome`,
    `#explorer-results`):
    1. Selectable model report card across recent matched suites with exact
       latest scores, category/skill strength and weakness, and evidence-backed
       next-task recommendation (no universal ranking).
    2. Chronological trend chart + accessible value/date list for selected
       model + suite, latest delta and range, comparing repeated runs strictly
       within identical `(group, model, settings_tag, instructions_tag)` when
       known; changed or unknown settings stay separated and the bounded recent
       sample (up to 8 runs per suite) is labeled.
    3. Filterable failure explorer by category and observed outcome
       (`wrong_answer`, `format_error`, `unclassified`), separating recurring
       misses from changed items, practice IDs only (no guessed causes, heldout
       IDs, prompts, or outputs). Recurring misses (`missCount === n`) omit any
       change-direction tag; only changed items show `pass → miss`,
       `miss → pass`, or `varied`.
  - Added `#compare-confidence` inside `#compare-section` explaining repeats per
    model, score ranges, overlap, and settings/instructions warnings in plain
    language (no significance or winner claims).
  - Preserved all Pass 7 features, selection/focus during 5 s polls, keyboard
    behavior, and empty/error hiding (`#insights-body`, `#compare-body`).
  - **Pass 8 review fixes (12-suite real sanitized data):**
    - Avoided 12-card wall above trend/explorer: `#insights-model` and
      `#insights-suite` stay together above the fold, `#insights-selected-card`
      is prominent, and remaining suites collapse under
      `<details id="insights-other-wrap">` (`Other suites (11) — tap to switch`)
      as compact selectable buttons that sync `#insights-suite`.
    - Added `syncSelectOptions()` so switching models updates suite option run
      counts even when suite IDs match, preserving DOM nodes, selection, and
      focus across 5 s polls.
    - Updated `compareSettingsFlags()` to inspect `settings_tag` as well as
      allowlisted `settings` / `instructions_tag` so differing backend tags
      never fall through to `unknown` or `match`.
    - Separated cross-model settings caveats (`#insights-compare-caveat`) from
      model-specific next actions (`buildModelReportCard`), prioritizing
      actionable weaknesses (recurring practice misses / latest missed
      categories) rather than repeating generic rerun advice on every suite.
      Single-category suites report `Single category: …` and all-tied suites
      report `All N categories tied at …` (never calling one `Highest`).
    - Added `computeCategoryDeltas()` and `#trend-cat-changes` near the trend
      chart showing latest vs previous matched run category changes with no
      causal claims (e.g. `24→27/40 (+3) · not_stated 4→6 (+2) · quote 0→1 (+1) ·
      answer, summary unchanged`).
- `runtime/argoslive/web/static/home.html`, `home.css`, `home.js`:
  - Reworked Flight Deck hero/top hierarchy around a 2-card `.priority-deck`
    (`Latest result` and `Watch insights · Next action`), merging `Current
    activity` (plus conflict/recovery warnings) into the single hero so model,
    `14/40`, progress bar, and follow action never duplicate.
  - Added `resolveHeroState()` so fresher `/api/activity` results (including
    `active → finished` while `/api/monitor/watch` cache is still old) are
    never overridden by stale cached `watch.activity`, while preserving live
    watch-only runs, conflicts, and recovery warnings.
  - Enforced a single direct `Watch insights` CTA across every state (hero when
    idle; `#pri-insights-link` hidden when hero shows it, shown when hero shows
    `Follow evaluation →` / `Review Live feed →`).
  - Added 60 s cached `/api/monitor/watch` fetch (`INSIGHTS_CACHE_MS = 60000`,
    skipped while hidden, refreshed on `#deck-refresh`) rather than fetching on
    every poll.
  - **Pass 8 review fix:** `summarizeWatchInsights()` now always names both
    models with full denominators (e.g. `documents-long · qwen3.8:27b-q4_K_M
    38/40 vs qwen4:35b-a3b-q4_K_M 39/40`), handles missing scores/model names
    (`score unavailable`, `Unknown model`), and surfaces settings/instructions
    differences or gaps as plain-language caveats.
- `monitor.html`, `monitor.css`, `monitor.js` (**final visual polish**):
  - Shrunk trend SVG `viewBox` (`360 × 152`) and bumped `.trend-axis` to `12px`
    (renders ~`10.1px` physical CSS pixels on a 390 px phone instead of ~`5.7px`).
  - Added `formatTrendPointLabels()` to show local time whenever multiple
    plotted runs fall on the same calendar day (axis, `aria-label`, and list).
  - Replaced user-facing `"bounded"` / `"bounded recent sample"` phrasing with
    plain language (`Recent runs`, `up to 8 recent runs per suite`,
    `list truncated`).
  - **Category vs suite-wide recurring count (`a11680d`):**
    `buildModelReportCard()` distinguishes single-category recurring practice
    misses from suite-wide recurring practice counts (never implying all
    suite-wide recurring misses belong to the weakest category).
  - **System Map container fallback (`2e9e6cc`):** added
    `container-type: inline-size; container-name: sysmap;` on `.map-panel` in
    `home.css` with `@container sysmap (max-width: 580px)` falling back to the
    2-column grid before nodes clip or overlap (`1024`, `1120`, `1121`, `1200`,
    `1440`, `390` verified).
  - **Deployment gate — strict practice partition in Pass 8 explorer &
    recommendations only:** `buildFailureExplorer()` requires
    `partition === 'practice'` AND a valid nonempty `safeId()` before listing
    any individual miss or counting it as practice (`buildModelReportCard()`
    therefore excludes unknown partitions too). `heldout` stays in `heldout`
    aggregates, and empty/unverified partitions (e.g. `quick`, `challenge`,
    `standard`, `owner-recovery-decision`) stay strictly in `unknown`
    aggregates (`unverified partition hidden`) with zero IDs exposed. No API
    changes.
- `tests/test-monitor-ui.mjs`, `tests/test-home-reviews.mjs`:
  - Added Pass 8 unit coverage for `documents-long` `5+1+1` series separation
    (chronological `27, 25, 26, 24, 27`, Δ `+3`, range `24–27`), report card,
    `mission-budget` tied `10/30` with differing settings, failure explorer
    filters + heldout redaction + empty `direction` on recurring misses,
    comparison confidence (plain-language wording, no `"bounded"`),
    12-suite review scenario (`computeCategoryDeltas` `24→27` with
    `not_stated 4→6`, `quote 0→1`, `answer, summary unchanged`; single/all-tied
    categories; separated caveats vs next actions), `formatTrendPointLabels()`
    same-day times, category vs suite-wide recurring miss scope, strict
    `practice` partition filtering (empty partition, mixed
    practice/heldout/empty/staging, and direct unsafe/empty-ID defense),
    `summarizeWatchInsights()`, and `resolveHeroState()` (`active → finished`
    stale-cache guard, conflict, recovery, idle, single direct Watch insights
    CTA flag).

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/monitor.js` and `home.js`: pass.
- `node --test tests/test-monitor-ui.mjs tests/test-home-reviews.mjs tests/test-archive-atlas-ui.mjs tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-workspace-format.mjs`: 43/43 pass.
- `py -3 -m unittest tests/test_remote_monitor.py tests/test_proctor_match.py tests/test_workspace.py`: 32/32 pass (run before the final JS-only edits; no Python files changed in Pass 8).
- Playwright Chromium:
  - `verify-pass8-review.mjs`: `ALL PASS 8 REVIEW PLAYWRIGHT CHECKS PASSED` (12-suite `1200`/`390`/`320`, `Other suites (11)`, model switch run-count sync on matching IDs, poll focus preservation, `ae1a1ac` `workspace.js`/`workspace.css` compatibility on `/watch` and `/`).
  - `verify-pass8-final.mjs`: `ALL FINAL VISUAL PLAYWRIGHT CHECKS PASSED` (`home-active-390` deduplicated hero + single `14 of 40` + single Watch insights CTA, live 15.5 s `active → finished` poll while watch cache stays stale, `conflict` hero + single CTA, phone trend axis `10.1px` with same-day times `Dec 23, 7:00 AM` / `Dec 23, 10:30 AM`, zero `"bounded"` copy).
  - `verify-sysmap-bounds.mjs`: `ALL SYSMAP BOUNDS CHECKS PASSED` (`1024`, `1120`, `1121`, `1200`, `1440`, `390` on `/` and `/home`).
  - `verify-pass8-partitions.mjs`: empty-partition suite renders `0 practice · 2 unverified partition hidden` with zero unknown-partition IDs in DOM; mixed suite distinguishes `heldout hidden` vs `unverified partition hidden` and lists only verified `practice` IDs.
- Previews inspected under gitignored `output/playwright/`:
  `home-active-390.png`, `home-idle-390.png`, `home-idle-1200.png`,
  `home-desktop-1200.png`, `home-conflict-390.png`, `monitor-trend-390.png`,
  `monitor-trend-1200.png`, `monitor-insights-12suite-1200.png`,
  `monitor-insights-12suite-390.png`, `monitor-insights-12suite-open-390.png`,
  `monitor-insights-ae1a1ac-390.png`, `home-pass8-review-1200.png`,
  `home-pass8-review-390.png`.

## Deployment strategy (after Codex review)
1. Fast-forward push `codex/argos-ui-quality` to `origin/main` only if unchanged from `3164a69`.
2. Static-only hot deploy of LF git blobs (scripts/CSS before HTML, preserving owners/modes, root-only `/var/backups/...` backup with `SHA256SUMS`, verify pre-deploy hashes match `3164a69`; no process restart required):
   - Desktop install: `/usr/local/lib/argos-live/argoslive/web/static/` (`monitor.{js,css,html}`, `home.{js,css,html}`).
   - Phone preview (`argos-mission-arena.service`): `/home/argos/.local/state/argos-live/mission-arena-20261219/preview/static/` (`monitor.{js,css,html}`; verify whether `home.{js,css,html}` exists/is served there before copying).
3. Verify loopback GETs for updated static assets and rendered HTML plus `403` without auth.

## Remaining uncertainty & next ready item
- Tested in Chromium on Windows with synthetic fixtures only; Firefox ESR,
  Toronado Pass 8 deployment, and authenticated real Tailscale phone `/watch`
  remain untested.
- Minor note: trend series numbers (`Series 1`, `Series 2`) follow discovery
  order while the legend lists the primary (newest) series first; labels are
  accurate and distinct.
- Next ready item: Codex review of the local Pass 8 commit, then fast-forward
  push and static-only deployment if approved.

---

# Prior Pass 7 summary (`3164a69`)

Branch `codex/argos-ui-quality` builds on `ec0649f` (local commit only;
awaiting review before push or Toronado deployment). No new dependencies, no
Toronado interaction, no workload changes.

## Changed paths
- `runtime/argoslive/web/remote_monitor.py`:
  - Added bounded allowlisted sanitizers (`_safe_id`, `_safe_cat`,
    `_binary_score` rejecting booleans, `_miss_outcome`, `_heldout_item_ids`).
  - Extended `_activity_snapshot()` for live evidenced misses (`score == 0` on
    `campaign`, `passed is False` on `auto_climb`, capped at 64 items with
    `missed_items_evidenced`, `missed_items_total`, `missed_items_truncated`,
    `missed_items_omitted`, `heldout_missed_count`). `lap`/`queue` omit
    `missed_items` because they lack per-item scores in progress. Any item
    marked `heldout` or listed as `heldout` in the bundled suite manifest is
    excluded from `missed_items` and `activity.current.item_id`.
  - Added `run_detail_payload(store, run_id)` and `GET /api/monitor/run/<id>`
    (Tailscale-authorized on `RemoteMonitorServer`, delegates from
    `phone_workspace.py`): bounded sanitized misses (`<= 200`), category/skill/
    partition/outcome aggregates, and safe `recorded_settings`. Rejects
    non-ability runs and invalid IDs with `404`. Heldout IDs stay hidden.
  - Extended `_history_and_comparison()` (reusing the single `store.list()`
    pass inside the existing 10 s `watch_cache`) to emit `watch.comparison`
    (`argos-monitor-compare/1`). Groups **strictly by `(suite_version,
    settings.suite_sha256, ordered item_ids, ordered partitions, ordered
    categories)` — never by model `manifest_digest`** (which differs per model
    build). Exports `''` for heldout `item_ids`, compact `scores` (`0`/`1`),
    compact `outcomes` (`p`/`w`/`f`/`u`/`-`), and opaque hashed
    `settings_tag`/`instructions_tag` + allowlisted `settings` controls.
- `runtime/argoslive/web/server.py`:
  - Added `GET /api/monitor/run/<id>` under existing `X-Argos-Token` auth.
    (`/api/monitor/watch` already calls `remote_monitor.watch_payload`.)
- `runtime/argoslive/web/static/monitor.html`, `monitor.css`, `monitor.js`:
  - Live `#trouble-spots` renders real evidenced missed IDs/categories/outcomes
    (4 inline, overflow behind `<details>`) plus heldout-hidden counts; shows
    plain unavailable wording for `lap`/`queue` or older backends.
  - Added `#compare-section` (`Model comparison`): accessible `<select>` pair
    (defaults to two distinct models), suite selector, settings/instructions
    difference flag, neutral side-by-side bars (`By skill`, `By partition`,
    `By category`), miss outcome breakdown (`wrong`/`format`/`unscored`),
    collapsible `Shared misses`, `Unique misses · Model A/B`, and `Differing
    outcomes` (surfaces outcome differences even on tied totals such as `10/30`
    vs `10/30`). Never emits heldout IDs or winner/ranking claims. Preserves
    dropdown state across 5 s polls.
  - Added on-demand `#sheet-misses` inside `#run-sheet`: queries
    `/api/monitor/run/<id>` when opened/navigated (zero polling).
  - Older-backend fallback:
    - Desktop `/monitor` only (`!phone`): `#compare-load-legacy` fetches
      `/api/monitor/results` (6 rounds without `model` field, reaching rows 5–6
      beyond `watch.recent_results`'s 5-row cap) then `/api/proctor-match/run/<id>`
      `.round` on demand (max 6 requests); `#sheet-misses` falls back on demand
      to `/api/proctor-match/run/<id>`. Strips prompts/answers/reasons/decisions
      and drops all `heldout` IDs client-side too.
    - Phone `/watch` (`data-watch-only`): never calls `/api/proctor-match/*` or
      `/api/monitor/results`; shows clear unavailable states.
  - Preserved empty `.workspace-activity[data-state="empty"]` hiding on
    watch-only monitor, `data-watch-only` token guard, keyboard focus restore,
    single live progress count/model, and ETA reset/stall protections.
- `tests/test_remote_monitor.py`, `tests/test-monitor-ui.mjs`: tests for live
  `campaign`/`auto_climb`/`lap` miss projection, heldout redaction (item and
  manifest), `run_detail_payload` auth/404/sanitization, distinct model
  `manifest_digest` grouping with `settings.suite_sha256` + partition/category
  integrity, 30-item `mission-budget/1.0.1` tie counts (`both correct 5,
  unique 5 each, both missed 15`; practice `18: 5/3/1/9`; heldout `12: 0/2/4/6`),
  malformed/partial exclusion, settings flags, and older-backend fallback.

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/monitor.js`: pass.
- `py -3 -m py_compile runtime/argoslive/web/remote_monitor.py runtime/argoslive/web/server.py`: pass.
- `node --test tests/test-monitor-ui.mjs tests/test-archive-atlas-ui.mjs tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 35/35 pass.
- `py -3 -m unittest tests/test_remote_monitor.py tests/test_proctor_match.py tests/test_workspace.py`: 31/31 pass.
- Playwright Chromium verification (zero page/console errors, zero overflow at
  320/390/1200 px, zero tokens or forbidden `/api/proctor-match` /
  `/api/monitor/results` requests on `data-watch-only` `/watch`, empty
  `.workspace-activity` hidden on `/watch`, heldout secret IDs and prompt/answer
  text absent across DOM, desktop older-backend fallback reaches rows 5 & 6 via
  `/api/monitor/results` + `/api/proctor-match/run/<id>`, `#run-sheet` on-demand
  miss loading + `Escape` focus restore, neutral copy): pass.
- Previews refreshed under gitignored `output/playwright/`:
  `monitor-running-1200.png`, `monitor-running-390.png`,
  `monitor-compare-1200.png`, `monitor-compare-390.png`,
  `monitor-idle-390.png`, `monitor-conflict-390.png`.

## Deployment strategy (after review)
1. Fast-forward push `codex/argos-ui-quality` to `origin/main` only if unchanged from `ec0649f`.
2. Back up all 5 target files on Toronado (`remote_monitor.py`, `server.py`,
   `monitor.js`, `monitor.css`, `monitor.html`) under a root-only
   `/var/backups/...` directory with `SHA256SUMS` after verifying pre-deploy
   hashes match `ec0649f`.
3. Stage LF git blobs outside target dirs and atomically replace static assets
   (`monitor.js`, `monitor.css`, `monitor.html`) and backend modules
   (`remote_monitor.py`, `server.py`), keeping modes/owners.
   - Note: static-only deploy works safely against the current running backend
     (via desktop on-demand fallback + phone unavailable notices); full
     `/watch` comparison, live per-item misses, and `/api/monitor/run/<id>`
     activate once the dashboard and phone monitor services load the updated
     `remote_monitor.py` and `server.py` (during an idle window with owner
     approval).
4. Verify loopback GET `/monitor`, `/monitor.js`, `/monitor.css`,
   `/api/monitor/watch` (`comparison` schema, zero heldout IDs), and
   `/api/monitor/run/<id>` (auth + sanitized schema), plus `403` without auth.

## Remaining uncertainty
- Tested in Chromium on Windows with synthetic fixtures only; Firefox ESR, live
  Toronado backend restart, and real Tailscale phone `/watch` remain untested.
- Paused before push/deploy for Codex review.
