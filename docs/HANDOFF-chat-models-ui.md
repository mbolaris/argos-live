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
- `node --test tests/test-assistant-ui.mjs tests/test-arena-ui.mjs tests/test-home-reviews.mjs tests/test-workspace-format.mjs`: 21/21 pass.
- `scripts/smoke-dashboard-browser.mjs` (Chromium proxy): PASS, no browser script errors.
- Live-DOM review fixture verification (7/7 pass, zero page errors, zero stale POSTs):
  rollback keeps authoritative `/api/models` selection (ignores `selection.model`
  and command-center model), failed `/api/startup` invalidates previous warmup
  metrics/status, active download does not falsely pause chat when live reports
  `chat_available: true`, open-dialog polling change disables confirm and
  click-time guard blocks POST, failed `/api/models` invalidates selected model,
  pending switch plus failed `/api/models/selection` keeps chat paused, and
  failed idle `/api/models/selection` warns and disables switching.
- Earlier local desktop/phone previews under gitignored `output/playwright/`:
  `chat-models-1200.png`, `chat-models-dialog-1200.png`,
  `chat-models-390.png`, `chat-models-dialog-320.png`,
  `chat-models-switching-390.png` (unchanged HTML/CSS).

## Review corrections applied
- `deriveAssistantState()`, `selectionButton()`, and `commandActions.restore()`
  use only fresh `/api/models` evidence for selected tag/source (no fallback to
  `selection.model` switch target or unrelated command-center model);
  `storage_state: 'needs-attention'` without a selected tag reports unavailable.
- Failed `/api/models`, `/api/startup`, `/api/models/selection`,
  `/api/models/control`, and `/api/lab` polls invalidate or explicitly flag
  stale summaries (`#startup-metrics` no longer keeps previous warm-up output;
  `refreshStartup()` also syncs when `managed === false`).
- Wired `lastSelectionError` into `deriveAssistantState()` and
  `checkSelectionConfirmGuard()` (pauses chat if a switch was active/pending,
  warns and blocks switching if idle).
- Added `checkSelectionConfirmGuard()` and `syncSelectionDialogGuard()` using
  a review-time snapshot, re-evaluated on polls and again at `#selection-confirm`
  click time before POST (checks selected model/source, selection availability,
  active/pending workloads, and status errors). Dialog `close` clears snapshot
  and submission error; `selectionSubmitError` stays intact when retryable.
- Prevented stale `Chat ready` during pending switches (`selectionSubmitting`,
  `argos_pending_model_action`, and errored active switches) and stopped
  inferring chat pause solely from `downloadActive`.

- Replaced switch/restore dialog promises of already-verified local files with
  plain wording stating local files are checked during the switch/restore and
  no download starts (in both `index.html` and `app.js`), and renamed
  `Safe rollback transaction` to `If startup fails` with accurate recovery
  limits when configuration edits or stop/restore failures block rollback.

## Remaining uncertainty & next step
- Verified in Chromium on Windows with synthetic fixtures only; Firefox ESR
  and real Toronado model-switching/startup transitions are untested.
- Next: Codex review before push or static hot-deploy.
