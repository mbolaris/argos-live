# Handoff: Face-off stability, reveal, head-to-head record, and fast start (Round 12)

Branch: `ui/face-off` (base `05526bb`, worktree `work/face-off`)
Attributed to: coding agent (implementation and checks), following the Round 12 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `a876c1b` — `Patch Face-off answer cards in place and persist rounds across reloads` (`runtime/argoslive/web/static/faceoff.html`, `runtime/argoslive/web/static/faceoff.js`, `runtime/argoslive/web/static/places.css`)
2. `476f5bb` — `Add blind reveal badges, calm reveal motion, and clear next steps on Face-off` (`runtime/argoslive/web/static/faceoff.js`, `runtime/argoslive/web/static/places.css`)
3. `f4bf2ee` — `Add head-to-head bar, other pairs, recent votes, and folded totals on Face-off` (`runtime/argoslive/web/static/faceoff.html`, `runtime/argoslive/web/static/faceoff.js`, `runtime/argoslive/web/static/places.css`)
4. `fbb464a` — `Compact Face-off start form with judging prompts and inline guards` (`runtime/argoslive/web/static/faceoff.html`, `runtime/argoslive/web/static/faceoff.js`, `runtime/argoslive/web/static/places.css`)
5. `fd0f4bd` — `Use Pairs heading when no pair is chosen and add Round 12 Face-off checks` (`runtime/argoslive/web/static/faceoff.js`, `scripts/smoke-places-browser.mjs`)
6. This commit — `docs/HANDOFF-face-off-20261227.md` (committed last as the completion signal).

## What changed

### 1. A round that holds still (`/faceoff`)
- Replaced full card replacement on every `0.7s` poll with persistent `#answers` cards keyed by `round.id` and patched strictly when a card's own state, text, model, timing, rate, or pick changes. Selected text, scroll position, and keyboard focus inside a finished Answer A stay intact while Answer B finishes.
- Added a calm live status bar showing `#says` (updated only when the active answer or phase changes) and a non-live `m:ss` clock (`#elapsed`, labeled `Elapsed` when started on this page and `On this page` after a mid-round reload). No percentage, no time-left estimate, no model name, size, speed, or `seconds` word inside `#round` before the vote.
- Restored `answering`, `ready`, `voted`, and `failed` rounds across reload; when the server reports `round: null`, shows setup with no mention of a round.
- Kept `round.question` on stopped/failed rounds with `Ask this question again` (one press fills `#question`).
- Preserved answers and vote buttons on failed `POST /api/faceoff/vote` responses, and guarded in-flight vote replies with `voteSeq`, `round.id`, and `pagehide` so leaving the page never paints stale state.
- Fixed singular `1 second with loading` vs `N seconds with loading`.
- Zero questions or answers are saved anywhere, including `localStorage` or `sessionStorage`.

### 2. The reveal
- Kept equal side-by-side cards on desktop (`stacked` on narrow windows) with keyboard-accessible vote buttons directly beneath (`A is better`, `B is better`, `Too close to call`).
- Revealed model labels with `Picked` (winner) or `Tie` (both cards on a tie) badges, time with loading, and speed in tokens a second (never calling one model `faster` or `slower` from time including loading).
- Added a calm `0.3s` reveal animation (`.duel.is-revealed`) disabled under `@media (prefers-reduced-motion: reduce)`. No sound.
- Provided clear post-vote actions: `Ask these two again` (same models, empty question), `Ask this question again` (same models and question), and `Change models` (focuses `#first`). Failed/stopped rounds offer `Ask this question again`, `Ask another question`, and `Change models`.

### 3. The record
- Placed `#h2h` first inside `#standings`, following the currently selected pair (or the voted round's pair; hidden during blind `answering`/`ready` rounds so nothing hints at the active models). Renders a CSP-safe full-width SVG stacked bar (`amber` / `slate` / `teal`) plus counts in words.
- Shows `Only N round(s) so far — too few to read much into.` under 10 rounds, `Based on your picks over N rounds.` from 10 rounds on (never calling a model `the better model`), and an empty-pair message at 0 rounds.
- Listed `Other pairs` (titled `Pairs` when `#h2h` is hidden), then `Last 10 votes` with dates and the explicit note `Only votes are saved here, never questions or answers.`
- Folded mixed-opponent totals (`#scores`) inside a closed `<details id="totals-fold">`.
- When nothing has been voted yet, shows one line explaining what will appear in `#standings`.

### 4. A start that takes ten seconds
- Compacted `#setup` so the question box, 4 example buttons in a 2×2 grid, both model selects, and `Start the face-off` all fit comfortably above the fold at `1280×860` (`startBtnBottom=670px`).
- Replaced examples with 4 judging prompts needing no current facts and avoiding medicine, safety, or law (short explanation, plan with a limit, rewrite, small piece of code). Clicking fills `#question` without starting.
- Disabled `Start the face-off` and displayed `Pick two different models to start a face-off.` when both dropdowns match.
- Kept the slow-model label in `<option>` and added a visible `#slow-note` below `.pair` when either selected model exceeds `24e9`.
- Showed server refusals on `POST /api/faceoff/start` verbatim in `#start-note` next to the button while keeping `#question` intact. Styled `#trouble` with `.adv-error` for offline and single-model states.

## What was left alone and data gaps

- No changes to `faceoff.py`, any server route, scoring, evaluation, campaign, or storage. Phone continues never to offer `/faceoff`.
- **Start timestamp absent on `round`:** `faceoff.py` does not send a start timestamp or `elapsed` field on `round`, so reloading mid-round labels the client clock `On this page m:ss`.
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  `FILES=187 PASSED=187 FAILED=0 TESTS=2063` (`1m22s`, exit `0`).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Syntax:** `node --check runtime/argoslive/web/static/faceoff.js` exited `0`.
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  **PASS** (exit `0`). Updated `faceoff()` to click `Ask these two again` (preserving every blind leak check verbatim) and added `faceOffRound12()` using raw `{ a, b, pick, when }` rows aggregated by `faceoff.py`'s exact rules. Covers: empty state, start button above `860px`, example fill without starting, same-model guard, 3-model slow warning, `409` start refusal keeping question, text selection and DOM node survival in Answer A while Answer B progresses, zero blind leaks while answering, reload in all 4 phases (`answering`, `ready`, `voted`, `failed`), stop keeping question on retry, cut + empty + long answers fitting at `390px`, failed vote keeping answers and buttons, tie badges, reveal avoiding `faster`/`slower`, `localStorage.length === 0`, leaving mid-vote (`pagehide`), 1/9/10/40 vote thresholds, head-to-head following 3-model dropdown changes, offline server, and single model installed.
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (exit `0`).
- **CSP, token, and privacy scan (`git diff 05526bb`):**
  `0` `.style.`/`style=` lines in `faceoff.js`/`faceoff.html`, `0` literal `SESSION_TOKEN` placeholders in JS, `0` private values, hostnames, emails, personal paths, or real run IDs.

## Screenshots inspected (outside repo in `work/ui-round12-data/after/`)

All 16 captures reported `errs=0`, `over=0`, `tiny=0` (`1280×860` desktop, `390×740` narrow):
- `d-fo-empty.png`: `860px` (`1.00` screen, `startBtnBottom=670px`)
- `n-fo-empty.png`: `1281px` (`1.73` screens)
- `d-fo-same-model.png`: `1420px` (`1.65` screens)
- `d-fo-refused.png`: `860px` (`1.00` screen)
- `d-fo-10votes.png`: `1530px` (`1.78` screens)
- `n-fo-10votes.png`: `2272px` (`3.07` screens)
- `d-fo-answering.png`: `1269px` (`1.48` screens)
- `n-fo-answering.png`: `1956px` (`2.64` screens)
- `d-fo-ready.png`: `1442px` (`1.68` screens)
- `n-fo-ready.png`: `2277px` (`3.08` screens)
- `d-fo-voted.png`: `1378px` (`1.60` screens)
- `n-fo-voted.png`: `2191px` (`2.96` screens)
- `d-fo-tie.png`: `1378px` (`1.60` screens)
- `d-fo-failed.png`: `1215px` (`1.41` screens)
- `d-fo-offline.png`: `860px` (`1.00` screen)
- `d-fo-one-model.png`: `860px` (`1.00` screen)

Visual review caught the `Other pairs` heading appearing when `#h2h` was hidden (changed to `Pairs`, re-captured and verified in `d-fo-answering.png`) and an inconsistent mock winner in the capture script's `recent10` fixture (fixed so every mock vote matches its pair). Chromium `fullPage: true` places the `position: fixed` phone nav bar mid-image in `n-fo-*.png` (normal capture artifact).

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted responses only; no real Face-off round or real model was started, and Firefox and real narrow-window Safari/Edge remain unchecked.
- Mid-round reload elapsed clock restarts at `On this page 0:00` until `started_at` / `elapsed` is added server-side to `round`.

## Next ready item

Claude review of `05526bb..HEAD` on `ui/face-off` before merging or pushing; optional future server addition of `elapsed` on active `round`.

## Review and corrections (Claude, 2026-12-27)

Each fault was reproduced in Chromium before it was changed, and each now has a check in `scripts/smoke-places-browser.mjs` (`faceOffHolds`).

- If a vote was counted but its reply was lost, the page kept asking for the vote and refused every try. It now asks the server what happened and shows the result.
- `Start the face-off` could be pressed twice while the first press was still being answered.
- A stopped round and `Change models` went back to the suggested models. The page now starts from the two chosen last.
- One failed load after `Ask this question again` returned to the old round and dropped the question.
- A round started in another tab left the page empty. It is now shown.
- After the browser's Back button, a page kept in memory stopped updating.
- The record stayed in view while the choice was blind. It is hidden until the vote, because seeing who usually wins colours the choice.
- Other pairs read "2 wins · 1 tie · 1 win" without saying whose. Each count now has its model's name.
- The clock restarted after a reload. The server now sends the time so far (`elapsed`, only while answering), so the clock carries on.

Not checked: Firefox, and a real round with real models.
