# Handoff: phone-only monitor features ported to main (2026-12-20)

Branch: `feat/phone-monitor-features` (cut from `origin/main` at `3456cca`).
Source commits ported from `codex/archive-atlas`: `2ab13c4`, `d54e70b`, `a75813e`, `ff0f1ba`, `8d99155`, `dc339da`, `bf3607f`.
Prepared by: Antigravity coding agent (porting Codex's `codex/archive-atlas` commits per owner brief; pending Claude review before PR/merge).

## Changed paths

Monitor, comparison, skill profile, exam summary, lap recovery, and Archive map:
- `runtime/argoslive/web/atlas.py` (new)
- `runtime/argoslive/web/remote_monitor.py` (without the `applied-reasoning` entry in `SKILLS`)
- `runtime/argoslive/web/test_view.py`
- `runtime/argoslive/web/server.py` (added `/atlas`, `/atlas.js`, `/atlas.css`, `/api/atlas`, and token substitution for `/atlas`; kept all `origin/main` Evolution, Practice, Home, and Arena routes intact)
- `runtime/argoslive/web/static/atlas.html`, `runtime/argoslive/web/static/atlas.css`, `runtime/argoslive/web/static/atlas.js` (new)
- `runtime/argoslive/web/static/monitor.html`, `runtime/argoslive/web/static/monitor.css`, `runtime/argoslive/web/static/monitor.js`
- `runtime/argoslive/web/static/tests.html`, `runtime/argoslive/web/static/tests.css`, `runtime/argoslive/web/static/tests.js`
- `runtime/argoslive/web/static/controls.js` (includes a fallback `/api/monitor/watch` poll when `#argos-nav` is absent so `recovery_required` also disables lap starts under `phone_workspace`/`workspace.js` without modifying `workspace.js`)
- `runtime/argoslive/web/static/navigation.js`
- `runtime/argoslive/web/static/archive.html`, `runtime/argoslive/web/static/archive.js` (desktop link to `/atlas` and `?guide=` deep link used by `/atlas`)
- `runtime/argoslive/desktop.py` (wires `remote_monitor.exam_room = server.exam_room`)
- `runtime/argoslive/bench_speed.py`, `runtime/argoslive/evaluation_jobs.py`, `runtime/argoslive/shakedown/controller.py`, `runtime/argoslive/shakedown/queue.py` (forwards `model`, `suite_version`, `run_id`, and `scored_ids` into live watch progress)

Layout fix:
- `runtime/argoslive/web/static/practice.css` (allows `.top` to wrap, constrains `label` and `label select` to `max-width: 100%`, and stacks `.top` vertically under `@media(max-width:740px)` so the Review filter stays inside a 390px viewport)

Tests:
- `tests/test_atlas.py` (new, ported from `bf3607f`)
- `tests/test_remote_monitor.py` (ported hunks from `2ab13c4`, `d54e70b`, `a75813e`, `bf3607f`)
- `tests/test_test_view.py` (ported hunk from `2ab13c4`)
- `tests/test_evaluation_jobs.py` (ported hunk from `2ab13c4`)
- `tests/test_workspace.py` (added `test_every_phone_menu_link_opens` checking every phone menu link and referenced `.js`/`.css` asset returns 403 without `Tailscale-User-Login` and 200 with Tailscale headers under `phone_workspace`; added `/atlas` and `/api/atlas` checks in `test_local_dashboard`)

Kept untouched on `main`: `runtime/argoslive/web/phone_workspace.py`, `runtime/argoslive/web/workspace.py`, `runtime/argoslive/web/static/workspace.js`, `runtime/argoslive/web/static/workspace.css`, and all Evolution/Practice/Arena/Home modules.

## Left out

- Commit `625aae6` (opt-in applied reasoning laps and partition skill counts): left out because nothing else in the ported monitor or Archive map features depends on it. The `applied-reasoning` entry was removed from `SKILLS` in `runtime/argoslive/web/remote_monitor.py`.
- `scripts/smoke-dashboard-browser.mjs` hunks from `codex/archive-atlas`: not ported because the branch's phone smoke block exercises the omitted `applied-reasoning` selector and the main dashboard smoke script has diverged slightly since the merge base.
- `docs/TEST-LAB-HANDOFF.md` entries from `codex/archive-atlas`: superseded by this handoff.

## Checks run

Python unit tests:
- `py -3 -m unittest -v tests/test_atlas.py tests/test_remote_monitor.py tests/test_test_view.py tests/test_workspace.py tests/test_phone_controls.py tests/test_archive_page.py tests/test_evaluation_jobs.py tests/test_bench_speed.py tests/test_shakedown_queue.py tests/test_dashboard.py tests/test_evolution.py tests/test_desktop.py`
  - Result: `Ran 76 tests in 11.132s — FAILED (errors=1, skipped=5)`: 70 passed, 5 skipped (Linux-only tests in `tests/test_desktop.py`), 1 loader error (`tests/test_evaluation_jobs.py` imports `test_bench_openclaw` as a top-level module, so `tests/` must be on `sys.path`).
- `py -3 -m unittest discover -s tests -p 'test_evaluation_jobs.py' -v`
  - Result: `Ran 14 tests in 10.789s — OK`.
- `py -3 -m unittest -v tests/test_dashboard_shakedown.py tests/test_dashboard_shakedown_queue.py tests/test_practice_parity.py tests/test_arena_view.py tests/test_activity.py`
  - Result: `Ran 25 tests in 5.985s — OK`.
- `py -3 -m unittest discover -s tests -p 'test_shakedown_lap.py' -v`
  - Result: `Ran 5 tests in 0.130s — OK`.
- `py -3 -m unittest discover -s tests -p 'test_dashboard_benchmarks.py' -v`
  - Result: `Ran 5 tests in 0.728s — OK`.
- `py -3 -m unittest discover -s tests -p 'test_proctor_match.py' -v`
  - Result: `Ran 13 tests in 4.501s — OK`.

Headless Chromium checks (local loopback `phone_workspace` server with mocked snapshots, zero runtime JS errors):
- `/practice`, `/watch`, `/atlas`, `/controls`, `/tests` at 390x844: `scrollWidth === innerWidth` (`overflow: 0`) on all five; `/practice` Review select right edge at `223.36px` (was overflowing past `390px`), `label` width `207.77px`.
- `/practice` at 360x780: `overflow: 0`, Review select right edge at `222.16px`.
- `/practice` at 1280x800: heading and Review filter remain side-by-side (`h1` right `745.17px`, `label` left `1001.61px`).
- `/watch` at 390x844: coverage ring `2/4`, 3 prior-run bars, recovery title/note, and recent-run comparison dialog (3 bars, tie/rival takeaway) rendered with `overflow: 0`.
- `/atlas` at 390x844: Titles toggle, group filter, and text filter reduced to 1 matching entry with `overflow: 0`.
- `/controls` at 390x844 with `recovery_required: true`: `data-lap-blocked="true"`, `#run` disabled with label `Recover lap on desktop`, confirming the `controls.js` fallback poll works under `phone_workspace`/`workspace.js`.

Privacy scan of `git diff HEAD`: no personal paths, tailnet names, LAN/Tailscale IPs, or personal emails (only the existing `owner@example.test` fixture).

## Remaining uncertainty and next step

- Not yet tested on Linux, against a live mounted archive SSD/Kiwix reader, against a live Shakedown lap/queue, or on a physical phone browser (including mobile Safari/Firefox progress bar styling, dialog focus return, and tab-resume polling).
- `tests/test_desktop.py` had 5 Linux-only skips on Windows.
- `practice.js` still passes `X-Argos-Token` from the URL query string (unchanged from `main`); under `phone_workspace` auth uses Tailscale headers, and live Practice behavior on the phone was not exercised against real ledger data here.
- `scripts/smoke-dashboard-browser.mjs` was not run because the pinned Playwright browser runtime is not installed in this worktree.
- Next step: Claude review of this local commit, then deploy/verify on Linux and a physical phone before opening or merging a PR.
