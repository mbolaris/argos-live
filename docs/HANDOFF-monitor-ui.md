# Live feed `/monitor` UI handoff (Pass 6 followup)

Branch `codex/argos-ui-quality` builds on `1483618` (from `d53c66a`; local
commit only, awaiting Codex review before push or deploy). Static
`monitor.html`, `monitor.css`, and `monitor.js` only — no backend, API,
polling-cadence, or dependency changes.

## Key findings from `remote_monitor.py`
- `elapsed_seconds` reflects the **full workload** (`campaign.elapsed_seconds`,
  `auto_climb.session_started_at`, `lap.started_at`, `queue.started_at`), not
  the current round/stage/step, so dividing `elapsed_seconds / completed` is
  invalid.
- `_activity_snapshot()` reports only Campaign, Auto Climb, Shakedown lap, and
  Shakedown queue; unmonitored host jobs are not included.
- `/api/monitor/watch` never sends `missed_items` or `missed_categories`. It
  sends aggregate `scored_total`/`correct`, reported `pass_streak`/`miss_streak`,
  and `profile.skills` from the last saved lap or round.
- Model names are capped at 256 characters in `remote_monitor.py`.

## Changed paths
- `runtime/argoslive/web/static/monitor.html`, `monitor.css`, `monitor.js`:
  - Preserved literal `<body>`, `navigation.*` tags, 5-second polling cadence,
    `data-watch-only` token guard, `#run-sheet` dialog focus restore,
    `#skills`, `#recent-results`, `#personal-bests`, and `#machine`.
  - Compacted live hero layout to **one visible progress count** (`#run-count`
    paired with accessible `<progress id="run-progress">` using
    `aria-labelledby`, `aria-describedby`, and `aria-valuetext`; `#coverage-ring`
    and `#form-label` stay hidden during live runs, idle saved rounds keep the
    ring) and **one visible model** (`#tested-model`; removed duplicate
    `Completed` and `Model` tiles from `.facts`).
  - Brought `#trouble-spots` and streaks up right below the progress bar so
    they fit cleanly on a 390×844 phone screen; moved `#unmatched` below
    `#running-details`; balanced `.facts` to 3×2 on desktop (`>= 680px`) and
    2×3 on phone.
  - Removed speculative `missed_items` and `missed_categories` parsing,
    DOM nodes (`#trouble-categories`, `#trouble-items`), and CSS.
    `summarizeTroubleSpots(activity, profile)` now shows only real
    `/api/monitor/watch` fields: live aggregate misses (`scored_total - correct`),
    reported `miss_streak` when available (without inferring total misses), and
    `profile.skills` misses explicitly labeled as `Last saved round (not this run)`
    (naming `profile.model` only when it differs from `activity.model`). Never
    infers individual missed items from `current`.
  - Reworded ETA label to `Est. remaining (this stage)` with plain-language
    status notes (`Learning this stage’s pace`, `Current stage only · recent pace`,
    `Timer reset — learning this stage’s pace`, `Back in tab — learning this stage’s pace`,
    `Progress resumed — learning this stage’s pace`, etc.), and matched clock
    scope notes to `(not this stage)`.
  - Hardened `updateEtaTracker()` to reset on:
    - `elapsed_seconds` decreasing even with identical `(kind, title, stage, model, total, completed)`;
    - waiting/paused/cancelling/blocked states (including word-delimited `waiting:*` / `paused-*` states and `Waiting` `#watch-state` pill);
    - stale return from a hidden tab via `visibilitychange` + `markEtaHidden()` even when the wall-clock gap is under 20s (plus existing >20s gap check);
    - stalls clearing `tracker.samples` and setting `stalled = true` before recording any subsequent advance, preventing stall intervals from poisoning later estimates (including when progress resumes on the poll crossing `stallMs`).
- `tests/test-monitor-ui.mjs`: updated tests for plain language and
  current-stage labeling, `elapsed_seconds` decrease reset, waiting/paused/hidden-tab/gap
  resets, stall non-poisoning (both steady-stall and edge-resume cases), real
  aggregate/streak/saved-skill trouble spots, assertion that `missed_items` and
  `missed_categories` are absent from `monitor.js`, and 256-char model tags.

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/monitor.js`: pass.
- `node --test tests/test-monitor-ui.mjs tests/test-archive-atlas-ui.mjs tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 33/33 pass.
- `py -3 -m unittest tests/test_remote_monitor.py tests/test_workspace.py`: 17/17 pass.
- Playwright Chromium verification (zero page errors, zero console errors,
  zero overflow at 320/390/1200 px, zero tokens on `data-watch-only` `/watch`
  and phone views, single `14 / 40` and single long model in live hero,
  trouble spots at y=394–523 and ETA bottom at y=735 above 777 px bottom nav
  on 390×844 phone, `None monitored` idle state, conflict alert withholding
  progress, null counts staying `Not reported`/`—`, API 503 hiding stale panels,
  and keyboard `#run-sheet` `Escape` restoring focus): pass.
- Note: `phone_workspace.py` serves `/watch` with `workspace.js`'s
  `.workspace-activity` banner above `<main>` (outside `monitor.*`, left
  untouched). Phone previews match Pass 6 framing via `data-watch-only`.
- Refreshed gitignored `output/playwright/`: `monitor-running-1200.png`,
  `monitor-running-390.png`, `monitor-idle-390.png`, `monitor-conflict-390.png`.

## Remaining uncertainty & next step
- Tested in Chromium on Windows with synthetic fixtures only; Firefox ESR and
  live Tailscale phone monitoring on Toronado are untested.
- Next: Codex review before push or static hot-deploy.
