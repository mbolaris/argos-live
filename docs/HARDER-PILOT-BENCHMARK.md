# Harder Preparedness Benchmark Pilot (`argos-harder-pilot/1.0.0`)

Standalone Python stdlib benchmark pilot designed to target **40–70% full
exact accuracy** on 27B–35B Q4 local models without touching active dashboard
services, existing tests, or heldout transfer exams.

## Layout
- `scripts/harder_pilot/tasks.py`: 30 public `practice`-only tasks across 3
  categories (10 each, tiers 1–3; zero solutions in prompts, canonical
  `tasks_sha256()` computed over solution-free `public_tasks()`).
- `scripts/harder_pilot/verify.py`: independent exhaustive solvers, unique
  solution verification, document evidence ID validation, exact integer resource
  optimization, safe JSON extraction (no format traps), and independent
  field-by-field scorer (`exact_pass` separate from `field_score`).
- `scripts/harder_pilot_runner.py`: standalone stdlib CLI targeting **only**
  `http://127.0.0.1:11436/api/chat` (no downloads, no tools, no schema forcing,
  no reasoning logs, no redirects, busy-check fail-safe, private append-only
  JSONL, stop file, resume without repeats, unload only own model).
- `tests/test_harder_pilot.py`: fully offline `unittest` suite including
  negative tests and a mock loopback HTTP server.

## Task Categories (30 `practice` tasks; NO heldout in repo)
| Category | Count | Tiers (1 / 2 / 3) | Task Focus |
| --- | ---: | --- | --- |
| `advanced_reasoning` | 10 | 2 / 5 / 3 | Shift/bench constraints, DAG torque-wrench scheduling, witness deduction, graph coloring, river skiff invariants, keypad deduction, clinic cooldown roster, cistern propagation, 4-home logic grid |
| `multi_document_investigation` | 10 | 2 / 5 / 3 | Fuel returns, calibrated fridge excursion, UTC/PST shutoff, missing access-log corroboration, revised firewood ledger, brake safety hold, BMS root cause, radio dropout gap, boil-water addendum, welder chain of custody |
| `resource_planning` | 10 | 2 / 5 / 3 | Extended generator reserve, tariff-spike heating budget, revised convoy payload, workshop liquid-grade batch plan, perishable pantry stove cap, heat-wave battery SOC (solar credited after hour 12), AA cell rotation, backordered pump repair, revised shelter zones, closed-road fridge route |

All `multi_document_investigation` string fields list allowed short enum values
in the prompt so wording differences never masquerade as difficulty. Unseen
transfer / heldout evaluations stay strictly outside this repository.

## Scoring & Failure Denominators
- Each task returns a short explicit JSON object (bare or single fenced
  ```json``` block accepted; no schema forcing sent to Ollama).
- `exact_pass`: `true` only when every declared field passes typed equality
  (`bool` is rejected where `int` is expected; set fields reject duplicates and
  extra/fabricated IDs).
- `field_score`: `fields_passed / fields_total` (reported separately from
  `exact_pass`).
- Summary JSON reports both `exact_rate_all` (denominator = all tasks including
  timeouts/API errors/parse errors) and `exact_rate_completed`, alongside
  explicit `api_errors`, `timeouts`, `parse_errors`, durations, tokens, exact
  reported model names, digests, and `tasks_sha256`.

## Runner Safety & CLI
Default sequential models: `qwen3.8:27b` and
`hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M`.
Fixed settings per block: `think: false`, `temperature: 0`, `seed: 42`,
`num_ctx: 8192`, `num_predict: 512`, `stream: false`, no `format`, no `tools`.
`message.thinking` / reasoning fields are explicitly ignored and never logged.

```powershell
# Verify all 30 solvers and uniqueness offline
py -3 scripts/harder_pilot_runner.py --verify-only

# Print frozen task hash, settings signature, and plan without HTTP calls
py -3 scripts/harder_pilot_runner.py --dry-run

# Run offline tests
py -3 -m unittest tests/test_harder_pilot.py

# Run sequentially against Toronado's local archive (when approved)
python3 scripts/harder_pilot_runner.py --run --out-dir /path/to/private-run
```

Create `<out-dir>/STOP` (or pass `--stop-file`) to stop gracefully before the
next task; re-run with the same `--out-dir` to resume without repeats (refuses
mismatched `pilot_version`, `tasks_sha256`, or `settings_signature`).
