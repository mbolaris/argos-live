# Live feed `/monitor` UI handoff (Pass 6)

Branch `codex/argos-ui-quality` builds on `d53c66a` (local commit only;
awaiting Codex review before push or deploy). Static `monitor.html`,
`monitor.css`, and `monitor.js` only — no backend, API, polling-cadence, or
dependency changes.

## Key findings from `remote_monitor.py`
- `elapsed_seconds` reflects the **full workload** (`campaign.elapsed_seconds`,
  `auto_climb.session_started_at`, `lap.started_at`, `queue.started_at`), not
  the current round/stage/step, so dividing `elapsed_seconds / completed` is
  invalid.
- `_activity_snapshot()` reports only Campaign, Auto Climb, Shakedown lap, and
  Shakedown queue; unmonitored host jobs are not included.
- Model names are capped at 256 characters in `remote_monitor.py` (previously
  truncated to 160 by `safe()` in `monitor.js`).

## Changed paths
- `runtime/argoslive/web/static/monitor.html`, `monitor.css`, `monitor.js`:
  - Preserved literal `<body>` for `remote_monitor.py` `data-watch-only`
    injection, `navigation.*` tags, 5-second polling cadence, `#run-sheet`
    dialog (now restoring focus on close), `#skills`, `#recent-results`,
    `#personal-bests`, and `#machine` telemetry.
  - Enforced `phone` guard so `data-watch-only` never sends query tokens.
  - Distinguished `Completed`, `Graded`, and `Correct` fields separately and
    missing vs explicit `0` (stopped turning null counts into `0` or showing
    `0` streaks when idle); used `steps` for speed stages and `items` otherwise.
  - Labeled `Workload clock` with its full-scope note and added conservative
    same-scope `Est. remaining` (`updateEtaTracker()`), requiring >= 2
    advancing intervals over >= 15 s in the exact same `(kind, title, stage,
    model, total)` scope, rounded to coarse minutes `(est.)`, and suppressed
    for speed steps, missing totals, stalled/stale gaps, inconsistent pace
    (`max/min > 2.5`), paused/cancelling, conflicts, or recovery.
  - Added `#trouble-spots` (`summarizeTroubleSpots()`) showing only evidenced
    aggregate miss counts and strictly allowlisted short `item_id` / `category`
    values (no raw prompts/answers; drops sentence-like strings).
  - Updated idle wording to `None monitored` / `No monitored workload active`
    so unmonitored CLI, chat, download, or Lab jobs are not implied idle.
  - Extended `safe()` default limit to 256 characters to preserve exact model tags.
- `tests/test-monitor-ui.mjs`: unit tests for ETA gating, score separation,
  missing vs zero, trouble-spot sanitization/privacy, and 256-char model tags.

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/monitor.js`: pass.
- `node --test tests/test-monitor-ui.mjs tests/test-archive-atlas-ui.mjs tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 30/30 pass.
- Python `unittest tests/test_remote_monitor.py tests/test_workspace.py`: 17/17 pass.
- Playwright browser fixture verification (zero page errors, zero overflow at
  320/390/1200 px): verified desktop running view (exact long model tag,
  `completed` / `graded` / `correct` split, `Full campaign clock` note,
  evidenced `Trouble spots` without prompts/answers), phone `data-watch-only`
  view (zero query tokens sent), `None monitored` state disclaiming
  unmonitored host jobs, null/incomplete counts staying `Not reported` / `—`,
  conflict state withholding progress, API failure state hiding stale panels,
  and keyboard `#run-sheet` close (`Escape`) restoring focus.
- Previews saved under gitignored `output/playwright/`:
  `monitor-running-1200.png`, `monitor-running-390.png`,
  `monitor-idle-390.png`, `monitor-conflict-390.png`.

## Remaining uncertainty & next step
- Tested in Chromium on Windows with synthetic fixtures only; Firefox ESR and
  live Tailscale phone monitoring on Toronado are untested.
- Next: Codex review before push or static hot-deploy.
