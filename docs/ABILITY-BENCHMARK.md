# Original ability suites and deterministic scoring

B4a ships original MIT-licensed `quick` (20 items), `standard` (70 items),
`challenge` (40 items), `challenge-hard` (80 items), `tool-schema` (40 items), `tool-plan` (40 items) and
`tool-sequence` (40 items)
fixtures at `argoslive/data/ability/`. Quick and standard are version 1.0.0;
challenge is version 1.3.1; tool-schema is version 1.2.0; tool-plan is version
1.1.0; tool-sequence is version 1.0.0. Challenge 1.0.0, 1.1.0 and 1.2.0,
and tool-plan 1.0.0 are retained for historical result replay. Tool-plan 1.1.0 makes exact order and
reviewer-role string values explicit in the supplied schemas; 1.0.0 used only
primitive `string` types while scoring exact hidden literals. Establish a fresh
1.1.0 baseline and never compare it with 1.0.0.
Challenge 1.2.0 specifies the lowercase `json` format argument in action-03,
which 1.1.0 left ambiguous. Challenge 1.3.0 is a fresh higher-composition form
with multi-stage arithmetic, evidence sufficiency, exact longer constraints,
nested extraction, and a missing-information clarification task. Establish a
fresh 1.3.1 baseline; scores across challenge versions are not matched
comparisons. The new form is an internal probe and still needs live calibration.
Challenge 1.3.1 clarifies the incident-log classification, specifies JSON keys
and types, and supplies the exact required clarification question. The archived
1.3.0 form left these details open; keep policy v4 excludes its choice, JSON and
tool-call categories from qualification while preserving older journals under
their recorded policies.
Quick contains four items from each of five categories; standard contains
fourteen per category and includes quick as an exact subset. Challenge is a
separately authored form with eight items per category and multi-step numeric,
constraint-selection, structured extraction and inert action-format prompts.
Challenge is a distinct form, not a held-out external benchmark. Challenge
1.0.0's eight tool-call prompts do not supply an available-tool inventory or
schemas. Historical scores remain visible, but that category cannot justify a
tool-use diagnosis or qualify an instruction change under keep policy v3.
Challenge 1.1.0 preserves the other tasks and adds four explicit, typed tool
schemas to each tool-call prompt, but action-03 does not specify the case of its
format argument. Keep policy v3 excludes its tool-call category from
qualification; existing v2 journals retain their original policy. Use challenge
1.2.0, tool-schema, or tool-plan for tool-call experiments. Tool-schema
contains only inert proposed tool calls: every prompt supplies three available
tool schemas with descriptions and typed arguments; 20 practice and 20 held-out
items use disjoint tool names and argument keys. Correct tools appear in all
three list positions, balanced 6/7/7 per partition, so always choosing the first
entry cannot pass. Held-out means held out from the practice vocabulary, not an
external benchmark. Tool-plan has 20 practice and 20 bundled held-out items; it
uses four candidate tools and asks for multi-constraint selection, small value
derivations and complete argument assembly. Each tool appears as the target five
times in each partition, with target position balanced across all four slots.
Its held-out vocabulary is an internal transfer check, not independent
validation. These remain Argos probes,
not GSM8K, MMLU, a comprehensive intelligence evaluation or real tool
acceptance.

`challenge-hard` 1.0.0 is a separate 80-item internal probe with 40 practice and 40 held-out
items, balanced across the same five deterministic scorer types. Held-out prompt text is omitted
from live progress events. `documents-long` 1.0.0 adds 40 original long-document tasks over ten
invented passages, five for each partition. It uses the same answer, quote, not-stated, and
two-sentence summary proxy as `documents-short`; it does not judge full summary quality or test
file reading. Both forms are calibrated against the pinned hosted CPU model. Those scores are
specific to that model and runtime, not evidence about every deployed model.

`documents-long-clear` 1.0.0 repeats `documents-long` with one change: its ten quote questions ask
"What one explicit exception is stated for …?" instead of "Which exact condition applies to …?".
The original wording also fits a passage's design limit and readiness review, which the answer key
rejects. Passages, answers and scoring are identical, but the two suites' scores must not be
compared directly. The clear form is uncalibrated and is not used for campaigns or keep decisions;
the original suite is unchanged.

**Right information found.** Assistant runs of either document suite also save an `information`
count beside the strict score. The strict score needs the exact wording and fields: `20 May 2026`
fails when the key is `20 May`, and `not_stated` fails when the reply also quotes the sentence that
proves it. The second count accepts those. It needs the right date with no other date, the right
condition with a real passage sentence that states it, or a clear statement that the passage does
not say. The rules are fixed text checks with no model judge, and an unusual paraphrase can be
misread. The strict score, suite version, qualification and keep policy are unchanged, and nothing
uses the new count to keep a change. `scripts/score-document-information.py RESULTS_DIR` applies it
to runs that were saved before it existed.

**Hosted practice samples, December 3, 2026:** both forms were run twice on the pinned
`ollama/qwen3:4b-instruct-2507-q4_K_M`, at temperature 0, with the same fixed hash-ranked practice
subset on each run.

| Form | First run | Repeat | Score spread | Aggregate miss audit | Calibration |
| --- | --- | --- | --- | --- | --- |
| `challenge-hard` | 5/15 (33.3%), below target ([receipt](evidence/ev2-hosted-calibration-47183668705/ev2-challenge-hard-calibration.json)) | 6/15 (40.0%), at lower bound ([receipt](evidence/ev2-hosted-calibration-47216998785/ev2-challenge-hard-calibration.json)) | 1 item | Numeric 0/3 with three format errors both times; instruction 0/3 both times; choice 1/3 then 2/3; JSON 1/3 both times; tool-call 3/3 both times. | Not passed: two-run mean 11/30 (36.7%) is below 40%. |
| `documents-long` | 11/12 (91.7%), above target ([receipt](evidence/ev2-hosted-calibration-47203849373/ev2-documents-long-calibration.json)) | 11/12 (91.7%), above target ([receipt](evidence/ev2-hosted-calibration-47216998558/ev2-documents-long-calibration.json)) | 0 items | Quote 2/3 both times; answer, not-stated, and summary 3/3 both times; no format errors. | Not passed: both runs exceed 70%. |

Each run completed only its practice sample: 15 items for `challenge-hard` and 12 for
`documents-long`, three per category; zero held-out items. A separate `challenge-hard` repeat
attempt lost runner communication after 1h 7m and produced no score or artifact; the successful
retry took 1h 3m 46s ([attempt 1](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=1),
[attempt 2](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=2)). The first
`challenge-hard` job took 42m 9s; `documents-long` took 1h 3m 34s and 39m 48s across its two runs.
The aggregate receipts include no prompts, raw answers, item IDs, or held-out content, so the miss
audit identifies categories and format errors but cannot explain the wording of individual misses.
These are preliminary samples for this hosted model and runtime, not full-suite scores, held-out
measurements, SAT scores, or evidence about Toronado's deployed model.

Keep policy v6 requires two matched candidate runs to gain at least 4 practice items on
`challenge-hard` or 3 on `documents-long`, no increase in format errors, and no regression on the
held-out half compared with the best baseline half.

`challenge-deep` 1.0.0 adds 100 original compositional items: 20 each for multi-step arithmetic,
multi-condition reasoning, exact multi-constraint writing, structured record extraction, and
schema-grounded tool-call planning. Each type has ten practice and ten held-out prompts, and the
tool names and argument keys are disjoint across those partitions. Held-out prompts are redacted
from live progress. The suite is available for standalone model evaluations and matched descriptive comparisons. It is not
a campaign suite: through the OpenClaw assistant path it takes longer than the 30-minute evaluation worker
limit (one run on qwen3.8:27b reached 99 of 100 items). It is not calibrated, has no keep-policy threshold, and cannot authorize keeping an
instruction change. A strong score would still be evidence only about these deterministic prompts,
not GED/SAT/IQ performance, general intelligence, or successful real-world tool execution. Establish
and report a fresh baseline before interpreting Argos results.

`long-jobs` 1.3.0 (24 items) and `pc-admin` 1.2.0 (25 items) were added on 2026-12-25. `pc-admin` was resized the next day and
`long-jobs` was rebuilt on 2026-12-28 and 2026-12-29 (see below). They exist because
most fixed suites had reached 92% or more on qwen3.8:27b and could no longer show a gain. Every
question is generated by [`scripts/build-worked-suites.py`](../scripts/build-worked-suites.py),
which works out the answer, and `tests/test_worked_suites.py` solves each one again from its text
with separate code. Each `long-jobs` type has twice as many practice as held-out items (12 of the 24 are rows of boxes, 6 each of the
others), each `pc-admin` type has three and two, and the
names used in the two parts do not overlap.

- `long-jobs`: following a workshop with two benches, one press, priorities and interruptions,
  following a runbook while tools fail and save points send the work back, and carrying out 40 small
  changes to a row of boxes with conditions and steps that put the row back.
- `pc-admin`: failing drives, Linux and Windows permissions, routing and firewalls, restoring and
  thinning backups, and tracing an outage.

The model may show its work. The last JSON object in the reply is scored, and every field must
match. Difficulty was set from separate trial questions, about six per level, that are not in the
suites. It is a rough setting, not a calibration. In 1.0.0, 28 of the 42 misses across two runs of
each suite were replies with no finished answer, and runs took 27 to 29 minutes against the
30-minute campaign limit. Trials with token counts showed that long repair, planning, routing and
note-combining questions mostly hit the 8,192-token answer limit. Version 1.1.0 shortens those and
makes the storage, permission and backup questions harder, because those produce wrong answers
instead. Scores from different versions are not comparable; earlier ones are kept in `archive/`.

On 2026-12-26 two identical runs on qwen3.8:27b scored 15 and 14 of 24 on `long-jobs` (1,475 and
1,498 seconds, 7 answers changed) and 19 and 21 of 30 on `pc-admin` 1.1.0 (1,799 and 1,821 seconds,
10 changed). A campaign stopped a run at 1,800 seconds then, so 1.2.0 drops the last held-out question of
each type and changes nothing else. Counting only the questions that remain, those two runs scored
16 and 18 of 25.

Keep policy 7 let a campaign keep an instruction change on `long-jobs` 1.1.0 and `pc-admin` 1.2.0. The worst repeated
practice score must beat the best baseline by at least 2, with no held-out loss and no more unusable
replies. In a simulation that treats every changeable question as a coin flip, a change with no real
effect passes about 1% of the time. That rests on two runs of each suite, so it is an estimate. All computers, people and incidents in them are invented.

On 2026-12-27 qwen3.8:27b answered 24 fresh `long-jobs` questions at two answer limits. With 8,192
tokens it got 16 right and 5 replies were cut off or empty. With 16,384 it got 21 right and none
were cut off, in 1,628 seconds against 1,539. Six questions were gained and one lost, which could
still be partly luck, but eight right answers needed more than 8,192 tokens. The owner chose 16,384.
A campaign then gave one run 2,700 seconds and the whole campaign 10,800 (18,000 since 2026-12-29). Scores at the two limits
are not comparable, so each suite needs new baselines.

A campaign stops itself when no change could be kept. The keep rule adds a fixed gain to the best
baseline, so once a finished baseline leaves the bar above the number of questions, another baseline
can only raise it. The host then refuses more baselines and edits, and the campaign ends as
`no_room_for_a_gain` after that run is logged and audited. On 2026-12-27 a `long-jobs` campaign ran
all four evaluations although its first baseline (11 of 12 practice, bar 13) had already decided it.
A change that is already being measured is never cut short, and the keep rule itself is unchanged.

`long-jobs` 1.2.0 replaces 1.1.0, where 11 of 12 practice answers were already right. On 2026-12-28
qwen3.8:27b answered 132 separate trial questions in four trials at 16,384 tokens. It got 73 of 78
right on combining notes, planning, program repair and water logs, so those types were dropped. It got
39 of 54 right on the two that were kept, the workshop queue and the runbook. The suite is therefore
narrower than before: it measures keeping track of many steps that depend on each other. A question is
used only if each common misreading of its rules would change the answer.

Two identical runs of a draft with 12 practice and 12 held-out questions scored 19 and 17 of 24 (10 and
9 of 12 practice) in 2,128 and 2,145 seconds. Nine answers changed, five of them in practice, and only
one question was wrong both times. The split was then changed to 16 practice and 8 held-out questions,
which rebuilt some of the questions, so the final suite has no baseline yet. If every question is
right 77% of the time by luck alone, a simulated campaign still has room for a gain after two baselines
83% of the time instead of 64%. A change that lifts the rate to 95% is kept 41% of the time instead of
31%, and a change with no effect 1.1% instead of 0.8%. So a refusal does not show that a change was
useless. Keep policy 8 moves the `long-jobs` rule, still a gain of 2, to this version. Policy 7 stays on
file for checking earlier decisions.

Four runs of the final suite with the same instructions on 2026-12-28 scored 12, 12, 14 and 11 of 16
in practice and 2, 6, 6 and 4 of 8 held out. No question got the same reply text in all four. A
simulation from those runs put policy 8 at keeping about 13% of changes that halve the mistakes, because
the worst of two runs had to beat the best of two. Keep policy 9, for `long-jobs` only, adds up three
runs on each side. The practice total must rise by at least 7 of 48, the held-out total may fall by at
most 1, and format errors may rise by at most 2. The simulation keeps about 42% of changes that halve
the mistakes and 3% to 4% of changes that do nothing, against 0.6% before. These are estimates from
four runs. The host requires all three baselines before the change and refuses a fourth run of the same
instructions, so the best runs cannot be picked out. A campaign needs six runs, about 3.5 to 4 hours, so
its limit is now 18,000 seconds. No score settles a campaign early until the third baseline.

`long-jobs` 1.3.0 replaces 1.2.0. Over twelve runs of 1.2.0 on 2026-12-28 and 2026-12-29 (five of them with a trial instruction change), 79% of the practice
answers were right, so in the first campaign under policy 9 the bar was 46 of 48. Every blank reply in those runs
stopped at exactly 16,384 tokens, most of them on one held-out question, so longer questions would
mainly measure the answer limit. In 36 separate trial questions on qwen3.8:27b, runbooks with two more rules
got 14 of 20 right but used 9,113 to 16,384 tokens. Rows of boxes got 4 of 8 right with 40 steps, in 6,781 to 11,688
tokens, and 2 of 8 with 62 steps, where three ran out. The new version uses 12 rows of 40 steps and keeps 12
questions from 1.2.0, mostly the ones missed most often. Keep policy 10 moves the rule to 1.3.0 and raises
the practice bar from 7 to 8 of 48, because harder questions swing more by luck. The simulation keeps
about 68% of changes that halve the mistakes and 3% of changes that do nothing. It rests on eight trial
answers for the new type, so real baselines may show something else.

Since 2026-12-29 a saved result of any suite also records how many tokens each answer used, including blank
replies, when OpenClaw reports it. Earlier results do not have these counts.

`mission-budget` 1.0.0 is the owner-approved 24-item fixed-budget
task-completion baseline. Version 1.0.1 adds six practice tasks, for 30 total
(18 practice and 12 held-out), while preserving all 1.0.0 tasks and the fixed
per-call output limit. It can evaluate an explicitly selected, already-installed
local Ollama tag in an isolated profile. The new form is uncalibrated and has no
keep rule; each model/version needs its own qualification and calibration.
Verified output-limit no-answers are distinct from wrong answers and malformed
output. See [its contract and qualification plan](MISSION-BUDGET.md) and
[the diagnostic evidence](evidence/mission-budget-design-evidence.md).

`mission-ops` 1.0.3 completed its standalone probe in 1,378 seconds with 19/20
practice and 20/20 held-out, with no format errors or empty replies. It therefore
remains too easy and is not calibrated. It followed three earlier measurements
on qwen3.8:27b with think=true. Version 1.0.0 scored practice 28/30 in 1,313 seconds;
1.0.1 scored practice 30/30 in 1,656 seconds, exceeding both the 80% difficulty ceiling
and the 1,500-second sizing margin. Version 1.0.2 took 1,532 seconds, with 16/20
practice and 16/20 held-out. All eight misses were allocation items: seven empty
replies exhausted the 4,096-token output budget, and one was a real suboptimal
allocation. The other four families scored full marks. This is not validated
reasoning headroom. See [the timing and miss audit](evidence/mission-ops-1.0.2-timing.md).
All three earlier versions are archived byte-for-byte and remain readable.
Different versions are not matched improvement evidence.

The five families now have eight items each, four practice and four held-out:
- telemetry ledgers and conditional procedures retain 16 control items unchanged,
  using IDs 01–04 and 07–10 in each family, selected without reference to scores;
- schedule selection evaluates directed setup times, release/deadline windows and
  precedence across four orders. The incoming job's cutover selects the setup table
  using the previous finish time, before waiting for release;
- control replay has four frames of three updates. Snapshot guards determine
  eligibility; competing writes use smallest priority then earliest list position.
  Eligible losers count as rejected. Accepted writes commit simultaneously;
- cargo allocation chooses exactly three of six verified rows under mass, energy
  and volume limits: only 20 candidate triples, rather than 256 subsets. Ties use
  smaller mass, energy, volume, then sorted IDs. Greedy-by-benefit selection is
  deliberately insufficient in each generated instance.
Practice is set on an orbital station and held-out on a lunar base, and their tool names and keys are
disjoint. Every prompt names its exact output keys or call shape, because challenge-deep's only misses
came from unstated formats. Each expected answer is re-derived from the prompt text alone by an
independent solver in `tests/test_mission_ops.py`, and every go/no-go item has exactly one option
that is optimal under its stated rules. The suite can be measured in campaigns but is not calibrated, has no keep-policy
threshold, and cannot keep an instruction change. Retuning is a difficulty hypothesis,
not proof that the 40–80% gate will pass. Retime 1.0.3 outside a campaign before
calibration: the new tasks have not been timed, so the earlier mean cannot establish
their safety. Require an observed total within the 1,500-second margin, then two campaigns with
two evaluations each, spread of at most two items per partition, and a miss audit.
The same limits on interpretation apply as above.

Tool-schema 1.2.0 states the exact JSON call shape (`name` and `arguments`),
rejects the common `tool` alias, and forbids Markdown fences. Its scores are a
new baseline and must not be compared with 1.1.0.

`scripts/build-original-ability-suites.py` reproduces all checked-in fixtures
without downloads. Every item has an original prompt, stable ID, deterministic
scoring rule, passing reference, semantically wrong answer and malformed answer.
The packaged NOTICE includes provenance, limits and the MIT license. The normal
runtime package installer includes all six suites and the notice in the image.
Changes to prompts, expected answers or scoring semantics require a suite version
change; later results comparison must refuse mixed versions.

`ability.load()` validates metadata and all fixtures. `ability.score()` returns
`pass`, `wrong_answer` or `format_error`, plus a binary score and format validity.
No LLM judges are used. Numeric answers accept a single decimal/scientific value,
grouped thousands, common answer prefixes and trailing punctuation. Additional
numbers or explanatory prose fail the explicit one-number contract. Choice
answers accept one A–D letter with simple label/parenthesis punctuation. Code
fences around a complete text/JSON answer are tolerated.

Instruction checks count words using the versioned Python word-token regex,
check whole-word keywords case-insensitively, enforce word limits, single lines
and optional uppercase. A nonempty answer violating a constraint is wrong; an
empty/non-text answer is malformed. JSON uses a deliberately restricted closed
reference-derived schema: exact object keys, tuple lengths and primitive types;
integers use JSON integer representation, not floats or booleans. Duplicate
keys, nonfinite numbers, extra fields and incorrect types fail format. Correct
shape with incorrect values is wrong. This is not a general JSON Schema engine.

Tool-format items require exactly `name` and an `arguments` object. Tool-sequence
items require a `steps` array of two or three schema-valid calls and explicit
literal references to fields returned by earlier steps. They assess planning
and reference handling only; calls are never executed. Tool-sequence has 20
practice and 20 bundled held-out workflows with disjoint tool names and argument
keys; held-out scores are an internal transfer signal, not independent
validation. Tool-format items assess specified argument values only. They never
register, grant or invoke tools. `tool_execution_verified` stays false even for
a passing answer. No
generated code is executed. Output is bounded to 64 KiB UTF-8; malformed Unicode
and excessively nested JSON fail without evaluation or shell calls.

The suites above never run generated code. The coding challenge below does, inside
the enforced [code sandbox](CODE-SANDBOX.md).

## Coding challenge

`argos bench openclaw --suite coding` asks the assistant for 16 short Python functions:
four each to implement, repair, parse and plan, split evenly between practice and
held-out items. Every answer runs in the sandbox against 7 to 13 inputs and passes
only when all of them are right. A reply without one readable function is a format
error. A wrong value, a crash or running out of time is a wrong answer.

The sandbox gets the submitted code and the inputs. Expected values stay on the host,
which compares the results. The assistant writes each function in one reply and cannot
run or test it first, so this measures code writing rather than work with tools.

There is no fallback. If the sandbox is missing or fails its probe, the suite stops
before any model work with status `unavailable` and exit code 69. If it fails during a
run, the run ends as failed and that answer is not scored.

Version 1.0.0 is uncalibrated and original to Argos. It is available for measurement
only: improvement campaigns cannot select it and it has no keep threshold. The tasks
are public in this repository, so held-out items are an internal transfer check.
`scripts/build-coding-suite.py` writes the suite, and `tests/test_coding.py` checks
every expected value with a separately written solution.

## Running the probes

`argos bench ability --model qwen3:0.6b --suite quick` runs without setup against
an already-installed exact Ollama tag. Standard selects 70 items. Stop competing
assistant workloads first. The model must advertise at least 2048 context tokens.
Generation uses context 2048, seed 1, temperature 0 and a 128-token limit; thinking
is disabled only when the model advertises that capability. Deterministic settings
do not guarantee identical output across hardware or upstream runtime revisions.

Each item saves raw output bounded to 8 KiB UTF-8 (with a truncation flag), score, format outcome, measured latency,
backend placement and reported token/timing fields. Progress reports completed
items, elapsed time and ETA from measured completed-item time; no ETA appears
before the first item completes. No answer is retried or judged by another model.
The first item includes loading time; this is an ability run, not a speed ranking.

For a deployed OpenClaw profile, `argos bench openclaw --suite challenge-hard`
uses the isolated embedded-agent path and records per-item latency and the
verified provider/model identity. `--model-tag` can select an exact configured
candidate without changing the owner's primary model. Add `--recipe standard`
to pin context, output cap, temperature, and seed for a model comparison. The
Qwen4 OpenAI-compatible route leaves thinking under its configured model/default
controls; the run records this limitation, so inspect both configuration
receipts before treating the comparison as fully matched. For example, select
the local Qwen4 profile with:

```sh
argos bench openclaw --suite challenge-hard --recipe standard --model-tag llamacpp/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD_Q4_K_M
```

The selector is accepted only when that exact identity is registered and present
in both `agents.defaults.models` and `agents.defaults.modelPolicy.allow`; its provider
must be the pinned `http://127.0.0.1:9931/v1` OpenAI-compatible endpoint. The
temporary config contains only that provider/model and a dummy credential; the
tool deny policy remains `*`. Every turn checks the returned provider and model.
No owner token, gateway session, or other provider configuration is copied.
The custom llama.cpp route verifies the configured model identity but does not
produce an artifact-level GGUF digest; its result therefore keeps
`manifest_digest` unknown.

The Q4_K_M deployment is a different artifact from the FP8 abliterated Qwen4
shown in some community comparisons. Argos results identify the actual selected
model and configuration, but latency from this OpenClaw path is not a dedicated
tokens-per-second benchmark. Compare the same suite version and inspect the
recorded generation settings and `recipe_application` before attributing a
score change to the model. When only provider-mapped recipe fields differ,
`argos bench results --compare` labels the result `descriptive-model` and lists
those fields; it does not claim a fully matched generation-settings comparison.
These text suites do not measure image understanding or execute proposed tool
calls; passing tool-format items is not evidence of successful tool use.

The runner unloads the candidate in a finally block and reloads the previously
loaded model with its reported context. More than one loaded model is refused.
Other previous runner options cannot be recovered from `/api/ps`; restoration
does not restore unreported settings. Ctrl+C or cancellation saves partial evidence
with `state: cancelled`, incomplete coverage, and exit status 130. Backend or
restoration errors fail the run and do not save a successful result.

Private JSON files go to `~/.local/share/argos-live/results/`. `--json` emits the
result without progress text; `--results-dir`, `--ollama` and a bounded `--timeout`
are available. Every form has its own version identity; comparisons reject mixed
forms. Code execution remains explicitly omitted, and partial runs must not rank
beside complete ones.
B6 adds result management/comparison; B7 adds combined speed/ability CLI runs.
Real CPU integration checks completion and restoration, not a minimum model score
or the GPU timing target. Physical Live/GPU acceptance remains separate.
