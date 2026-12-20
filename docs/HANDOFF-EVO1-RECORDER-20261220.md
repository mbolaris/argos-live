# Handoff — EVO1 Live Experiment Recorder (2026-12-20)

- **Branch / worktree:** `feat/evo1-live-recorder` (cut from `origin/main` at `7ad7108`).
- **Attribution:** Built by coding agent under owner assignment to wire existing Argos experiment records into `EventStore` (`argos-evolution-event/1`) strictly as a read-only observer. No experiment selection, scoring, keep/restore rule, threshold, permission, or tool policy was changed.
- **Scope note:** No real experiment, model, or live-device connection was run. No historical experiments are bulk-imported.

## 1. Record map (written before implementation)

Every fact below is mapped directly to the existing source code on `origin/main`. Where a record does **not** carry a fact, the recorder leaves it out so `/evolution` displays an explicit gap or suppresses deltas.

| Fact | `auto_climb.py` (`session.json`) | `instruction_changes.py` (`instruction-changes/<id>/`) | `web/climb_history.py` (`decision-history/*.json`) | `proctor_service.py` / `proctor_campaign.py` (`proctor-watch/<id>.json`) | `campaign_log.py` (`IMPROVEMENT-LOG.md` + snapshots) | `journal.py` (`journal.json`) |
| --- | --- | --- | --- | --- | --- | --- |
| **Proposal / hypothesis** | `proposal` and `history[i].candidate` (`id`, `title`, `change`, `rationale`, `cost`, `verification`). No separate `weakness`, `prediction`, `expected_metric`, `risk`, or `previous_best`. | `intent.json`: `hypothesis` (for `edit`) or `reason` (for `external-adoption`). Also holds `find`/`replacement` instruction bytes (**never stored**). | `title` only (drops `rationale`, `change`, `verification`). | `result.owner_task` & `result.success_criteria` (owner prose, not an experiment hypothesis). | Untrusted agent prose (**never copied**). | `title`/`detail` milestones only (not experiment proposals). |
| **Author / actor** | **Not recorded** on built-in `INSTRUCTION_CANDIDATES` or `recommend_hardware_model`. Optional `proposed_by` read by `climb_history.py` if present; otherwise omit `proposer` (host actor only). Owner overrides (`skip`, `pause`, `stop`, `undo`) carry owner intent; restart recovery is `host`. | **Not recorded** (`parent_id` and `generation` identify the delegation only). `edit` uses `host` actor with `implementer: Managed instruction tool` and omits `proposer` and `reviewer`. `external-adoption` explicitly records an already-existing agent/owner edit without distinguishing them: `host` actor, `proposer: External edit (unattributed agent or owner)` (never credited to Argos). | Optional `proposed_by` copied from `auto_climb` record if present; otherwise omitted. | Owner started campaign (`owner_actions` lists `stop` / `at_seconds`). Model invoked `argos_edit_instructions` during a campaign turn, though `instruction_changes` stores no author field. | Untrusted agent note via `argos_log` (`note_claims_verified: false`). | Not recorded (commissioning milestones only). |
| **Change kind** | `candidate.kind` (`instruction`, `model`, etc.). | Instruction-only (`AGENTS.md`), with `intent.kind == 'external-adoption'` for adopted external edits. | Mapped `change_kind` (`prompt`, `model`, `config`, `tools`) and `target`. | Campaign tools (`evaluation`, `edit`, `resolve`, `adopt`, `compare`, `log`, `audit`, `ssh_status`). | Not structured (32-hex run IDs and change IDs only). | Not recorded. |
| **Baseline & challenger runs** | `suite_runs` (UUID-keyed `argos-auto-climb-suite-run/1`: `side`, `comparison_role`, `candidate_id`, `status`, `started_at`, `finished_at`, `task_count`, `completed_task_count`, `task_ids`, `model_identity`, `config_fingerprint`, `instructions_sha256`, `suite_sha256`, `record_sha256`, `failure_code`, `interruption`). Linked via `active_experiment.run_ids`, `history[i].evidence_run_ids`, `practice_baseline_run_id`, `partition_baseline_run_ids`. **No `ctx`, `max_tokens`, or `timeout_s`.** | `baseline.json` + `evidence/<run_id>.json` (`argos-bench/1` from `results.Store`): `id`, `created`, `model`, `manifest_digest`, `suite`, `suite_version`, `state`, `coverage`, `elapsed_seconds`, `prompt_fingerprint`, `settings` (`configured_generation` carries context/output caps when configured; **`timeout_s` is never recorded**), `summary`. `openclaw.json` is an immutable snapshot at change time. `*-admission.json` holds workload child receipts. | `evidence` list of up to 12 run IDs only. | `rounds` (run metadata) and `result.campaign.{saved_evaluation_ids,baseline_evaluation_ids}`, `campaign_steps` (tool-call summaries with `result_id` and aggregate counts, no `change_id`). | `Host-verified saved-run receipts` (aggregate `id`, `created`, `model`, `suite`, `state`, `summary`) + `Host-journal instruction change IDs`. | `evidence` dict with run IDs / model tags / manifest digest (for document commissioning). |
| **Per-case scores** | `suite_runs[run_id].items`: `task_id`, `passed` (bool), `checks` (dict of booleans), `answer_sha256`, `elapsed_seconds`, `assistant_session_id`. **No `critical`, `safety_flag`, or `citation_flag`.** (`current_receipts` holds question/passage/reply text and is **never read**.) | `baseline.json` / `evidence/<run_id>.json` `items`: `item_id`, `category`, `score` (`0`/`1`), `outcome` (`pass`/`wrong_answer`/`format_error`/`no_answer`), `format_valid`, `latency_seconds`, optional `partition` (`practice`/`heldout`, bundled internal signal only). **No `critical`, `safety_flag`, or `citation_flag`.** (`output` field is **never read**.) | Aggregate gain/regression **counts only** (`practice`, `validation`). No per-case scores. | No per-case scores in `proctor-watch/<id>.json` (live `progress` holds transient questions/answers — **never read**; `interrupted.question` is **never read**). | Aggregate `summary` only. | Not recorded. |
| **Decision** | `history[i]`: `verdict` (`kept`, `restored`, `failed`, `skipped`, `practice-only`), `reason`, `practice_comparison`, `validation_comparison`, `evidence_run_ids`, `timestamp`, optional `experiment_index`. Note: `auto_climb.py` converts `kept` to `practice-only` and restores because bundled suites do not measure an owner-selected task; `evolution` records this honestly as `inconclusive` (restored, not promoted). | `resolution-intent.json` + `resolved.json`: `action` (`keep`, `restore`, `adopted-external`), `observed`, `baseline_ids`, `candidate_ids`, `qualified_experiment`, `independent_gain_verified` (always `false`), optional `policy`, `gain_kind`, `minimum_correct_gain`, `maximum_candidate_format_errors`, `latency_ratio`, `heldout_validation`, `category_keep_validation`, `rejected_evidence_code`, `host_controller_receipts_complete`. | `verdict`, `time`, mapped `lesson` string. | `result.campaign.{status,outcome,audit_status,missing}`, `phase`, `failure_code`, `failure_stage`. | Not recorded as a structured decision. | Commissioning tier (`routine`, `qualified`, `commissioned`) for document/model milestones only. |
| **Restore & hashes** | `mutation` stores `raw_before` / `expected_after` plaintext (**never copied**) and `fingerprint` (hashes of `state.json`, `openclaw.json`, and protected persona files — **not `AGENTS.md`**). `_restore_instruction` verifies `clean_restored == clean_before` in memory and pops `mutation`, so **`session.json` alone stores neither pre- nor post-restore `AGENTS.md` SHA-256**. At observer time, the recorder hashes `raw_before` and the restored file bytes in memory; `restore_verified` is emitted **only** when both SHA-256 hashes exist and match exactly. Model restores check tag equality only (no file hash), so they are never reported as hash-verified. `owner-edit-conflict` and `restore-failed` emit `restore_failed` (halt). | `intent.json` stores `before_sha256`, `after_sha256`, `workspace_context_sha256`, `config_sha256`, `evaluation_config_sha256`, `baseline_sha256`. `applied.json` stores post-edit `sha256`. `resolved.json` stores byte-verified `result_sha256`. On `action == 'restore'`, **both** `before_sha256` and `result_sha256` are durably recorded on disk; `restore_verified` is emitted only when both match. Failed restore / owner-edit preservation emits `restore_failed` without claiming recovery. | **Not recorded.** | **Not recorded** in `proctor-watch/<id>.json` (restores flow through `instruction_changes.py` via `workload_worker.py`). | Pre-append `SHA256SUMS` snapshot of `IMPROVEMENT-LOG.md` and `AGENTS.md` (not post-restore verification). | Not recorded. |

### Primary authoritative sources wired into `evolution_recorder.py`

1. **`auto_climb.py`** (`session.json` + in-memory restore byte hashes captured at the moment `_restore_instruction`, `undo`, or `_load_or_recover_session` runs).
2. **`instruction_changes.py`** (`instruction-changes/<change_id>/`, which also captures every Proctor campaign edit, adopt, and resolve executed via `workload_worker.py`).
3. **`proctor_service.py`** (owner `stop_event` override forwarded to any `change_id` referenced in campaign `outcomes`).

`journal.py`, `campaign_log.py`, and `web/climb_history.py` are **not** used as event sources: `journal.py` holds commissioning milestones rather than experiments, `campaign_log.py` holds untrusted prose plus receipts already present in `instruction_changes.py` / `results.Store`, and `web/climb_history.py` is a lossy summary of `auto_climb.py`'s `session.json` (and currently has no runtime caller).

### Verdict: can the existing records support an honest event stream?

Yes, with explicit gaps. No fact is fabricated: missing `proposer`, `reviewer`, `weakness`, `prediction`, `expected_metric`, `risk`, `previous_best`, `critical`/`safety_flag`/`citation_flag`, `timeout_s` (and `ctx`/`max_tokens` in `auto_climb`), and missing restore hashes stay unset so `/evolution` renders them as unrecorded/unknown and suppresses incomparable deltas.

## 2. Implementation summary

- Added `runtime/argoslive/evolution_recorder.py` (standard library plus existing `argoslive.{evolution,evaluation_context,results,storage}` modules only; `evolution.py` and `FORBIDDEN_KEYS` left unchanged):
  - `record_auto_climb` / `observe_auto_climb`: observes a single active/current Auto Climb experiment (`proposal`, linked checksum-valid `suite_runs`, in-memory pre/post-restore SHA-256 hashes, owner `pause`/`resume`/`stop`/`undo`, restart recovery, and `history_item` decision). Marks superseded runs after an interruption/resume so old attempts stay inspectable in `superseded_cases` without polluting primary totals. Never bulk-imports `session['history']`.
  - `record_instruction_change` / `observe_instruction_change`: observes a single `instruction-changes/<change_id>/` directory (`intent.json`, optional `applied.json`, immutable `openclaw.json` snapshot for recorded `ctx`/`max_tokens`/`think`, validated `argos-bench/1` `baseline.json` and `evidence/<run_id>.json`, and optional `resolved.json`). Keeps repeated runs distinct (`r1:<item_id>`, `r2:<item_id>`). Never copies `find`/`replacement`, raw `AGENTS.md`, `openclaw.json`, or item `output`.
  - `record_campaign_stop` / `observe_campaign_stop`: appends an idempotent `owner_override` (`action: stop`, `actor: Owner`) onto the last `change_id` referenced in campaign `outcomes` when the owner stops a Proctor campaign.
  - Stable, deterministic `experiment_id` and `event_id` values (`<= 96` chars matching `ID_RE`) plus per-experiment semantic dedupe ensure repeat calls and restarts append zero duplicate events.
  - Enforces `MAX_EVENT_BYTES` and `MAX_STORE_BYTES` before calling `EventStore.append`.
  - `observe_*` wrappers catch every exception so observer errors cannot alter experiment execution, return values, files, or audit results.
- Wired fail-safe observer calls into:
  - `runtime/argoslive/auto_climb.py`: `_load_or_recover_session`, `_store_suite_run`, `pause`, `resume`, `stop`, `undo`, `_run_session` (proposal/skip/failure), `_execute_experiment` (storage skip, download fail, setup hashes, model switch fail, restore failures, decision/recovery), `_restore_instruction` (computes in-memory SHA-256 hashes before/after write; emits `restore_failed` on owner-edit conflict or byte mismatch), and `_run_model_restore` (explicitly marked unverified — no file hash).
  - `runtime/argoslive/instruction_changes.py`: `adopt`, `edit`, `resolve` (plus `restore_failed` on preserved owner edit or byte mismatch).
  - `runtime/argoslive/proctor_service.py`: `run_campaign` owner `stop_event` cleanup branch.
- Added `tests/test_evolution_recorder.py` covering synthetic fixtures only.

## 3. Changed paths

- `runtime/argoslive/evolution_recorder.py` *(new)*
- `runtime/argoslive/auto_climb.py` *(observer hooks only)*
- `runtime/argoslive/instruction_changes.py` *(observer hooks only)*
- `runtime/argoslive/proctor_service.py` *(observer hook on owner Stop only)*
- `tests/test_evolution_recorder.py` *(new)*
- `docs/HANDOFF-EVO1-RECORDER-20261220.md` *(new)*

Not modified: `runtime/argoslive/evolution.py` (`FORBIDDEN_KEYS` untouched), scoring/selection/threshold/policy code, `openclaw-plugin/argos-improve/files.sha256.json` (restored after CRLF-only stat touch).

## 4. Test and verification results

### New & directly affected unit suites (Windows, Python 3.14)
- Syntax check: `py -3 -m py_compile runtime/argoslive/evolution_recorder.py runtime/argoslive/auto_climb.py runtime/argoslive/instruction_changes.py runtime/argoslive/proctor_service.py` → exit `0`.
- Full affected batch (before final 2-line `config_verified.summary` polish):
  `test_evolution`, `test_evolution_recorder`, `test_instruction_changes`, `test_auto_climb`, `test_auto_climb_tier3`, `test_auto_climb_tiers`, `test_proctor_service`, `test_proctor_campaign`, `test_workspace`, `test_climb_history`, `test_remote_monitor`, `test_runtime_health`, `test_budgeted`, `test_runtime_package`
  → **`Ran 254 tests in 121.541s — OK (skipped=4)`**.
- Re-run after final `config_verified.summary` wording edit:
  `test_evolution_recorder`, `test_evolution`
  → **`Ran 24 tests in 15.076s — OK`**.
- Scenarios covered in `tests/test_evolution_recorder.py`: kept, rejected then restored (both `instruction_changes` and `auto_climb`), failed restore (owner edit preserved on both paths + mismatched/missing hash guard), inconclusive (`practice-only` + `external-adoption`), interrupted then resumed (`superseded_cases` excluded from primary totals), owner pause/resume/stop (idempotent), missing records, store `MAX_STORE_BYTES` cap, recorder failure leaving experiments unaffected (monkeypatched `EventStore.append` raising), repeat runs adding zero bytes, actor attribution (never crediting Argos for engineer/owner/unattributed edits), replay withholding future decision/restore, and sentinel leak checks against both `events.jsonl` and `/api/evolution/<exp_id>`.

### Windows known-failing suites comparison against `origin/main` (`7ad7108`)
Command: `unittest tests/test_auto_climb_api.py tests/test_controller_bridge.py tests/test_plugin_bundle.py tests/test_journey_failures.py tests/test_reboot_evidence.py`

| Checkout | Result | Details |
| --- | --- | --- |
| `feat/evo1-live-recorder` | `Ran 98 tests in 3.052s — FAILED (failures=4, errors=2, skipped=26)` | Errors: `test_signed_ssh_status_is_read_only_and_campaign_scoped` (system OpenSSL required for Ed25519), `test_agent_skill_teaches_the_host_verified_experiment_path` (cp1252 decode of `index.js`). Failures: `test_failed_unstarted_maintenance_worker_is_revoked_without_quarantine` (`'failed' != 'empty'`), `test_destination_in_use_is_kept_when_the_old_state_cannot_be_restored` (`\` vs `/`), `test_read_only_store_is_refused_without_writing` (ValueError not raised), `test_marker_has_only_identifier_schema_and_boot_id` (Windows mode bits `54 != 0`). `test_auto_climb_api` passed. |
| `origin/main` (`7ad7108`, clean `git archive` export) | `Ran 98 tests in 2.902s — FAILED (failures=4, errors=2, skipped=26)` | Identical 4 failures, 2 errors, and 26 skips. Zero regressions introduced. |

### End-to-end headless Chrome check on `/evolution` (emulation, synthetic `instruction_changes` fixture)
Driven via local loopback `DashboardServer` and Node CDP against Chrome headless (screenshots kept outside the repo in scratch storage):
- **1440×900 live:** `overflow: -15`, rehearsal banner hidden, halt banner hidden, `Live · seq 45`, `Verdict: restored`, `actors: Implementer: Managed instruction tool` (no Argos credit), `settingsBadge: Unverified / mismatched: context unverified, timeout limit unrecorded`, `VERIFIED MATCH` on matching baseline/restored SHA-256 hashes, `20` paired case rows, `leaked: []`.
- **1440×900 replay (`seq=2`):** `mode: Replay`, `2 / 45 (seq 2)`, `RUNNING`, `decision: Pending`, `rows: 0`, future decision/restore withheld, commentary reads `"Recorded baseline and challenger snapshots (runtime timeout limit unrecorded)."`, `leaked: []`.
- **390×844 live:** `overflow: 0`, `smallControls: []` (all active controls `>= 44px`), `rows: 20`, `leaked: []`.
- **390×844 replay (`seq=2`):** `overflow: 0`, `smallControls: []`, `mode: Replay`, `2 / 45 (seq 2)`, `leaked: []`.
- `consoleErrors: []`, `exceptions: []`, `externalRequests: []`.

## 5. Gaps existing records cannot fill

- **Author / proposer / independent reviewer:** Neither `instruction_changes.py` nor built-in `auto_climb.py` candidates record who proposed or independently reviewed a change. `external-adoption` cannot distinguish coding agent from owner. Until upstream records carry explicit authorship/review fields, `proposer` and `reviewer` remain unrecorded (or explicitly marked unattributed on external adoption).
- **Hypothesis structure:** Existing records lack separate `weakness`, `prediction`, `expected_metric`, `risk`, and `previous_best` fields; `/evolution` shows `Unrecorded` for those cells.
- **Runtime settings for delta comparison:**
  - `auto_climb.py` `suite_runs` store file hash fingerprints, not `ctx`, `max_tokens`, or `timeout_s`.
  - `instruction_changes.py` / `argos-bench/1` snapshots record `ctx`/`max_tokens` when configured, but never `timeout_s`.
  - Because required settings are missing, `evolution.py` keeps `settings_matched: false` and suppresses pass deltas.
- **Safety / critical / citation flags:** Neither `auto_climb.py` nor `argos-bench/1` emits `critical`, `safety_flag`, or `citation_flag`; they remain `null` (`Unknown`).
- **Auto Climb persisted restore hashes:** `session.json` alone pops `mutation` after verifying in memory and never saves pre/post-restore `AGENTS.md` SHA-256 hashes (nor hashes for model restores). In-process observer hooks capture `AGENTS.md` SHA-256 hashes at restore time; model restores and post-hoc reads without hashes stay unverified.
- **Independent household transfer validation:** `instruction_changes.py` bundled held-out suites are internal transfer signals, not fresh unseen households (`transfer` is marked `blocked` with unblock requirement).
- **Lessons / research memory:** Neither runtime emits structured `lesson` or `open_question` records for completed experiments (`memory` remains empty).
- **Proctor `campaign_steps` link to `change_id`:** `proctor-watch/<id>.json` omits `change_id`; owner `stop` is forwarded in-process from `proctor_service.py`'s `outcomes` list rather than read from `proctor-watch`.

## Review follow-up (Claude)

- A restored file followed by a failed assistant restart now also records `session_blocked`.
- A restore the host accepts with different line endings records `restore_unverified`, not a hard stop.
- The emitter checks duplicates once per call, through `EventStore.append(..., known_new=True)`, instead of re-reading the store for every event.

## 6. Remaining uncertainty & next ready step

- **Linux CI / physical devices not checked here:** Verification ran on Windows (Python 3.14, headless Chrome emulation). Linux container / hosted CI and real phone/desktop checks remain open.
- **Live Argos-authored EVO1 trial remains open:** Real experiments will now populate `/evolution`, with the gaps above honestly displayed. Full EVO1 acceptance still requires one real Argos-authored trial once `docs/NOW.md` / `docs/HOUSEHOLD-TRIAL.md` gates permit.
- **Minor nuance on `config_verified` revision count:** `instruction_changes` records emit `setup` at `edit` time (when only baseline runs exist) and update it at `resolve` time (when candidate runs exist), showing `1 correction` in the status strip — accurate for append-only updates, though worth noting during review.
- **Next ready step:** Claude review of this local commit (`feat/evo1-live-recorder`). No push, PR, or merge was performed.
