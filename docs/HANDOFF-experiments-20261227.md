# Handoff: Argos experiments story and run-vs-bar view (Round 8)

Branch: `ui/experiments` (base `07a279d`, worktree `work/experiments`)
Attributed to: coding agent (implementation and checks), following the Round 8 brief. No push, PR, real test, or real model call was made.

## Commits (in order)

1. `950ca68` — `Lead Argos experiments with the idea, result, and reason` (`workspace.js`, `evolution.html`, `evolution.js`, `evolution.css`)
2. `f43260f` — `Show each run beside the bar and fold detailed run counts` (`evolution.html`, `evolution.js`, `evolution.css`)
3. `ac1aa7e` — `Replace experiment dropdown with real list and separate rehearsals` (`evolution.html`, `evolution.js`, `evolution.css`)
4. `a24e093` — `Fold secondary panels, mask held-out ids, and keep focus on refresh` (`evolution.html`, `evolution.js`, `evolution.css`)
5. `190c40f` — `Use plain experiment titles on Home and Models links` (`home.js`, `models.js`)
6. `df85ff1` — `Polish experiments layout, error state, distinct ids, and browser checks` (`workspace.js`, `evolution.html`, `evolution.js`, `evolution.css`, `scripts/smoke-places-browser.mjs`)
7. This commit — `docs/HANDOFF-experiments-20261227.md` (committed last as the completion signal).

## What changed

### 1. Shared plain experiment title (`workspace.js`)
- Added `argosWorkspace.formatExperimentTitle(item, peers)` beside `formatSuiteTitle()`.
- Turns `"Instruction change ..."` into `"New instructions for <Test> · <Date>"`, shortens other titles while keeping the test name and date, leaves rehearsals labeled as invented examples, and disambiguates two real experiments sharing the same base title and date using the first differing 6-character ID slice (falling back to ordinal if one is a prefix of the other) so shared prefixes and suffixes never collide.

### 2. The answer at the top of one experiment (`/evolution`)
- Plain heading with the raw title, full ID, and suite in small `13px` text underneath.
- Exact reading order: **The idea** (full hypothesis, marked as the experiment's own words), **Result** (one sentence from the verdict only), and **Why it was or was not kept** (from `keep_check`).
- Prints both score bars in plain text: every run with the change against `practice_needed`, and the held-out guard against `heldout_needed`.
- When both `practice_met` and `heldout_met` are true, notes that format errors are not in this record and that the verdict above is the only source for whether the change was kept (never claims a change qualified or would have been kept, and never claims a change helped or caused a score).
- When `keep_check` is null: says score checks are not recorded yet during replay, says the rule check is not ready while running, or states `"This record does not hold each run’s score."` and summarizes what it does hold.

### 3. Each run against the bar (`/evolution`)
- Replaces the 8-counter grid as the primary view with a CSP-safe SVG bar chart (no inline styles; uses SVG attributes and CSS classes) aligned with plain text numbers on every row (`Before, run 1`, `With the change, run 1`, `met`/`short`).
- Held-out scores appear below it, smaller, as totals only (zero held-out question IDs).
- Running experiments and early replay steps show finished runs recorded so far without a verdict or bar line.
- Moves the 8 counters into a closed `<details id="arms-drawer">` (`Detailed run counts`), using plain words (`Before`, `With the change`, `Time`, `Timeouts / errors / replaced`), and removes the old `style.setProperty` inline-style calls.
- Replaces `"Unverified / mismatched: ..."` with a calm plain sentence explaining what was not recorded or verified and stating that this page does not claim the two sides had identical settings.

### 4. Experiment list and separate rehearsals (`/evolution`)
- Replaces the `<select>` dropdown with a newest-first list beside (desktop) or above (phone, scrollable at `max-height: 220px`) the open experiment.
- Shows a dynamic count line computed from real records (never hard-coded verdicts; unknown verdicts appear verbatim).
- Places invented rehearsal examples inside a closed `<details id="evo-rehearsal-drawer">`, never mixed into the real list or count.
- When there are no real experiments, explains honestly that none are recorded yet and how Argos creates one.

### 5. Secondary drawers, replay, switching, failed restore, and layout polish (`/evolution`)
- Keeps timeline replay, question-by-question comparison, hypothesis details / who ran what, validation/rule/memory cards, and the full event log below, closed by default, arranged in a 2-column grid on desktop (`details[open]` spans full width).
- Masks held-out question IDs inside `#cases-body` and `#case-detail` as `"Held-out question (run N)"`.
- During replay, reads title, hypothesis, verdict, `keep_check`, and runs strictly from the step projection `v` (never filling in from `listData`).
- Switching experiments stops playback, resets replay step, closes `#replay-drawer` and `#cases-drawer`, clears old question details/bars/tables, updates `?id=`, removes `seq`, and ignores stale responses.
- Preserves keyboard focus, open drawers, and scroll position on the 15-second refresh by updating list rows in place and guarding `#cases-body`, `#turning-points`, and `#event-log-list` with signatures.
- Keeps the failed-restore alert (`#halt-banner`) loudest at the top, showing expected vs actual hash prefixes when present.
- Hides empty story blocks and drawers on the initial `503` error and empty states, adds `prefers-reduced-motion: reduce`, and keeps verdict pills single-line (`white-space: nowrap; flex: none`).

### 6. Home and Models (`home.js`, `models.js`)
- Home and Models now display the same `argosWorkspace.formatExperimentTitle()` plain title and keep linking to `/evolution?id=<experiment_id>`.
- When Home falls back to `GET /api/evolution` because a rehearsal occupied `activity.evolution.latest`, it passes the real experiments list as `peers` so same-day titles disambiguate.

## What was left alone and data gaps

- No changes to `evolution.py`, `evolution_recorder.py`, `evolution_rehearsals.py`, `instruction_changes.py`, scoring, evaluation, campaign, storage, or any server route.
- **Format errors absent from records:** `keep_check` covers score checks only; the page states this explicitly whenever both score checks are met.
- **Proposer omitted in real records:** real records leave the proposer out; the page never fills it in.
- **Home sibling disambiguation:** on the normal path, `activity.evolution.latest` carries only one experiment (no siblings), so Home can only disambiguate two same-day same-test experiments when it fetches `GET /api/evolution` (the rehearsal fallback path).
- **Pre-existing missing package:** `tests/test-improvement-plugin.mjs` requires `typebox`, which is not installed in this checkout.

## Checks run

- **Python (`py -3.14 -B -m unittest`, `PYTHONPATH=runtime;tests`, `PYTHONUTF8=1`, Git `usr/bin` appended to `PATH` for `openssl`, 12 workers, one file per process, excluding `test_hands_off_runtime_update`):**
  First 12-way parallel sweep reported `FILES=187 PASSED=186 FAILED=1 TESTS=2057`, with `test_lab.py` hitting a transient loopback `ConnectionAbortedError: [WinError 10053]`. Re-running `py -3.14 -B -m unittest tests.test_lab` alone passed: `Ran 12 tests in 2.377s — OK` (**187/187** files passing).
- **Node (`node --test tests/*.mjs`):**
  `96` tests across `15` files: `95` pass, `1` fail (`tests/test-improvement-plugin.mjs` — `ERR_MODULE_NOT_FOUND: Cannot find package 'typebox'`).
- **Browser — `node scripts/smoke-places-browser.mjs`:**
  **PASS** (`58s`). Updated `advanced()` to pass a real list entry to `**/api/evolution` alongside `**/api/evolution/*`, and added `experimentsPage()` covering real-shaped put-back-despite-higher-total, Idea → Result → Why order, `keep_check` explanation and met/short bar text, dynamic verdict counts including an unknown verdict, separate closed rehearsals, distinct same-day same-test titles, masked held-out IDs (both main view and closed table), zero inline styles, no forbidden/causal wording, early replay not leaking `listData`, switching experiments closing drawers and clearing `seq`/question, focus- and drawer-preserving refresh, kept, both-met-not-kept, no `keep_check`, running without bar/verdict, failed restore banner, only rehearsals, failing `503` feed, phone `360px` fit and height `< 2220px`, and Home plain title + `?id=` link.
- **Browser — `node scripts/smoke-dashboard-browser.mjs`:**
  **PASS** (`36s`).
- **Syntax checks:** `node --check` passed on `workspace.js`, `evolution.js`, `home.js`, and `models.js`.
- **CSP, token & privacy scan (`git diff 07a279d -- ':(exclude)docs/*'`, `.style.` grep on `evolution.js`, `SESSION_TOKEN` grep on `home.js` and `models.js`):**
  `0` inline `.style.` mutations in `evolution.js`, `0` literal token placeholders in touched JS, `0` private values or real experiment IDs/text.

## Screenshots inspected (outside repo in `work/ui-round8-data/after/`)

First capture caught mid-word pill wrapping, a shared suffix on two same-day IDs, empty drawers on `503`, desktop `1434px` (`1.67` screens), and phone `3204px` (`4.33` screens). All five were fixed in `df85ff1` and re-captured; every refreshed capture reported `over: 0`, `tiny: 0`, `errs: 0`:
- `d-evo-real.png` (`1280×860`): `1282px` (`1.49` screens; target `< 1.6`)
- `d-evo-no-kc.png` (`1280×860`): `1239px` (`1.44` screens)
- `m-evo-real.png` (`360×740`): `2141px` (`2.89` screens; target `< 3.0`)
- `d-evo-both-met.png` (`1280×860`): `1274px` (`1.48` screens)
- `d-evo-kept.png` (`1280×860`): `1196px` (`1.39` screens)
- `d-evo-running.png` (`1280×860`): `960px` (`1.12` screens)
- `d-evo-halt.png` (`1280×860`): `1344px` (`1.56` screens)
- `d-evo-replay.png` (`1280×860`): `960px` (`1.12` screens)
- `d-evo-empty.png` (`1280×860`): `860px` (`1.00` screen)
- `d-evo-error.png` (`1280×860`): `860px` (`1.00` screen)

Note: Chromium `fullPage: true` places the `position: fixed` mobile bottom nav bar mid-image in `m-evo-real.png`; this is a capture artifact.

## Remaining uncertainty

- Verified in headless Chromium against fixture servers and intercepted real records only; no real experiment or test run was started, and Firefox and a real iPhone Safari remain unchecked.
- `m-evo-real.png` sits at `2141px` (`2.89` screens), so adding further vertical content to the open card on phone would approach the `2220px` (`3.0` screens) ceiling.
- `d-evo-real.png` is `1282px` (`1.49` screens) and `d-evo-halt.png` is `1344px` (`1.56` screens), leaving modest headroom under `1376px` (`1.6` screens).
- `d-evo-both-met.png`, `d-evo-running.png`, `d-evo-replay.png`, and `d-evo-empty.png` were re-captured cleanly after `df85ff1` (heights/metrics printed); visual inspection covered `d-evo-real`, `m-evo-real`, `d-evo-no-kc`, `d-evo-kept`, `d-evo-halt`, and `d-evo-error` after `df85ff1` (plus all 10 before `df85ff1`).

## Next ready item

Claude review of `07a279d..HEAD` on `ui/experiments` before merging or pushing; optional spot-check on Firefox and iPhone Safari, and optional server-side inclusion of format-error counts alongside `keep_check` and sibling disambiguation on Home's activity summary.

## Review by Claude (AI review, 2026-12-27)

Reviewed `07a279d..92fe551` by reading every change and opening the page with the five real saved experiments. The structure, the run-against-the-bar picture, the separate rehearsals and the masked held-out ids were kept as built. Fixed in the review commit:

- **Refresh moved the page.** The scroll position was read before the request, so scrolling during the 15-second refresh was undone when it arrived. It is now read just before drawing.
- **Earlier experiment under a new choice.** While another experiment loaded, or if it failed to load, the first one's title, idea and result stayed. The story is now cleared, and a failure says so.
- **Dead links.** `?id=` for an experiment that is not saved here silently opened the newest one. The page now says that.
- **Phone list.** Rows were squeezed to 44 px and cut off the title, idea and scores.
- **Higher total, still put back.** Both totals are now shown, with the reason the total does not decide it.
- **Wrong or doubled words.** "All passed 26/48" is now "Right"; finished experiments no longer say "Live"; the verdict has one name in the list and in the card; the result no longer repeats the title above it; an unknown verdict is shown, not dropped; missing settings are listed once.
- **Keyboard and screen readers.** Space on a closed section started playback instead of opening it. List rows were announced as list items, not buttons.
- **Same-day names** use the time of day when that is enough to tell them apart, and the id only when it is not.

Each has a browser check in `scripts/smoke-places-browser.mjs`. Not tried in Firefox or on a real phone.
