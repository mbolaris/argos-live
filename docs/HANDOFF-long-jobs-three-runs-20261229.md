# Handoff: long-jobs keep rule adds up three runs (2026-12-29)

The owner left the choice of rule to Claude, which chose and wrote this change. Argos chose none of it.

## What changed

- `runtime/argoslive/instruction_changes.py`: keep policy 9. Only `long-jobs` 1.2.0 changes: three runs on each
  side, practice total up by at least 7 of 48, held-out total down by at most 1, format errors up by at most 2.
  Earlier policies stay on file, so earlier decisions still audit under their own rule.
- `runtime/argoslive/controller_bridge.py`: for a rule that adds up runs, an edit is refused until every baseline is
  saved (`more-baselines-needed`) and an extra run of the same instructions is refused (`runs-complete`).
- `runtime/argoslive/proctor_service.py`: a campaign may take 18,000 seconds instead of 10,800.
- The Evolution page shows added-up totals for these campaigns. The dashboard form raises the limit to 6 for `long-jobs`.
- The plugin explains both refusals and tells Argos to follow `repeats_each`.

## Why

See the last paragraphs on `long-jobs` in [ABILITY-BENCHMARK.md](ABILITY-BENCHMARK.md).

## Remaining uncertainty

- The simulation rests on four runs. The bar of 7 may need revisiting after more baselines.
- Some replies ran about 145 seconds and came back empty or unusable. They may be hitting the 16,384-token limit; that
  is not confirmed.
- `pc-admin`, `documents-long` and `challenge-hard` keep the older rule, which is also strict against noisy scores.

## Next

Install the runtime and the plugin together, then run one `long-jobs` campaign with an evaluation limit of 6.
