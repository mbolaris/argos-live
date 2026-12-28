# Handoff: Play drafts, thinking tools, grouped start page, and milestones (Round 11)

Branch: `ui/play` (base `f0599a8`, worktree `work/play`)
Attributed to: coding agent (implementation and checks), following the Round 11 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `c6cc837` — `Keep Play entries across navigation and reloads with undoable Start again` (`runtime/argoslive/web/static/play.js`, `runtime/argoslive/web/static/places.css`)
2. `19945d2` — `Add clue crossing, board elimination notes, and phone jump bar` (`runtime/argoslive/web/static/play.js`, `runtime/argoslive/web/static/places.css`)
3. `5bab679` — `Lead Play with next puzzle, score bars, and compact grouped lists` (`runtime/argoslive/web/static/play.html`, `runtime/argoslive/web/static/play.js`, `runtime/argoslive/web/static/places.css`)
4. `6523433` — `Add standings, one-time milestones, and honest tie wording on Play wins` (`runtime/argoslive/web/static/play.js`, `runtime/argoslive/web/static/places.css`)
5. `f0207f7` — `Fix Play score bars, phone lock dials, error card, and add browser checks` (`runtime/argoslive/web/static/play.html`, `runtime/argoslive/web/static/play.js`, `runtime/argoslive/web/static/places.css`, `scripts/smoke-places-browser.mjs`)
6. This commit — `docs/HANDOFF-play-20261227.md` (committed last as the completion signal).

## What changed

### 1. Never lose what was entered (`/play`)
- Kept `argos.play` on phone strictly in its existing `{ [id]: { tries, solved, first, hint } }` format and added defensive validation ignoring unknown puzzle IDs and malformed rows.
- Stored in-progress entries separately under `argos.play.work` (per puzzle: `answer`, `clues`, `elim`), wrapped in `try/catch` so blocked, full, or corrupted `localStorage` never breaks the page.
- Saved drafts only after user interaction (`code` puzzles do not mark a puzzle started merely from opening it). Restores dials, placed board names, chosen options, typed answers, and selected records across Back, opening another puzzle, and reload.
- Added `Start again` (no confirmation prompt; clears that puzzle's entries, clue marks, and board notes without touching `tries`) with an immediate `Undo` action right after clearing, or `Nothing entered yet.` when empty.
- Cleared draft state once a puzzle is solved; solved puzzles still open as solved without stale drafts.
- Removed the two pre-existing inline `.style.` assignments from `play.js` (replaced with `.try-mark` and `.board-tray`).

### 2. Tools to think with
- Made every clue rule a `44px` toggle button (`aria-pressed`) that crosses the clue out with `line-through` and shows a `Used` pill for visual and screen-reader clarity. Tapping again clears it.
- Added a closed `<details>` panel (`Notes: rule out names`) inside `board` puzzles so players can mark names out per slot (`✕ <Name> (out)` + `aria-pressed`) with `44px` targets and no horizontal scrolling. Notes never block placing a name and never hint whether a note is right or wrong.
- Added a sticky phone jump bar (`<= 900px`) with `Clues` (hidden when a puzzle has no clues section), `Earlier tries` / `Records`, `Lock` / `Answer`, and a `Hide clues` / `Show clues` toggle, honoring `prefers-reduced-motion`.

### 3. Start page that says what to do next
- Led `#shelf` with one featured puzzle card: started puzzles (`In progress` kicker, `Carry on` button) come first, then prior-tried unsolved puzzles, then the first unsolved puzzle that beat both models, then any remaining unsolved puzzle, or `All 30 puzzles solved`.
- Displayed compact SVG score bars (`You`, `Qwen3.8`, `Qwen4` out of 30) with numbers in words and the explicit condition line `Models had one try each. You get as many as you like.` (zero streaks, points, daily goals, or reminders).
- Grouped puzzles into `Reasoning`, `Planning`, and `Documents` with per-group `X of Y solved` counts in 3 columns on desktop and single-line `44px` rows on phone. Filters (`Beat both models`, `Not solved yet`, `Solved`, `All 30`) work alone and with the groups, hiding empty groups.
- Fixed the `.dials` class collision on phones (`.lock .dials` stays horizontal) and the `.score div` specificity override so the score rows stack horizontally in 3 compact lines.

### 4. A win worth having
- Preserved the model comparison table and honest beat/tie logic: `beat` appears only when a model missed at least one field; split results say `You beat <model> and tied <other>.` and both-right ties say `Solved. Both models got this one too.`
- Added current standings bars inside `.won`, tries count, and one-time non-blocking milestone pills persisted under `argos.play.milestones` (only earned when saved successfully, never on reopening a solved puzzle): first puzzle solved, first puzzle that beat both models, finished group, all 15 beat-both puzzles, and all 30 solved.
- Kept one clear next step (`Next: <title>`, or `Back to all puzzles` when all 30 are solved) and a short `.won.is-fresh` fade/lift disabled under `prefers-reduced-motion: reduce`. No sound.
- Styled `#trouble` with `.adv-error`.

## What was left alone and notes

- No changes to `play.py`, `play-puzzles.json`, the puzzle block in `tests.js`, scoring, evaluation, campaign, storage, or any server route.
- No puzzle answers were stored, logged, or written into code, tests, screenshot names, or this handoff.
- Pre-existing missing package: `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  12-way sweep reported `FILES=187 PASSED=186 FAILED=1 TESTS=2060`, with `test_lab.py` hitting a transient loopback `ConnectionAbortedError: [WinError 10053]`. Re-running `py -3.14 -B -m unittest tests.test_lab` alone passed: `Ran 12 tests in 2.474s — OK` (**187/187** files passing).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Syntax:** `node --check runtime/argoslive/web/static/play.js` exited `0`.
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  First run alongside the 12-way Python sweep timed out in `tuneup()` (`#setup` under CPU contention); re-run alone after the Python sweep passed (**PASS**, exit `0`), including all 30 puzzles solved at phone `360px` plus new `playRound11()` covering: desktop `< 1118px` and phone `390×740 < 1480px` start-page heights, `360px` zero overflow, no forbidden words (`easy`, `hard`, `streak`, `daily goal`, `points`, `reminder`), filters + empty-group hiding, draft persistence across Back/other puzzle/reload for all 4 kinds (`code`, `board`, `form`, `docs`), clue mark toggle on & off, board elimination note not blocking placement and surviving reload, `Start again` + `Undo` on two puzzles plus empty `Start again`, `localStorage` throwing/full/`QuotaExceededError`/broken JSON/unknown puzzle ID/old `argos.play` format, desktop `POST /api/play` `503` withholding milestones, one-time milestone deduplication across reload, split tie wording (`You beat Qwen4 and tied Qwen3.8.`), full tie wording (no `beat`), and initial `503` loading error.
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (exit `0`).
- **CSP, token, and privacy scan (`git diff f0599a8`):**
  `0` `.style.`/`style=` lines in `play.js`/`play.html`, `0` literal `SESSION_TOKEN` placeholders in JS, `0` private values, hostnames, emails, personal paths, or puzzle answers.

## Screenshots inspected (outside repo in `work/ui-round11-data/after/`)

Initial captures caught `.score div` overriding `.play-score-row` (pushing `p-play-empty.png` to `1707px`) and `.dials` stacking lock dials vertically on phones (`p-play-code.png` `1704px`). After fixing both, tightening phone spacing, removing the doubled `Carry on` kicker, hiding the empty `Clues` button on `code` puzzles, and styling `#trouble` with `.adv-error`, all 13 captures reported `over=0`, `tiny=0`:
- `d-play-empty.png` (`1280×860`): `860px` (`1.00` screen; target `< 1.3`)
- `d-play-all30.png` (`1280×860`): `1064px` (`1.24` screens; target `< 1.3`)
- `d-play-started.png` (`1280×860`): `860px` (`1.00` screen)
- `d-play-all30-solved.png` (`1280×860`): `896px` (`1.04` screens)
- `d-play-board.png` (`1280×860`): `1279px` (`1.49` screens)
- `d-play-win.png` (`1280×860`): `1218px` (`1.42` screens)
- `d-play-error.png` (`1280×860`): `860px` (`1.00` screen; expected simulated `503` console log)
- `p-play-empty.png` (`390×740`): `1443px` (`1.95` screens; target `< 2.0`)
- `p-play-started.png` (`390×740`): `1443px` (`1.95` screens; target `< 2.0`)
- `p-play-code.png` (`390×740`): `1272px` (`1.72` screens)
- `p-play-board.png` (`390×740`): `1944px` (`2.63` screens)
- `p-play-docs.png` (`390×740`): `2554px` (`3.45` screens)
- `p-play-win.png` (`390×740`): `1933px` (`2.61` screens)

Note: Chromium `fullPage: true` places the fixed phone nav bar (and sticky `.play-jump` bar when scrolled) mid-image on `p-play-*.png`; this is a normal capture artifact.

## Remaining uncertainty

- Verified in headless Chromium against fixture servers only; Firefox and real iPhone Safari remain unchecked.
- `p-play-empty.png` sits at `1443px` (`1.95` screens), leaving `37px` headroom under the `1480px` (`2.0` screens) phone target.
- Drafts (`argos.play.work`) and milestones (`argos.play.milestones`) live in browser `localStorage`, so they stay on the browser/device where the player enters them (desktop `tries`/`solved` still sync via `/api/play`).

## Next ready item

Claude review of `f0599a8..HEAD` on `ui/play` before merging or pushing; optional spot-check in Firefox and iPhone Safari.

## Review and corrections (Claude, 2026-12-27)

Each fault was reproduced in Chromium against the fixture servers before it was changed, and each now has a check in `scripts/smoke-places-browser.mjs` (`playKeeps`).

- A right answer that could not be saved lost every entry on reload. The entries now stay until the win is saved, a phone retries the save, and the page says the answers are still there.
- Leaving a puzzle while its answer was being saved showed that win on the next puzzle. The win is now shown only on its own puzzle.
- `Start again` on a phone jumped to the top and left `Undo` and its message off the screen. Both stay in view, `Undo` has the focus, and the notes panel stays open.
- `Records` in the phone jump bar scrolled its heading under the bar.
- `Carry on` offered the first started puzzle in the list. It now offers the one touched last.
- Phone rows showed two scores without saying whose they were. A line above the lists names the models, and screen readers hear them on each row.
- The page promised to keep clue marks in a browser that blocks storage. It now says it cannot. The promise is also gone from puzzles already solved.
- The featured puzzle says what it is about. The one-line descriptions had disappeared from the start page.
- Removed an unused function and an unused style.

Not checked: Firefox and a real iPhone.
