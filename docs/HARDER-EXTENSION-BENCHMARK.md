# Argos Harder Extension Benchmark (`argos-harder-extension/1.0.0`)

Standalone, Python 3.11+ stdlib-only 30-task **practice** extension suite kept strictly separate from `argos-harder-pilot/1.0.1` (distinct IDs, version, hash, and suite resume guard). No unseen transfer or held-out items live in this repository.

## Frozen Identifiers

| Field | Pilot (`--suite pilot`, preserved) | Extension (`--suite extension`) |
| --- | --- | --- |
| Version | `argos-harder-pilot/1.0.1` | `argos-harder-extension/1.0.0` |
| Task count | 30 (10/10/10, `practice` only) | 30 (10/10/10, `practice` only) |
| `tasks_sha256` | `01ca37a9631dd1e7d1acdc3a296fb754deb66fee558ca7d42e8b3b407474ed88` | `537aff743611a59da8a6d37a574dbeb1ccb4605bd0e1b77c1e3ea72172bfa900` |
| Default `num_predict` | `512` (`fa05229de7f4e09d`) | `2048` (`388b27052bb2ef9e`) |
| Total scored fields | 116 | 123 |
| Prompt-copy control | `0 / 116` | `0 / 123` |

Pilot `1.0.1` files (`scripts/harder_pilot/{__init__,tasks,verify}.py` and `tests/test_harder_pilot.py`) are untouched.

## Category & Tier Breakdown

- **`advanced_reasoning` (10 tasks):** tier 1 = 3, tier 2 = 4, tier 3 = 3 (`ex-ar-01`..`ex-ar-10`).
- **`resource_planning` (10 tasks):** tier 1 = 3, tier 2 = 4, tier 3 = 3 (`ex-rp-01`..`ex-rp-10`). Feasibility flags balanced **2 `true` / 2 `false`** (`ex-rp-01`, `ex-rp-10` `true`; `ex-rp-02`, `ex-rp-04` `false`) with counterfactual outputs on infeasible tasks.
- **`multi_document_investigation` (10 tasks):** tier 1 = 1, tier 2 = 4, tier 3 = 5 (`ex-md-01`..`ex-md-10`). Every task includes **8–12 dated fictional records** with raw source metadata only (no labeled distractors, cutoff hints, or pre-converted UTC→PST timestamps), generic audit-trail and inherited-scope citation rules distinguishing excluded-from-arithmetic vs included-in-citations, and explicit legal strings for all categorical answers. Six tasks (`ex-md-02`, `03`, `06`, `07`, `08`, `10`) require multi-step cross-record reconciliation (unit conversion, competing overlapping amendments, percentage/fractional returns after revised quantities, 2-hop inherited scope, allocation/shelf caps, and derived bin/batch/shortfall/overflow fields).

All prompts are fictional non-safety contexts with type-only output key specs (no filled JSON examples). `ex-ar-07` explicitly permits Hana as backup on `n4` while barring her from leading `n4`. `ex-ar-08` uses a distinct spatial dock-bay constraint topology (adjacency, bay-pair sum, mass difference, exclusive OR, parity, distance).

## Mapping to All Ten Shared Pilot `2048` Misses

| Pilot `1.0.1` shared miss | Skill pattern | Extension task IDs |
| --- | --- | --- |
| `ar-02` | Lineup / slot ordering | `ex-ar-01`, `ex-ar-04` |
| `ar-07` | Exact/misplaced feedback deduction | `ex-ar-02`, `ex-ar-05` |
| `ar-08` | Constrained roster / scheduling | `ex-ar-06`, `ex-ar-07`, `ex-ar-10` |
| `ar-10` | Multivariate matching grid | `ex-ar-08`, `ex-ar-09` |
| `rp-01` | Prioritized reserve allocation | `ex-rp-01`, `ex-rp-04` |
| `rp-02` | Least-cost resource mix | `ex-rp-03`, `ex-rp-05` |
| `rp-03` | Multi-limit cargo packing | `ex-rp-06`, `ex-rp-08` |
| `rp-05` | Limited-time batch menu | `ex-rp-07`, `ex-rp-09` |
| `rp-07` | Battery accounting with solar cap | `ex-rp-02`, `ex-rp-10` |
| `md-05` | Corrected inventory & reversals | `ex-md-01`, `ex-md-02`, `ex-md-03`, `ex-md-06` |

Additional new `multi_document_investigation` coverage: `ex-md-04` (missing proof + UTC→PST window), `ex-md-05` (serial revision & cancelled swap), `ex-md-07` (grant invoice window + credit/reversal), `ex-md-08` (voided duplicate + partial reversal + write-off), `ex-md-09` (missing manual lock check + UTC→PST + superseded memo), `ex-md-10` (quarterly window + unverified disposal flag).

## CLI Usage

```bash
# Offline verification (pilot default remains unchanged)
python3 -B scripts/harder_pilot_runner.py --verify-only
python3 -B scripts/harder_pilot_runner.py --suite extension --verify-only

# Dry-run metadata check (extension defaults to num_predict=2048)
python3 -B scripts/harder_pilot_runner.py --suite extension --dry-run

# Future authorized archive run (do NOT run without owner approval & idle preflight)
python3 -B scripts/harder_pilot_runner.py --suite extension --run \
  --out-dir /mnt/argos-models/logs/harder-extension-v1/results
```

## Suite & Resume Separation

- `--suite pilot` omits `"suite"` from CLI JSON, `progress.jsonl`, and `summary.json`, preserving pilot `1.0.1` output unchanged.
- `--suite extension` emits `"suite": "extension"` and defaults `--num-predict` to `2048` (`settings_signature`: `388b27052bb2ef9e`).
- `load_progress()` rejects cross-suite resumes (`(row.get("suite") or "pilot") != expected_suite`), plus version, `tasks_sha256`, `settings_signature`, and `model_digest` mismatches.
- All runner safety protections remain unchanged: loopback `127.0.0.1:11436/api/chat` only, no redirects, no downloads/tools/schema forcing, reject any preloaded model or malformed `/api/ps`, own-model unload with release wait, model mismatch unscored, `done_reason`, fail-fast `--max-consecutive-errors`, no reasoning logs, private `0o600` files, and `STOP` file handling.

## Handoff

- **Added/updated paths:** `scripts/harder_pilot/extension_tasks.py`, `scripts/harder_pilot/extension_verify.py`, `scripts/harder_pilot_runner.py`, `tests/test_harder_extension.py`, `docs/HARDER-EXTENSION-BENCHMARK.md`.
- **Checks:** offline solver uniqueness (30/30), `ex-ar-07` / `ex-ar-08` review checks (`solve_ex_ar_08(relaxed=True)` returns 2), `ex-md-*` hint-stripping and multi-step math checks, prompt-copy control (`0/123`), binding revised-constraint checks, CLI `--verify-only` / `--dry-run`, cross-suite resume rejection, loopback mock run with `num_predict=2048`, Python 3.11 AST check, and full `tests/test_harder_pilot.py` + `tests/test_harder_extension.py` unittest pass.
- **Not done yet:** no push, no Toronado staging, and no live Ollama run. Wait for review and authorization before deploying to Toronado.
