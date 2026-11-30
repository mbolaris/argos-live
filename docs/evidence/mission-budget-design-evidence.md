# Evidence leading to the fixed-budget candidate

On November 30, 2026, mission-ops 1.0.3 completed all 40 tasks in 1,377.826 seconds
(22m58s). Run `167f325a3f2634b92bab31a761ea4d36` scored 19/20 practice and
20/20 held-out, with zero malformed outputs and zero empty replies. It passed
the timing gate but failed the 40–80% difficulty gate. Its sole miss, replay-03,
had correct final registers and rejected count, but reported four accepted writes
instead of five. No calibration campaigns or keep-rule changes followed.

All measurements used `qwen3.8:27b`, thinking enabled, unchanged production
settings and instructions. Configuration receipt:
`d6d8531320ca51c2b75109a22d6492692b5ecdf886cc6845775a46cb4873e5d1`.
Runtime `u20261130a`, main `d90c9a5`, was health checked; both override markers
matched. No reboot was needed during this continuation.

To avoid repeating a full deploy-and-40-item cycle for every difficulty idea,
three small diagnostic packs were frozen before observing any answer. Their
references had independent exact checks. The installed tool-free evaluator ran
the packs with configuration and instruction guards, serialized workload
admission, a prior encrypted backup and private durable receipts. All workloads
released normally. These are difficulty-discovery observations, not calibrated
baselines or capability evidence.

| Pack | Questions | Correct usable answers | Empty replies | Elapsed seconds |
|---|---:|---:|---:|---:|
| Selection bias, conditional fuel, randomized regret, adaptive triage | 8 | 5 | 3 | 450.254 |
| Public announcements, functional graphs, causal counterfactuals | 6 | 6 | 0 | 292.939 |
| Channel counts and depth-two relay maps | 4 | 0 | 4 | 248.693 |

Pack SHA-256 values, in table order:

1. `e33295c4ae3c9c1b2094e9063f2c4283de5e4c483eb60590074be6224ae33a05`
2. `1b5228d44b5ebe5a273a600831365fcf11475abba68356d710d35e860c7ee8c4`
3. `f742cb4a802b452d9d7ac2828081fb5d8a545c9df3550af0026925243af1e5cf`

The seven empty replies all had `incomplete_turn` and last-call output of exactly
4,096 tokens. Every usable answer was correct, including checks for equivalent
fractions. This does not prove the model lacks other weaknesses. It shows that
these workload designs repeatedly crossed the generation-limit boundary before
producing clean nonempty wrong answers.

The owner then approved developing a separate 24-item measurement-only track for
correct task completion at the unchanged production limit, reporting verified
no-answers separately. The limit is per model call; the host's existing retries
can produce a larger aggregate task output. The implementation records that
distinction rather than claiming a total-task token cap.

Fresh instances, not the pilot questions, populate the candidate. Its difficulty,
timing, spread and persistent misses remain unmeasured. It has no keep policy.
