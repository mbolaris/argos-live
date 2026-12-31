# Handoff: Argos Library usability and Archive consolidation (Round 14)

Branch: `ui/library` (base `47346cb`, worktree `work/library`)
Attributed to: coding agent (implementation and checks), following the Round 14 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `7f4f593` — `Show top Library matches first with clean snippets and safe reloads` (`scripts/offline_archive/library/static/app.js`, `style.css`)
2. `8589c18` — `Keep Library titles, scroll position, and search-named back links` (`scripts/offline_archive/library/static/app.js`, `style.css`)
3. `4526200` — `Explain what works and what is missing when a drive or service is down` (`scripts/offline_archive/library/static/app.js`, `style.css`)
4. `b8d35a3` — `Move Archive pages under Library and use plain English labels` (`runtime/argoslive/web/static/workspace.js`, `models.js`, `archive.html`, `archive.js`, `archive.css`, `atlas.html`, `atlas.js`)
5. `2abcf04` — `Enforce 44px phone press targets and keep search results above the fold` (`scripts/offline_archive/library/static/style.css`, `runtime/argoslive/web/static/archive.css`)
6. `b2e1a95` — `Add Library browser smoke suite and CI step` (`scripts/offline_archive/library/static/app.js`, `scripts/serve-library-fixture.py`, `scripts/smoke-library-browser.mjs`, `.github/workflows/openclaw-compatibility.yml`)
7. This commit — `docs/HANDOFF-library-20261227.md` (committed last as the completion signal).

Zero existing Python files, server routes, request bodies, ranking rules, saved-state schemas, `models.*` / `portrait.js` inside Library, or real guide files were modified.

## What changed

### 1. Results you can use at a glance
- Added `Top matches` (up to 4 results across all shelves, strictly in shelf `ORDER` and server order within each shelf — no invented scores) followed by `By shelf` when searching across multiple shelves.
- Labeled every result with what it is (`Guide`, `Recipe`, `Article`, `Video`, `Map`) and which source/book it came from (plus `Section: ...` when present).
- Added `readableSnippet()` in Library `app.js` to drop table-flattened snippets (`|` or ` · ` paired with `;` or repeated ` · `), checklist lines (`[ ]` / `[x]` / `☐` / `☑`), and raw bullet lists so amounts are never paired with the wrong words; the section name stays visible instead.
- Preserved previous results on screen (`.is-searching`, `aria-busy="true"`) while a new search runs, showing `Searching for “…”`, and replaced them only when the newest `app.run` completes so older slow answers never overwrite newer ones.
- Kept no-result queries in `#q` and offered clickable shelf links (`Browse a shelf instead:`), plus `Search all shelves` when narrowed to one shelf or book.

### 2. Never lost
- **Phone relay return link:** Kept `argos_library.py`'s existing `<a class="argos" href="/">Argos</a>` header link when served behind `/library/`, and added the same link inside the phone reader tools drawer (`#tools`, visible only when `.bar .argos` exists — zero dead link on standalone desktop).
- **Desktop return link gap (documented, unchanged):** On desktop, `server.py` redirects `/library` to `http://127.0.0.1:8090/`, a separate process and origin that does not know the dashboard's session token. To provide a safe desktop return link without exposing the session token in Library URLs or scripts, the dashboard server would need to pass a revocable non-query origin hint (or proxy the Library under the dashboard origin with a same-origin path like `/library/` on phone, or expose a tokenless loopback redirect endpoint that checks `Sec-Fetch-Site`/local policy). Because no existing Python file could change in this round, standalone desktop continues to omit `.argos` so there is never a dead link.
- Updated view titles (`Shelves · Argos Library`, `Search: <query> · Argos Library`, plus existing article/guide/shelf/cook/race/saved/trail titles) while keeping `index.html`'s static `<title>Argos Library</title>` untouched for `server.py`'s startup check.
- Recorded `{ query, hash }` in `history.state.fromSearch` when opening a guide or article from search results so the reader/guide back button reads `← Back to “<query>”` and returns to the same search results at the saved scroll position. Saved outgoing `scrollY` on internal link clicks and waited one animation frame after returning before restoring scroll.

### 3. A drive that is missing
- Added `describeProblems()` and `paintProblems()` so missing archive drives or a stopped book service state clearly what does not work and which shelves still work (searching whatever is reachable).
- Home never says `"0 books and 0 entries, all on your own drives."` when problems exist or when no books are present; hides `Today’s finds` when `books === 0`; uses singular `"1 book"` when `books === 1`; and missing shelves say unavailable instead of `"That shelf is empty."`.

### 4. One place to search
- Moved `library` in `workspace.js` `tabFor()` from `'models'` to `'books'`, so `Archive search` (`/archive`) and `Archive map` (`/atlas`) now belong to **Library** in the menu and in `#argos-trail` (`Library › Archive search`, `Library › Archive map`). Kept the `/models` directory entry reachable (with updated plain description in `models.js`) so `smoke-dashboard-browser.mjs` keeps passing.
- Added a clear opening sentence and working `open Argos Library →` link (`/library?token=...` on desktop, `/library/` on phone) on both `archive.html` and `atlas.html`, noting these pages exist to check the archive files that Argos itself reads.
- Replaced visible internal wording with plain English (`Guides for Argos`, `Full-text books`, `Book service`, `Smart search index`, `drive not connected`, `Archive drive is not connected`), while keeping exact internal names inside folded `Technical details` panels (and leaving the pure helper return strings intact for `tests/test-archive-atlas-ui.mjs`).

### 5. Phone (`390×740`)
- Enforced `>= 44px` press targets on `#q`, `#hints a`, `.result`, `.chip`, `.row a`, `.trail a`, `.book`, `.bar nav` items, and `.library-lead a`.
- Tightened vertical spacing on search results so at `390×740` the search box, shelf chips, `Top matches` first result, and bottom menu are all visible together (also verified with `Verdana`).

## What was left alone and data gaps

- Existing Python files (`argos_library.py`, `server.py`, `offline-kiwix-mcp.py`, `archive.py`, `atlas.py`), Library `models.*` / `portrait.js`, and saved state format (`saved`, `trail`, `races`, `ticks`) were left untouched.
- **Desktop Library → Argos link:** See section 2 above; requires a server-side design decision before adding a desktop return link.
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.
- **Stand-in `/suggest` fixture behavior:** `tests/test_archive_library.py`'s `StandIn` always returns `Pump talk 0..N` regardless of query, so the no-result check in `smoke-library-browser.mjs` intercepts `**/api/search?**` for `zzzznotfound` with an empty response.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` on `PATH`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  `FILES=187 PASSED=187 FAILED=0 TESTS=2067 SECS=77.9` (exit `0`).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`). `tests/test-archive-atlas-ui.mjs` passed `5/5`.
- **Syntax:** `node --check` exited `0` on `scripts/offline_archive/library/static/app.js`, `scripts/smoke-library-browser.mjs`, `runtime/argoslive/web/static/workspace.js`, `models.js`, `archive.js`, and `atlas.js`.
- **Browser smoke suites (run after Python completed, max 3 at once):**
  - `node scripts/smoke-library-browser.mjs` — **PASS** (exit `0`). Uses new `scripts/serve-library-fixture.py` (reusing only `tests/test_archive_library.py` stand-ins; zero real guides/places/maps). Added to `.github/workflows/openclaw-compatibility.yml` right after `smoke-places-browser.mjs` and nowhere else. Covers: first visit (many books, no dead Argos link), `Top matches` + `By shelf`, clean snippet dropping table/checklist garbage, guide/article/video labels, guide and book-article return links naming the search (twice each), Back/Forward through 3 searches (`water`, `pump`, `bleach`), no-result query keeping words and offering shelves, address-bar `#/search?q=water`, slow older search keeping old results and never overwriting newer results, 1 book, 0 books, missing drive, stopped book service, phone `390×740` + `Verdana` + `>= 44px` press targets + search box/first result/bottom menu visibility + phone relay `← Back to Argos` in header and reader drawer.
  - `node scripts/smoke-dashboard-browser.mjs` — **PASS** (exit `0`, `32s`).
  - `node scripts/smoke-places-browser.mjs` — **PASS** (exit `0`, `2m13s`).
- **CSP, token, privacy, and Python-untouched scan (`git diff 47346cb`):**
  `0` added `.style.`/`style=` hits, `0` added session token placeholders in JS, `0` privacy hits, `0` existing Python files modified.

## Screenshots inspected (outside repo in `work/ui-round14-data/after/`)

All 18 final captures reported `over=0`:
- Library desktop (`1280×860`): `d-home.png` (`1113px`), `d-search-water.png` (`1009px`), `d-search-water-verdana.png` (`1010px`), `d-guide-from-search.png` (`860px`), `d-search-empty.png` (`860px`), `d-drive-missing.png` (`860px`), `d-book-down.png` (`860px`), `d-no-books.png` (`860px`), `d-one-book.png` (`862px`).
- Library narrow (`390×740`): `n-home.png` (`1642px`), `n-search-water.png` (`1246px`), `n-search-water-verdana.png` (`1246px`), `n-guide-from-search.png` (`740px`), `n-search-empty.png` (`740px`).
- Archive pages (`1280×860` and `390×740`): `d-archive-search.png` (`1122px`), `d-archive-map.png` (`860px`), `n-archive-search.png` (`1752px`), `n-archive-map.png` (`740px`).

Visual review caught and led to fixes in `b2e1a95` for `"1 books"` pluralization, `Today’s finds` showing an empty card when the book service was down, and `no-books` claiming the drive was disconnected when no problem was reported. (Chromium `fullPage: true` renders the `position: fixed` phone bottom nav bar mid-image in narrow captures; this is a normal capture artifact.)

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted feeds only; no real archive drive, real Kiwix server, or real guide folder was accessed.
- Firefox and physical phone Safari/Edge rendering remain unchecked.
- Desktop Library (`http://127.0.0.1:8090/`) has no return link to Argos until a safe server-side handoff exists.

## Next ready item

Claude review of `47346cb..HEAD` on `ui/library` before merging or pushing; optional future server change for a safe desktop Library → Argos return link.

## Review and corrections (Claude)

Sections above describe the pages as Antigravity left them. These parts changed in review, after drawing the page with real search answers from the archive computer (public questions only; none of that data is in the repository):

- **Top matches is now `Closest titles`.** Taking the first hit of each shelf in shelf order put a cooking question about carrots first for "photosynthesis" and a gas fireplace near the top for "napoleon". The section now lists pages whose title has every word typed: the same title first, then titles that start with the words, then the rest. The order inside each shelf is still the server's. If no title fits, the section does not appear.
- **Answers show as they arrive.** The page waited for all shelves, and one took 5.4 seconds. The first answers now show after half a second. Later shelves are added at the end, so nothing already on screen moves in the shelf list. `Closest titles` stops changing once the owner has scrolled.
- **Previews.** The table and checklist rule now applies only to guides, by kind. It had also dropped ordinary sentences from books and historical cookbooks. A preview from the owner's own guides is left out whenever it contains a flattened table cell.
- **Labels.** `Historical cookbook`, `Cooking reference` and `Source document` are back; they had become `Recipe` and `Guide`. Pages from books can also say `Question`, `Dictionary`, `Book`, `Map` or `Simulation`.
- **Missing drive.** The Kitchen shelf says `books only` or `recipes only` when half of it is unavailable, so the banner no longer contradicts itself.
- Library version is 1.2.0.

Known gap: if only the second archive drive is missing, the server reports no problem, because it lists books from the book service's catalog. That needs a server change.

Checks after review: 186 of 187 Python files passed in the full run. `test_dashboard_shakedown` failed once with a dropped connection (`WinError 10053`): the server refuses a request before reading its body and Windows can close the socket first. It then passed 15 of 16 repeats, some of them under load; this branch does not touch that code. Node 95 of 96 (the `typebox` package is missing here); Library, dashboard and places browser checks pass. Not checked: Firefox, a real phone, and the Library running on the archive computer with these files.

## Follow-up after the live check (Claude)

Version 1.2.0 was installed on the archive computer and tried in its own Firefox. Fast shelves could fill all four places in `Closest titles` before a slow shelf sent the exact title. While shelves are still answering, only an exact title may now take a place; the rest are chosen once every shelf has answered. Version 1.2.1. Firefox also split some results across the two columns and left a gap between the title and the text. Each result now stays whole: measured in that Firefox over 140 widths, the gap appeared in all four searches before the rule and in none with it.

## Missing second archive drive (Claude, version 1.3.0)

This closes the known gap above. The Library remembers which books it last saw on each further archive drive, in `drives.json` beside the saved items. If that drive is absent, empty or pulled out, the page says so, says how many books are affected and what still works, and takes those books off the shelves. A computer that has never had a second drive gets no warning. If the drive is back but the book service has not loaded it, the page says to open Argos Library from the desktop.

- `open-library.sh` now restarts the book service when its books differ from the books on the connected drives. Before, a reconnected drive's older files did not count as new, so its books stayed missing.
- An open page looks again when the owner moves to another view or comes back to the tab, at most twice a minute.

Checked with stand-in drives only. The restart rule was tried read-only on the archive computer: it found no difference with both drives connected. Not checked: unplugging a real drive.

## Keeping your place in a guide (Codex, version 1.4.0)

Codex wrote the reader change in PR 397. This change only raises the version so it can be installed.

- Changing the text size, or going back to a guide, keeps the same passage under the reading line.
- The section list and page tools stay in reach while a guide scrolls. On a small screen the tools open as a drawer.
- The current text size is shown as a percentage. Selecting it returns to 100%.
