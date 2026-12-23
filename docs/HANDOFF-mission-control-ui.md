# Mission control UI handoff

Branch `codex/argos-ui-quality` starts at `06874cc`. The original dashboard
HTML, CSS and JS hashes matched the installed files on Toronado before edits.
This is a local change. No files were deployed to Toronado.

In `runtime/argoslive/web/static/`, `index.html` and `style.css` put the
mission first and group assistant status and chat. In `app.js`, the setup
link moves focus to assistant status. The existing readiness checks still
control chat. The separate Flight Deck remains unchanged.

The 14 dashboard unit tests, JS syntax check and
`scripts/smoke-dashboard-browser.mjs` passed on Windows. Browser checks use
synthetic data in Chromium at 320, 390, 820 and 1200 pixels. The setup link
opens the workbench and focuses assistant status. Next, check Firefox ESR
on Toronado with a real model and review the handoff between Mission control
and Flight Deck, including where Home leads.

## Pass 2 (Helium, local commit awaiting Codex review)

Implemented on `codex/argos-ui-quality` from `17fa4b1` using only static
assets, tests and this handoff. No new dependencies, no push, no deployment,
and no host/model/service interaction.

### Changed paths
- `runtime/argoslive/web/static/workspace.js`, `workspace.css`: split desktop
  navigation into `Flight Deck` (`/home`) and `Mission control` (`/#mission`)
  with distinct `aria-current="page"` state; keep phone read-only `/` mapped
  to `Home` and retain all existing URLs, tokens and read-only boundaries.
  On compact desktop mobile widths (`<=700px`), show 5 concise bottom tabs
  (`Deck`, `Mission`, `Watch`, `Evaluate`, `Chat`) with `aria-label` full
  names and `Arena`/`Archive` in `More` (`.has-active` preserved). Replaced the
  raw text-wall activity banner with a readable dark status bar (`Complete`,
  `Live`, `Incomplete`, `Stale`, human suite/model labels, explicit
  `completed`/`done`/`recorded` counts, issue pill, and an inline `Details`
  toggle preserving raw Run ID, Suite, Model, Count, Updated and Issues across
  polling).
- `runtime/argoslive/web/static/index.html`, `style.css`, `app.js`: aligned
  Mission control title; added `data-state` (`checking`, `routine`,
  `approval`, `active`, `alert`) on `#ssh-recovery` so routine/unavailable SSH
  sits as a low-weight strip while approvals, active recovery and conflict
  alerts retain full card emphasis, evidence, buttons, keyboard focus and
  disclosure state. Collapsed redundant vertical spacing around
  `#curriculum-map`, `.cc-grid` (when `#cc-receipt` is hidden),
  `#cc-diagnostics-disclosure` and `#command-center > details`, softened the
  collapsed skill ladder badge and used flex alignment instead of float. In
  live Proctor evaluation summaries, humanized suite/category labels while
  keeping run IDs accessible behind inline `ID` disclosures and `item_id` tags
  visible in round receipts.
- `runtime/argoslive/web/static/home.html`, `home.css`, `home.js`: aligned
  Flight Deck `<title>` and wordmark, added desktop-only `← Mission control`
  return link (`#mission-return`, hidden on phone read-only mode) and Launchpad
  entry, kept `.top-state` single-line on narrow screens, and humanized run
  titles in the system map watch node, hero, latest run card, snapshot and
  timeline while retaining raw Run IDs and suite strings in footer/details.
- `runtime/argoslive/web/static/arena.html`, `evolution.html`: aligned titles
  and `/home` footer links to `Flight Deck →`.
- `scripts/smoke-dashboard-browser.mjs`, `tests/test-workspace-format.mjs`:
  added assertions for `Flight Deck`/`Mission control` active states and
  return path (desktop + 360px phone), SSH `data-state` transitions, readable
  run summary + raw identifier disclosure, and keyboard-operated collapsed
  disclosures, plus unit tests for `workspace.js` formatting and `activeKey`.

### Checks run (Windows, local synthetic fixtures only)
- `node --check` on `workspace.js`, `app.js`, `home.js`,
  `scripts/smoke-dashboard-browser.mjs`: pass.
- `node --test tests/test-home-reviews.mjs tests/test-workspace-format.mjs`:
  7/7 pass.
- `unittest` on `tests/test_dashboard.py`, `tests/test_workspace.py`,
  `tests/test_activity.py`, `tests/test_ssh_recovery_api.py`: 26/27 pass;
  `test_signed_status_owner_approval_and_same_boot_completion` errored in
  this Windows environment (`ValueError: System OpenSSL is required for
  Ed25519`).
- `scripts/smoke-dashboard-browser.mjs` (Chromium proxy with existing cached
  `playwright-core`): PASS, no browser script errors.
- Local gitignored previews saved under `output/playwright/`:
  `mission-1200.png`, `mission-390.png`, `mission-320.png`,
  `mission-1200-live-approval.png`, `mission-390-alert.png`,
  `flight-deck-1200.png`, `flight-deck-390.png`.

### Remaining uncertainty and next step
- Verified in Chromium on Windows with synthetic fixtures only; Firefox ESR
  on Toronado, real Tailscale phone-mode rendering, and live evaluation/SSH
  states have not been verified yet.
- Next ready item: Codex review of the local commit on
  `codex/argos-ui-quality` before any push or deployment.

### Pass 2 review fix
- Removed substring model-family guessing (`MODEL_LABELS`) in `workspace.js`
  so real tags, sizes, quantization, fixture labels and unknown variants stay
  verbatim (only a leading `ollama/` prefix is stripped).
- Added `parseCount()` in `workspace.js` so `null`, `undefined`, empty string
  and booleans do not coerce to `0` in `formatRunProgress` or the `Details`
  count readout (while genuine numeric `0` still renders).
- Expanded `tests/test-workspace-format.mjs` to cover two distinct Qwen4
  variants, unknown/quantized tags, and `null` vs `0` progress; updated the
  banner model assertion in `scripts/smoke-dashboard-browser.mjs`.
- Restricted `home.js` `modelLabel()` to exact own keys of `MODEL_META`
  (preserving real tags, fixture tags, prototype-like names, and comma lists
  verbatim while stripping only a leading `ollama/` prefix) and kept `modelKey`
  / `modelColor` grouping independent. Added a regression test in
  `tests/test-home-reviews.mjs`.
