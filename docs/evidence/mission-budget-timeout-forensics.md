# Timeout forensics for fixed-budget qualification

After the replay-flag fix, timing attempt 2 (`facfd143e9127462d58aabc8d67fc4ac`)
scored seven items, then stopped at channels-04 on the unchanged 180-second turn
deadline. Total elapsed 527.038 seconds; five answers were correct, two were
verified budget no-answers. Those no-answers had 4,096 and 6,648 aggregate output
tokens respectively, with last-call output 4,096 in both. This supports the stated
per-model-call boundary, not a total-task token cap. The partial run remains failed
and cannot qualify timing, difficulty or calibration.

The old timeout path drained the owned process group and collected its pipes, but
raised before the private CLI-failure logger. Its ephemeral context was then
removed. Backend request timestamps show overlapping POSTs but provide no binding
to evaluator items or persistent-agent sessions. Their source and relationship to
the timeout are unproven. Do not infer a GPU fault, a retry count, or a question-only
cause from these observations, and do not retune blindly against missing traces.

The follow-up records the latest available stdout/stderr when the outer deadline
or owner cancellation is observed, including when group teardown fails. Each
private tail remains bounded to 65,536 bytes. Metadata distinguishes the trigger
(`cli-exit`, `turn-timeout`, `cancelled`) and whether configured cleanup completed;
that boolean is diagnostic, never admission or process-drain authority. Original
cleanup exceptions still propagate. Logging failure cannot mask the original
turn outcome. No raw provider output is returned to the dashboard or exception.

Timeouts remain failed and unverified even if final pipe collection happens to
contain usage counters; there is no new budget-failure scoring rule. No timeout,
retry, model, configuration, instruction or quarantine rule changes. Retain the
failed results and diagnose the next controlled attempt before qualification.
