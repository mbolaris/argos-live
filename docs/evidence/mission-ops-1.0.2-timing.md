# Mission-ops 1.0.2 standalone timing and miss audit

Measured November 30, 2026 through the OpenClaw assistant path on Toronado.
Result `8cfe839b247a94b7ebf5ffd01a9a5186`; runtime main `18c1e53`, plugin
`u20261129q`. Model `qwen3.8:27b`, thinking enabled, unchanged evaluation
configuration `d6d8531320ca51c2b75109a22d6492692b5ecdf886cc6845775a46cb4873e5d1`.
The standalone run has no aggregate controller timeout. It completed all 40 items,
saved its result and released its reservation. No reboot or recovery was needed.

Elapsed: **1,532.414 seconds** (25 minutes 32 seconds); mean **38.305 seconds**.
This exceeds the predeclared 1,500-second campaign sizing margin. Practice and
held-out both scored **16/20 (80%)**, but the misses do not validate reasoning
headroom. No calibration campaigns were started and no keep rule changed.

| Family | Correct | Format errors | Mean seconds |
|---|---:|---:|---:|
| Ledger | 8/8 | 0 | 28.85 |
| Schedule selection | 8/8 | 0 | 34.45 |
| Simultaneous replay | 8/8 | 0 | 46.25 |
| Cargo allocation | 0/8 | 7 | 58.47 |
| Procedure | 8/8 | 0 | 23.50 |

## Every allocation miss

Saved scores and scorers remain unchanged. Inspection of the saved outputs and
private CLI diagnostics was read-only; only selected usage counters and public
item identifiers were exported, never configuration or credentials.

| Item | Saved outcome | Audit |
|---|---|---|
| manifest-01 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-02 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-03 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-04 | wrong_answer | Valid JSON and correct totals for the selected feasible subset, but suboptimal benefit |
| manifest-07 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-08 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-09 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |
| manifest-10 | format_error | Empty output; incomplete_turn; last call output 4,096 tokens |

The seven empty replies used the entire configured model output limit. This
supports generation-budget exhaustion, rather than a malformed JSON answer, as
the cause. It does not establish what answer the model would have given with
more budget. The configuration and output limit were not changed.

For the public practice item manifest-04, the response selected R01,R05,R09:
benefit 55, mass 17, energy 14. The stated optimum R01,R04,R06,R09 has benefit 57,
mass 16, energy 17 and satisfies both limits. Exhaustive enumeration and an
independent solver agree. This is one real reasoning miss under an explicit,
unambiguous objective, not an output-shape rejection.

## Next candidate, not a qualification claim

Version 1.0.3 retains the fixed 16 control items and the 40-item split. Allocation
is bounded to 20 triples from six verified rows, with three resource constraints.
The two saturated reasoning families receive state-dependent setup and competing
write arbitration rules, respectively; replay uses fewer updates to limit work.
All previous versions remain byte-identical. Scorers, model, instructions,
thinking, generation limits and keep policy are unchanged.

The new form must be retimed outside a campaign, then pass two measurement-only
campaigns of two evaluations, practice 40–80%, spread at most two items per
partition, and a persistent-miss audit. A keep threshold remains the owner's
decision. At 16/20 practice, even a minimum gain of three would fail the planned
reachability check (16 + 3 > 20 − 2); the observed 80% alone is not adoption readiness.
