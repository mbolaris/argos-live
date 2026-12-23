# Mission control chat & model switching handoff (Pass 4)

Branch `codex/argos-ui-quality` builds on `098ddcf` (local commit only;
awaiting Codex review before push or deploy). No backend changes, no new
polling intervals, no new dependencies, and no Toronado access.

## Changed paths
- `runtime/argoslive/web/static/index.html`, `app.js`, `style.css`:
  - Expanded `.assistant-brief` and `#workbench` Assistant status to display
    exact selected tag and source (`Bundled (read-only image)`, `Downloaded
    (local storage)`, `Source unconfirmed`, or `None selected`), separate
    configured selection from verified running model (warm-up reply verified vs
    loaded/unverified vs stopped/starting/unavailable), and show actionable
    setup/startup/busy/unavailable guidance.
  - Added single clear links between assistant/chat and local model options
    (`Local models →` / `Choose a local model →` and `← Back to chat &
    assistant status`) wired through `data-focus-target` and `tabindex="-1"`
    on `#models-title`.
  - Centralized live/startup/models/selection/download/lab updates through
    `deriveAssistantState()` and `syncAssistantPanel()` so stale startup text
    cannot overwrite busy, switching, downloading, benchmarking, or
    unavailable states, and selection alone never implies chat readiness.
    Updated `selection-status` completion copy accordingly.
  - Upgraded `#selection-review` via `openSelectionReview()` (shared by
    `selectionButton()` and `commandActions.restore()`) to show side-by-side
    Current vs Proposed tags and sources, interruption, no-download note,
    advisory fit estimate (or `Unavailable` when absent), rollback summary,
    and a dedicated `#selection-error` alert that preserves the comparison.
  - Guarded `#selection-confirm` and `#selection-cancel` against duplicate
    submissions and surfaced cancel/select errors truthfully. Added
    `#selection-progress-meta` inside `#selection-controls` for target and
    rollback tags. Long tags wrap cleanly via `overflow-wrap: anywhere`.
- `tests/test-assistant-ui.mjs`: unit tests for selection vs running vs chat
  availability, busy/setup/error states, and `#selection-review` formatting.

## Checks (Windows, local synthetic fixtures only)
- `node --check runtime/argoslive/web/static/app.js`: pass.
- `node --test tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 20/20 pass.
- `scripts/smoke-dashboard-browser.mjs` (Chromium proxy): PASS, no browser script errors.
- Local desktop/phone previews saved under gitignored `output/playwright/`:
  `chat-models-1200.png`, `chat-models-dialog-1200.png`,
  `chat-models-390.png`, `chat-models-dialog-320.png`,
  `chat-models-switching-390.png` (verified keyboard route, long tag wrap,
  zero overflow at 320/390/1200 px, disabled controls while switching, and
  synthetic 409 error preserving the dialog comparison; only console error
  was the intentional synthetic 409 refusal).

## Remaining uncertainty & next step
- Verified in Chromium on Windows with synthetic fixtures only; Firefox ESR
  and real Toronado model-switching/startup transitions are untested.
- Next: Codex review before push or static hot-deploy.
