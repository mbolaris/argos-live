# Mission-ops 1.0.0 initial timing and difficulty

Standalone assistant-path run `7344c3b8eb57665ee92792b1f8b0de2d` on Toronado,
November 29, 2026, completed all 60 items with unchanged `qwen3.8:27b` and
`think=true`. This was outside a campaign and is not the required calibration.

| Measurement | Observed |
| --- | --- |
| Elapsed | 1,313.38 seconds (21m 53s) |
| Mean item latency | 21.885 seconds |
| Practice | 28/30 (93.3%) |
| Held-out | 30/30 (100%) |
| Format errors | 0 |

Ledger, go/no-go, manifest and procedure scored 12/12 each; replay scored 10/12.
The practice score exceeds the 40–80% target, so 1.0.0 is not frozen and no keep
threshold is proposed. The timing fits the 1,500-second sizing margin in this run;
it does not establish worst-case campaign duration or the duration of a new version.

The two practice misses survive a preliminary prompt/scorer check:

- `replay-02`: after the 09:30 set to open, the 10:12 event toggles valve_8 closed.
  There are eight authorized events. The model returned open and seven applied.
- `replay-04`: rejected E09 at 10:27 precedes rejected E03 at 10:30. The model
  reversed them despite the prompt's explicit time-order rule.

Both are reasoning errors. This is a one-run miss inspection, not the persistent
miss audit across four calibration evaluations. Held-out item contents are omitted.
The workload released and the assistant remained ready; no reset or reboot was used.

Version 1.0.1 increases the dependency depth in all five families while retaining
the existing scorers, output contracts, size, and partition split. Its difficulty
and runtime require fresh measurement after review and deployment.
