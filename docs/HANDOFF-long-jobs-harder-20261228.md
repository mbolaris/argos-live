# A harder long-jobs test (2026-12-28)

**Changed:** `long-jobs` 1.2.0 has 24 questions of two types, a busy workshop (`queue`) and a failing
runbook (`recover`), with 16 practice and 8 held-out questions. `scripts/build-worked-suites.py` builds
it, `tests/test_worked_suites.py` solves every question again with separate code, and 1.1.0 is in
`archive/`. Keep policy 8 moves the `long-jobs` rule (a gain of 2) to the new version.

**Why:** at 16,384 answer tokens qwen3.8:27b had 11 of 12 practice answers right in 1.1.0, so no
change could be kept. The [benchmark guide](ABILITY-BENCHMARK.md) has the trials and the simulation.

**Measured:** two identical runs of a draft with 12 practice and 12 held-out questions scored 19 and 17
of 24 in about 2,140 seconds. Nine answers changed.

**Uncertain:** the final 16 and 8 split has not been run on hardware. Only a strong improvement is
likely to be kept, because scores move by several questions on their own. The test is narrower than
before.

**Next:** install the runtime and the plugin together, then run two baselines of 1.2.0 before any campaign.
