# Mission-budget: task completion at the fixed production output limit

The owner approved developing this separate measurement track on November 30,
2026. It is **measurement-only, uncalibrated and ineligible for instruction keeps**.
No keep rule was added or changed. Earlier suite versions and saved scores retain
their original outcomes.

The target is a correct completed answer under the existing `qwen3.8:27b`
assistant profile: `think=true`, 4,096 output tokens **per model call**, tools
denied in the ephemeral evaluator, and unchanged host retry behavior. The runner
checks that configuration and refuses incompatible profiles; it never changes
settings or the owner's instructions.

The limit is not a 4,096-token total-task allowance. OpenClaw can make more than
one call in an assistant turn. Safe per-item metadata records the last call's
output, aggregate output and the host-reported assistant-turn count. That count
is not asserted to be a model-call count. Aggregate output may exceed 4,096.

## Candidate form

`mission-budget` 1.0.0 has 24 original tasks: 12 practice and 12 held-out, with
two tasks per partition in each of six families:

- selection-biased sampling without replacement;
- fuel expectation conditional on eventual success;
- causal counterfactuals with fixed hidden state;
- finite-world public-announcement logic;
- channel assignments under graph interference constraints;
- random relay maps with an iterate constraint and bounded orbit depth.

The practice and held-out instances have distinct data, labels and output keys.
Diagnostic pilot questions are not reused as qualification items. All answers
are exact integer fractions. `scripts/build-mission-budget.py` regenerates the
form; `tests/test_mission_budget.py` independently derives every answer from the
prompt data, using alternate enumeration, conditional-chain formulas or graph
methods rather than the generator's solver.

## Outcomes

| Outcome | Score | Meaning |
|---|---:|---|
| pass | 1 | Correct completed answer in the stated JSON contract |
| wrong_answer | 0 | Readable answer that differs from the exact reference |
| format_error | 0 | Malformed or wrong-shaped answer |
| no_answer | 0 | Current-turn evidence verifies that the last call reached the configured output limit and ended without a usable model answer |
| unverified empty reply or infrastructure failure | No qualifying completed run | Stop, preserve partial evidence and inspect the cause |

A verified no-answer requires the current generated session ID and expected
provider/model, `incomplete_turn`, no visible final model text, no abort, error-only payloads, and an integer last-call output count of exactly
4,096. A stderr phrase alone, a different session/model, missing usage, a timeout
or a partial visible answer is insufficient. Only bounded identity fields and
numeric counters are copied; raw CLI diagnostics and credentials stay private.

OpenClaw's `replayInvalid=true` on an incomplete turn means the session needs a
fresh prompt boundary. It does not invalidate same-turn token usage. Version 2
budget evidence preserves this boolean explicitly; the evaluator still requires
all the identity, error-kind, no-visible-answer and exact-limit checks above and
always creates a fresh session for the next task. Non-boolean flags and other
error kinds remain unverified. Original version 1 evidence remains readable.

Saved-result validation binds this evidence to the run's configuration receipt,
requires distinct task sessions and consistent usage counters, and rejects
`no_answer` outcomes on other suites. Missing current-turn usage on a completed
answer also stops the new track. The model-only benchmark path refuses this suite
because its output budget and context are different.

Reports, comparisons and the live dashboard show budget no-answers separately
from wrong answers and format errors. The result's measurement boundary stays
explicit: these are task-completion observations at a fixed resource profile,
not unconstrained reasoning-accuracy measurements.

## Qualification and calibration

**December 1 checkpoint.** Toronado completed all 20 items of the quick health
check on the selected backend (`0.40.12-argos-tool-free1`) in 321 seconds.
Chat was ready afterward on the same boot, with no reset or rollback. The three
earlier standalone mission-budget attempts stopped after 8, 7 and 5 scored items.
The backend update addressed the XML parser failure seen in the third attempt.
The cause of the 180-second turn timeout in the second attempt remains open.
We still need a complete baseline before drawing conclusions about Argos's ability.

**Standalone qualification.** Time the full form outside a campaign on the
selected backend. Record the run ID, backend receipt, items completed, elapsed
time and practice score. Proceed to calibration only when all 24 items complete
in 1,500 seconds or less and 5–9 of the 12 practice items are correct. This
leaves at least five minutes within the campaign worker's 1,800-second limit.
Keep both time limits fixed during qualification.
If the run stops early, preserve the partial result, the first failing item and
its diagnostic evidence. Inspect the cause and reservation state before another
attempt. The existing stop and recovery rules apply.

**Calibration.** Run two measurement-only campaigns with two evaluations each
on the same suite version and backend, keeping instructions and settings
unchanged. Each of the four runs must score 40–80% on practice. Across the four
runs, subtract the lowest score from the highest separately for practice and
held-out. Each spread must be at most two items. Audit every item missed in all
four runs for ambiguity in the prompt, reference answer or scoring.
Budget no-answers need the verified diagnostic as well as an unambiguous task and
independently correct reference. Unknown causes do not qualify. Inspect readable
misses for equivalent fractions or task-wording artifacts rather than calling
every rejected answer a reasoning error.

Only after calibration passes may a keep threshold be proposed to the owner, including
the reachability check and explicit guards for held-out performance, malformed
output and no-answer failures. The owner decides the threshold. Argos chooses
and performs its own improvement experiments.
