# Mission-budget: task completion at the fixed production output limit

The owner approved developing this separate measurement track on November 30,
2026. It is **measurement-only, uncalibrated and ineligible for instruction keeps**.
No keep rule was added or changed. Earlier suite versions and saved scores retain
their original outcomes.

Version 1.0.0 measured correct completed answers under the existing
`qwen3.8:27b` assistant profile. Version 1.0.1 keeps `think=true`, 4,096 output
tokens **per model call**, tools denied in the ephemeral evaluator and unchanged
host retry behavior, and supports an explicitly selected, already-installed
local Ollama model. Its exact identity is captured in the run receipt. The
`--model-tag` option uses a copied evaluation profile: it neither changes the
live assistant profile nor pulls model weights. The run refuses a selected tag
that is absent from local model metadata or lacks a verified installed digest.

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

`mission-budget` 1.0.1 expands the form to 30 tasks: 18 practice and 12
held-out. It preserves every 1.0.0 task byte-for-byte and adds one practice task
per family. The new count makes the proposed five-item gain with a two-item
margin reachable if the best 1.0.1 baseline is at most 11/18. That is a design
target, not a calibration result. The 1.0.0 baseline does not qualify 1.0.1.

To compare an installed local model, run the same 1.0.1 form for each exact
tag. For [Unsloth's Qwen4-35B-A3B GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF),
the default Ollama quantization is `UD-Q4_K_M` (35.2 GB); its exact tag is
`hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M`. Pull it before running
`argos bench openclaw --suite mission-budget --model-tag hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M --json`.
The evaluator places that tag only in its isolated profile and leaves the
owner's persistent model roster and primary model unchanged. Both runs must use
the same backend, output limit,
thinking setting, workspace and instructions. The receipts include model and
backend identity so differences in those settings are visible. The option does
not alter the live assistant profile.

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

**December 1 result.** The standalone form qualified on
`0.40.12-argos-tool-free1`: 24/24 items in 1,297.54 seconds, with practice 6/12
and held-out 5/12. The saved backend receipt and result validated, the workload
released normally, and chat returned ready on the same boot. The three items
that had stopped earlier attempts (`channels-02`, `channels-04` and
`depth-01`) completed. The XML parser error and 180-second timeout did not recur
in this run. This does not prove the earlier timeout cause is fixed.

**Standalone qualification.** Time each form version outside a campaign on the
selected backend. For 1.0.1, record the run ID, backend receipt, items completed,
elapsed time and practice score. Proceed to calibration only when all 30 items
complete in 1,500 seconds or less and 8–14 of the 18 practice items are correct.
This leaves at least five minutes within the campaign worker's 1,800-second
limit. Keep both time limits fixed during qualification. If 1.0.1 misses this
timing gate, shorten or restructure a new version before any campaign; do not
start an over-budget campaign run.
If the run stops early, preserve the partial result, the first failing item and
its diagnostic evidence. Inspect the cause and reservation state before another
attempt. The existing stop and recovery rules apply.

**Calibration.** Calibrate each suite version and model separately. Run two
measurement-only campaigns with two evaluations each on the same suite version,
model tag, backend and profile, keeping instructions and settings unchanged.
Each of the four runs must score 40–80% on practice. Across the four runs,
subtract the lowest score from the highest separately for practice and
held-out. Each spread must be at most two items. Audit every item missed in all
four runs for ambiguity in the prompt, reference answer or scoring.
Budget no-answers need the verified diagnostic as well as an unambiguous task and
independently correct reference. Unknown causes do not qualify. Inspect readable
misses for equivalent fractions or task-wording artifacts rather than calling
every rejected answer a reasoning error.

The December 1 calibration passed for 1.0.0 only: practice scores were 5, 6,
5 and 5 of 12, held-out scores were 5, 5, 4 and 3 of 12, practice spread was 1
item and held-out spread was 2. All four runs completed in 1,255–1,334 seconds
on the same backend and settings. Both campaigns ended with a verified host
audit and no instruction changes. The persistent-miss audit passed all nine items.
See [the calibration evidence and audit](evidence/mission-budget-calibration-20261201.md).

**Keep policy remains inactive.** Using the v7 practice-gain formula as a
proposal, the 1.0.0 largest observed spread of 2 items implies a minimum gain
of 5. Its best baseline is 6/12, so a candidate would need at least 11/12
practice. The margin check fails because `6 + 5 > 12 - 2`. Version 1.0.1 has
18 practice items, but its own timed baseline and calibration must be completed
before checking reachability. With a five-item gain and two-item margin,
reachability requires the best 1.0.1 baseline to be at most 11/18. No keep rule
was added. Any future policy also needs guards for held-out regression, format
errors and verified budget no-answers. The owner decides whether to add or adopt
any keep policy. Argos chooses and performs its own improvement experiments.
