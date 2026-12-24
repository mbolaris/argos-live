# Handoff: Harder Practice Integration (Test Lab + Auto Climb)

Branch: `codex/argos-ui-quality` in `C:/Users/mike/.codex/worktrees/argos-ui-quality` (base `99ded54`). Static assets only — **no server restart, no `app.js`/`style.css`/`server.py`/`navigation.*` edits**.

## Changed / Added Paths
- [generate_harder_practice_assets.py](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/scripts/generate_harder_practice_assets.py) — offline stdlib generator validating `partition=="practice"`, `suite=="extension"`, `argos-harder-extension/1.0.0`, `tasks_sha256` (`537aff74...`), `settings_signature` (`388b27052bb2ef9e`), exact 60 unique rows, exact model tags/types/missed fields, and full CSV/summary aggregate cross-check. Emits a deterministic public projection (no digests, timings, token counts, paths, `updated_at`, `evidence_sha256`, `code_sha256`, or raw outputs) between `HARDER_PRACTICE_DATA_START/END` markers in `tests.js`. Supports `--check`.
- [tests.html](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/runtime/argoslive/web/static/tests.html) — adds `class="hp-tests-page"` on `<body>` and mounts `<section id="harder-practice" class="hp-root">` above the Qwen4 comparison orbit with clear visual separation.
- [tests.css](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/runtime/argoslive/web/static/tests.css) — scopes all prior Test Lab rules under `body.hp-tests-page` (preventing leaks when loaded on `/`) and adds scoped responsive styles for `.hp-root` and `#hp-climb-focus`.
- [tests.js](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/runtime/argoslive/web/static/tests.js) — embeds generated `HARDER_PRACTICE_DATA` (`71,443` bytes), renders the Test Lab Harder Practice comparison + filters + drilldown + offline manual retry (pure-JS FIPS 180-4 SHA-256 + duplicate-key-rejecting JSON parser matching `verify.py`, zero network/persistence), renders `#hp-climb-focus` synchronously on `/`, and isolates the existing Qwen4 orbit & 5 s `/api/tests` polling under `if (byId('rings'))` so polling never resets filters, selections, or pasted drafts.
- [index.html](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/runtime/argoslive/web/static/index.html) — **single 6-line contiguous insertion** between `<!-- harder-practice:start -->` and `<!-- harder-practice:end -->` inside `#auto-climb` (after `#auto-climb-summary-view`, so it stays visible across all Auto Climb phases including when a prior climb ended). Loads `/tests.css?token=__SESSION_TOKEN__` and `/tests.js?token=__SESSION_TOKEN__` (CSP-safe, zero new server routes).
- [test_harder_practice_ui.py](file:///C:/Users/mike/.codex/worktrees/argos-ui-quality/tests/test_harder_practice_ui.py) — generator validation, privacy, determinism, static scoping/CSP, JS↔Python scoring parity (all 30 golden answers + negative cases), and Python 3.11 AST checks.

## Live Deployment Plan (after Codex review)
1. **No server restart** — only static files change (`tests.html`, `tests.js`, `tests.css` replaced atomically; `index.html` patched via one minimal insertion of the `<!-- harder-practice:start --> ... <!-- harder-practice:end -->` block directly after `#auto-climb-summary-view`'s closing `</div>` inside live `#auto-climb`).
2. `app.js`, `style.css`, `server.py`, `navigation.*`, and `workspace.*` remain completely untouched.
3. Back up the 4 touched live files with checksums before atomic replacement. Verify rendered GETs on `/` and `/tests` (token substituted, CSP intact, no 404s, no console errors).

## Refresh Command
```powershell
py -3 -B scripts/generate_harder_practice_assets.py `
  --csv path/to/extension-scores.csv `
  --summary path/to/extension-summary.json
```
Add `--check` to verify `tests.js` is up to date without writing.

## Uncertainty / Notes
- `#hp-climb-focus` lives inside `#auto-climb` (visible for `idle`, `countdown`, active, `paused`, `stopped`, `plateau`, `budget-exhausted`, `blocked`, and `options-exhausted` phases). If `autoClimb.available` is `false` on a host with no Auto Climb subsystem, `#auto-climb` itself is hidden by existing `app.js`.
- Verify live `index.html` markup right around `#auto-climb-summary-view` before applying the 6-line insertion during deployment.
- No push, no SSH, and no Toronado deployment performed yet; paused for Codex review.
