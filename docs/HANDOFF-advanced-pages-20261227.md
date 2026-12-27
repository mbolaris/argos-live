# Handoff: Advanced pages rebuilt to match Home, Play and Models

Branch: `ui/advanced-pages` (cut from `origin/main` at `b623566`).
Attribution: Implemented by coding agent (Antigravity) from `ui-advanced-BRIEF.md`.

One local commit per page, plus this handoff committed last. Nothing was pushed.

## Summary of commits

| Order | Page | Route | Commit | Main changes |
|---|---|---|---|---|
| 1 | Test results | `/tests` | `cfc796c` | Shared `.adv-*` styles added to `places.css`; `tests.html`/`tests.css`/`tests.js` rebuilt with flat slate/serif/amber look, answer-first summary computed from `HARDER_PRACTICE_DATA` (ties stay honest), duplicate `<header>` and `.workspace-activity` strip on `/tests` removed, Qwen4 comparison reports folded into closed `<details>`, plain words ("Test results", "Both missed", "Hit answer limit", "answer key"), `tests.js` parity & data block untouched; `test_harder_practice_ui.py` updated for `class="place hp-tests-page"` and "Live tests" wording. |
| 2 | Run a test | `/shakedown` | `33766a0` | `shakedown.html`/`shakedown.css`/`shakedown.js` rebuilt with `places.css` tokens, duplicate `<header>` and uppercase eyebrows removed, answer-first status line, plain wording ("test" for lap, "setup" for build, "Practice exam" for Exam room), empty card aligned full width, exam palette fixed so status words do not wrap mid-word, pack licence checkboxes/disclaimers/SHA-256/Wilson-interval/raw-count notes all preserved; `smoke-exam-room-browser.mjs` updated from `SECTION TIME ENDED` to `Section time ended`. |
| 3 | Live tests | `/monitor` (phone `/watch`) | `37b2d34` | `monitor.html`/`monitor.css`/`monitor.js` rebuilt without grid background, teal glows, waveform SVG, or `.jump` bar; `.workspace-activity` strip removed on `/watch`; answer-first live status sentence; Model insights, Model comparison and Hardware details folded into closed `<details>`; guarded missing `#machine-link` listener; fixed `.place.adv-page` `.card` and `a.adv-btn-primary` specificity in `places.css` so Play's card layout and link colors do not bleed onto Advanced pages. Baseline rules in `monitor.css` kept compatible with `controls.html`. |
| 4 | Compare models | `/arena` | `3645bcb` | `arena.html`/`arena.css`/`arena.js` rebuilt with `places.css` tokens, uppercase eyebrow and repeat jump/Flight Deck links removed, answer-first sentence, plain labels ("All tests", "Test", "Before and after", "Earlier replaced runs"), replay and replaced runs in closed `<details>`, helpful empty/error states with Check again and Go to Run a test (desktop only). Removed dead listeners for deleted `#history-link` / `#home-link`. |
| 5 | Argos experiments | `/evolution` | `eb89298` | `evolution.html`/`evolution.css`/`evolution.js` rebuilt so `<h1>`, `<title>` and breadcrumb all read "Argos experiments" while the experiment title sits in `<h2>`; answer-first sentence covers rehearsal, kept, rejected, restore-failed, inconclusive/awaiting owner, running and empty states; rehearsal and hard-stop alerts preserved prominently; timeline replay, paired questions table, metadata/provenance, validation/decision/memory and full event log folded into closed `<details>`; keyboard shortcuts, copy-link token stripping and all read-only guarantees intact. |
| 6 | Practice runs | `/practice` | `d14b6b9` | `practice.html`/`practice.css`/`practice.js` moved off `/tests.css` onto `/places.css` + `/practice.css`; duplicate `<header>` and uppercase kicker removed; answer-first status line; plain labels ("Types of mistakes", "What was checked", "Setup · test", "Lookup failed", "Math error", "Made-up source"); empty/error states with Try again and Go to Test results; Types of mistakes and What was checked folded into closed `<details>`; all LAN/offline/provisional-review caveats preserved. |

## What was left alone and why

- Scoring, evaluation, campaign, recorder, results, API endpoints, CSP, tokens, Host/Origin checks and phone read-only behavior were not changed.
- `HARDER_PRACTICE_DATA` and the SHA-256 / JSON scorer parity code inside `tests.js` were not modified.
- `workspace.css` mobile bottom-nav health label (`.argos-health .argos-workspace-label`) remains `12px`, which accounts for the single `tiny: 1` count reported on every mobile page (including untouched `/home`, `/play`, `/models`, `/tuneup`). It was left alone because it is shared shell styling outside the six pages.
- On `/shakedown`, `take-shots.mjs` still counts `small: 8` desktop / `5` mobile from inline links (`upstream licence`, source URL) and 20×20 checkboxes inside closed `<details class="pack-review">` elements (checkboxes sit inside 44px+ `<label>` elements).
- `monitor.js` internal phrases inside folded disclosures (for example, some `Model insights` / `Compare two models` helper strings) and `evolution.js` synthetic data label (`7 / 6 attempts` from the rehearsal fixture) were left untouched to keep change risk low and avoid altering data meaning.
- `controls.html` still loads `monitor.css` and `navigation.js`; it was not part of the six-page assignment.
- No existing Home, Play, Models, Tune-up or Face-off markup/JS was edited.

## Checks run and real results

### Screenshots (`take-shots.mjs`, `serve-places-fixture.py`, 1280×860 and 390×844)

All six pages returned HTTP `200`, `over: 0`, zero `pageerror`s, and exact menu names in `<title>` and `<h1>`:

- `d /tests` — `screens: 2.1`, `over: 0`, `small: 0`, `tiny: 0`
- `m /tests` — `screens: 3.7`, `over: 0`, `small: 0`, `tiny: 1` (shared bottom-nav health label)
- `d /shakedown` — `screens: 1.6`, `over: 0`, `small: 8` (inline links/checkboxes inside closed pack-review details), `tiny: 0`
- `m /shakedown` — `screens: 1.9`, `over: 0`, `small: 5`, `tiny: 1` (shared bottom-nav health label)
- `d /monitor` — `screens: 1.7`, `over: 0`, `small: 0`, `tiny: 0`
- `m /monitor` — `screens: 2.2`, `over: 0`, `small: 0`, `tiny: 1` (shared bottom-nav health label)
- `d /arena` — `screens: 1.3`, `over: 0`, `small: 0`, `tiny: 0`
- `m /arena` — `screens: 1.7`, `over: 0`, `small: 0`, `tiny: 1` (shared bottom-nav health label)
- `d /evolution` — `screens: 1.9`, `over: 0`, `small: 0`, `tiny: 0` (down from `3.3` screens, `28` small, `198` tiny)
- `m /evolution` — `screens: 3.5`, `over: 0`, `small: 0`, `tiny: 1` (down from `6.1` screens, `2` small, `199` tiny)
- `d /practice` — `screens: 1.0`, `over: 0`, `small: 0`, `tiny: 0`
- `m /practice` — `screens: 1.2`, `over: 0`, `small: 0`, `tiny: 1` (shared bottom-nav health label)

Populated-state screenshots were also captured and visually inspected:
- `work/exam-room-browser.png` (from `smoke-exam-room-browser.mjs`, real Proctor fixture) — verified palette items no longer wrap mid-word.
- `d-arena-data.png`, `d-practice-data.png`, `d-monitor-data.png` (in `work/ui-advanced-shots/after/`, synthetic intercepted API responses, `ERRS []`).

### Python unit tests (`PYTHONPATH=runtime;tests`, `py -3.14 -m unittest`)

- `test_harder_practice_ui`: 5/5 passed (0.395s) — includes JSON/SHA-256 scorer parity, zero global leaks, CSS scoping, and privacy checks.
- `test_dashboard_shakedown test_dashboard_shakedown_queue test_shakedown_export test_shakedown_loadout`: 16/16 passed (8.252s).
- `test_remote_monitor test_workspace`: 21/21 passed (5.263s).
- `test_evolution test_evolution_recorder test_workspace`: 34/34 passed (15.898s).
- `test_workspace`: 7/7 passed (4.020s) after Practice runs changes.
- `test_test_view`: 3/3 passed (run with `test_harder_practice_ui` and `test_workspace`, 15/15 total after fixing the restored `Public practice · ` label).
- `test_qemu_private_diagnostics`: 30 run, 27 passed, 3 skipped (`Owner-only Linux diagnostic reads`).

### Browser smoke scripts

- `scripts/smoke-exam-room-browser.mjs`: passed (19/19 checks, re-run after palette fix).
- `scripts/smoke-places-browser.mjs`: passed (four-place menu, honest model names, chat handoff, 30 puzzles at 360px, health light, face-off, tune-up).
- `scripts/smoke-dashboard-browser.mjs`: passed (contrast >= 4.5 on all 13 pages including the six rebuilt pages, 360px tap-through from `/models` to Advanced pages, no script errors; note: requires single-executable `ARGOS_PYTHON` path rather than `"py -3.14"`).
- `scripts/smoke-assistant-trial.mjs`: **FAILED** at line 280 (`Server completed the run but the result card stayed hidden ... result: null, result_state: "rolled-back", TimeoutError`). That script only opens `/` (`index.html`, not any of the six changed pages); it was not re-run on `origin/main` because creating/switching checkouts is outside this worktree's scope.

### Privacy check

- Grepped `git diff origin/main..HEAD` for local paths, hostnames, emails and Tailscale headers: no matches.

## Remaining uncertainty

- All checks ran in headless Chromium on Windows against loopback fixtures. Physical Firefox ESR / iPhone Safari testing and live data from mounted archive/reports drives remain to be verified by the owner/reviewer.
- `smoke-assistant-trial.mjs` failure on `/` was not compared against `origin/main` inside this worktree; Claude should confirm whether it is pre-existing on `origin/main`.
- The populated `d-monitor-data.png` check used a mocked `/api/monitor/watch` payload that omitted a top-level wrapper field, so it verified the idle + collapsed disclosures layout rather than an active running bar on `/monitor`.
- Inline `upstream licence` links inside closed `<details class="pack-review">` on `/shakedown` remain standard inline text links (height ~21px); verify whether touch spacing inside open pack reviews feels comfortable on iPhone.
- `docs/HANDOFF-advanced-pages-20261227.md` is the final commit; nothing has been pushed.

## Review by Claude, 2026-12-27

Corrections made after the review:

- Argos experiments said a refused change "did not help". The keep rule can refuse a change that scored higher, so the sentence now says only what happened to the change. Results waiting for the owner and results that were too close now read differently, and a stopped experiment says so.
- Test results shows the newest run of any test again. The rebuilt page had dropped it with the activity strip. It uses the same activity feed as Home.
- Run a test no longer calls the first pinned setup the "latest", because that list is not in time order.
- Live tests includes the score with the last saved test when there is one.
- `smoke-places-browser.mjs` now opens all six pages on desktop and phone, and checks names, width, the newest run and the experiment sentences.

`smoke-assistant-trial.mjs` passed in the review run on this branch (25 seconds), so the failure reported above did not repeat. Its cause was not found.
Not checked: Firefox, a real iPhone, and pages filled with Toronado's own saved results.
