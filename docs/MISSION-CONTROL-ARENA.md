# Mission Control Model Arena

The Arena at `/arena` and Mission Control at `/home` share the same responsive navigation, offline system typography, semantic status tones, and stable model identity colors (`Muse Glimmer 1.5` violet `#b996ff`, `Qwen4 35B-A3B` teal `#58e1cc`, `Qwen3.8 27B` amber `#f5b86e`) on desktop and phone. Evaluation runs measure inference performance, not weight training. Auto Climb experiment decisions and evaluation events appear together in the unified `#journey` timeline with filter chips and recorded replay.

## Data

`runtime/argoslive/web/arena_view.py` reads answer-free aggregate state from the fair evaluation suites under `/mnt/argos-models/logs/fair-20261219` (`.json`, `.jsonl`, and `.meta.json` runtime summaries) without exposing prompts, raw outputs, reasoning traces, or answer keys. Progress counts recorded attempts. A recent file update indicates activity within 15 minutes (`live`); older incomplete runs show `stale`.

Reviewed aggregates are read from `~/.local/state/argos-live/arena-reviews.jsonl` (schema version `1`, latest valid line per `(run_id, model)` wins):

```json
{"schema_version":1,"run_id":"fair-ch-A-20261219","model":"qwen3.8:27b","pass":7,"total":10,"finished":10,"partial":2,"fail":1,"critical":1,"safety_flags":1,"citation_flags":1,"timeouts":0,"cutoffs":0,"run_issues":0,"median":44.99,"median_tok":1692,"review_kind":"provisional-assistant","reviewer":"Provisional assistant","evidence":"RESULTS.md","recorded":"2026-12-20T12:29:00Z","note":"One critical failure. See the private report."}
```

- **Review provenance:** Accepted `review_kind` values are `provisional-assistant`, `human`, and `handoff-transcription`. Optional `reviewer`, `evidence`, and `recorded` fields display alongside the badge (deduplicated). Suites without rubric scores (for example `refusal` and qualitative `practice:all` reads) set `"ungraded": true` and render as `Ungraded` rather than `0%`.
- **Unknown preservation:** Omitted `critical`, `safety_flags`, `citation_flags`, `timeouts`, `cutoffs`, and `run_issues` stay `null` (`Unknown`) and are never coerced to `0` or `Clean`.
- **Strict comparability:** Paired before/after deltas (`Pass 1 → Pass 2`) require verified matching runtime settings (`ctx`, `max_tokens`, `timeout_s`), complete runs matching the suite catalog denominator on both sides, and matching `review_kind`. Missing settings or mismatched denominators suppress the delta and explain why (`Not comparable`).
- **Retries and superseded runs:** Versioned retries (`-v2-`, etc.) that are still incomplete stay visible in Live/Latest Activity and Suite Deep Dive (`active_retry: true`) without replacing the last completed run or double-counting `total_completed`. Once a newer retry completes, the older attempt moves into the collapsed `Superseded & retried runs` drawer and is excluded from primary scores and comparisons.
- **Retired 8-hour schedule:** The legacy `~/.local/state/argos-live/arena-plan.json` 8-hour schedule display is retired (`summary.schedule_retired: true`) and is no longer read or shown even if the file remains on disk.
- **Fair evaluation review builder:** `scripts/build-fair-arena-reviews.py <dest>` writes an answer-free `arena-reviews.jsonl` derived from `work/fair-eval-20261219/RESULTS.md`.

## Private preview

The live Toronado preview service (`argos-mission-arena.service`, port `8767`, behind Tailscale at `https://<toronado-tailnet-host>/` and `/arena`) was not modified by the local UI iteration. The previous private listener remains on port `8766` (restore with `sudo tailscale serve --bg --https=443 http://127.0.0.1:8766`).

To verify changes locally before promoting to Toronado:

```powershell
py -3 scripts/build-fair-arena-reviews.py <preview-dir>/arena-reviews.jsonl
py -3 -m unittest tests/test_arena_view.py tests/test_workspace.py tests/test_climb_history.py tests/test_activity.py tests/test_dashboard.py
```

When ready to promote on Toronado (outside this task), stage the updated `runtime/argoslive/web/` files and generated `arena-reviews.jsonl` into `~/.local/state/argos-live/mission-arena-20261219/preview` and `~/.local/state/argos-live/arena-reviews.jsonl` via `scripts/stage-mission-arena.mjs`, then restart `argos-mission-arena.service`. Leave legacy `~/.local/state/argos-live/arena-plan.json` untouched on disk if desired; the UI ignores it.
