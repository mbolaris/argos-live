# Offline Archive & Atlas UI handoff (Pass 5)

Branch `codex/argos-ui-quality` builds on `1f82047` (local commit only;
awaiting Codex review before push or deploy). Static assets only — no backend,
Kiwix service, or archive content changes, and no new dependencies.

## Changed paths
- `runtime/argoslive/web/static/archive.html`, `archive.css`, `archive.js`:
  - Compact search-first layout putting search, Kiwix full-text route, and
    Archive map (`/atlas`) link above the fold on desktop and phone.
  - Independent availability reporting for curated guides, Kiwix reader, and
    agent vector index (`describeArchiveStatus()`), with explicit offline,
    index-unreadable, unmounted, and empty-search guidance plus `Refresh status`
    and `Clear search` actions.
  - Result cards and `#article-panel` show explicit `Source`, `License`, and
    `Guide path` (marking missing values as `Source not listed` / `License not
    listed` without inventing trust scores), partial-preview truncation banner
    (first 160 KB), and top/bottom `← Return to results` buttons.
  - Added generation counters and `AbortController` guards for overlapping
    status, search, and article requests; cleared previous attribution/content
    immediately on open, error, or close; restored keyboard focus to the
    triggering result (or search input) on close and `Escape`.
  - Preserved existing session token handling while keeping Kiwix links free of
    tokens and marked `rel="noopener noreferrer" referrerpolicy="no-referrer"`,
    disabling dead Kiwix links (`removeAttribute('href')`, `tabindex="-1"`).
- `runtime/argoslive/web/static/atlas.html`, `atlas.css`, `atlas.js`:
  - Kept literal `<body>` for `remote_monitor.py` `data-watch-only` injection
    and kept `navigation.*` tags rewritten to `workspace.*` by `server.py`.
  - Added library summary strip, source-type filter (`All` / `Guides` /
    `Kiwix`), `Reset filters` button, preserved search filter across topic
    clicks, readable `books · guides` and `Showing X of Y` counts, empty-state
    reset button, and safe finite guards for disk bar / SVG arc weights.
  - Added stale-response generation guard on `load()`.
  - Strict read-only phone mode (`data-watch-only`): hides `/archive` route
    (only populated when `!phone`), omits all `/archive` and `127.0.0.1:8080`
    links, and omits `X-Argos-Token`.
- `tests/test-archive-atlas-ui.mjs`: pure-helper unit tests for `/archive` and
  `/atlas`.

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/archive.js` and `atlas.js`: pass.
- `node --test tests/test-archive-atlas-ui.mjs tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 26/26 pass.
- Python `unittest tests/test_archive_page.py tests/test_atlas.py tests/test_workspace.py tests/test_remote_monitor.py`: 23/23 pass.
- Playwright browser fixture verification (zero page errors, zero overflow at
  320/390/1200 px): verified independent Kiwix/core offline states, empty
  search guidance updating in place across language change and
  online → offline → unknown → online status refreshes with zero extra search
  requests (no stale offline URL), unknown status never labeled offline,
  30-result cap wording (`Showing 30 curated guides ... (top 30 shown).`),
  missing attribution flags, partial-preview truncation, overlapping stale
  search/article guards, article close/invalidation on `Clear search` and new
  search so late responses cannot steal focus, error attribution clearing,
  `Escape` focus restore, visible copy free of token/referrer/trust-score/`every
  title` wording while keeping `meta referrer="no-referrer"` and
  `rel="noopener noreferrer"` + `referrerpolicy="no-referrer"` + zero token in
  Kiwix URLs, Atlas topic/type/text filter + reset, guide deep-links, and
  strict read-only phone mode (`data-watch-only`).
- Previews saved under gitignored `output/playwright/`: `archive-1200.png`,
  `archive-article-1200.png`, `archive-390.png`, `archive-offline-390.png`,
  `atlas-1200.png`, `atlas-catalog-1200.png`, `atlas-390.png`,
  `atlas-phone-readonly-390.png`.

## Review corrections applied
- Tracked `currentEmptyState` and `statusPhase` (`checking` / `loaded` /
  `unknown`) so empty/error guidance and Kiwix links update in place on status
  refresh and language change, preserving the searched query with zero extra
  search requests and hiding/clearing the link when offline or unknown.
- Stopped labeling unknown/failed archive status as offline.
- Closed and invalidated any open or loading article on `resetSearch()` and
  `searchCore()` so late responses cannot reopen the panel or steal focus.
- Updated search counts to `Showing N curated guide(s)` with `(top 30 shown)`
  when `N >= 30` to reflect `ArchiveView.search(..., limit=30)`.
- Replaced `"every title"` in `archive.html` and relabeled `atlas.html` stat
  to `Topic guides` because Atlas lists a curated subset of indexed guides.
- Shortened phone search placeholder to `"Search water, solar, first aid…"` and
  replaced user-facing token/referrer/`No trust scores` wording with practical
  source guidance while keeping all technical protections intact.

## Remaining uncertainty & next step
- Tested in Chromium on Windows with synthetic fixtures only; Firefox ESR and
  live Toronado SSD/Kiwix inventory are untested.
- Next: Codex review before push or static hot-deploy.
