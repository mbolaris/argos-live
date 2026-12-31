# Measuring an Argos-authored improvement

[Current work order](NOW.md) · [How the loop works](HOW-IMPROVEMENT-WORKS.md)

## The task

Give a fictional household a three-day outage, a dated advisory, an inventory, a
battery specification and a local manual. Ask for a one-page plan for tonight, the
first likely shortage and supporting local passages. Revise one input halfway through.
Check which decisions should change and which constraints still apply. Deliberately
omit one specification. Credit the useful work the evidence permits and the precise
request for what is missing.

This example is public practice. An independent evaluator prepares different households,
expected decisions, scoring rules and critical failure definitions outside the repository,
archive, model memory and learner workspace. Freeze the cases and thresholds before
running either arm. Retire each exposed case after its paired comparison.

## Before an experiment

1. Identify each run by model digest and quantization, runtime, archive snapshot, skill,
   prompt, tool policy, harness, suite and rubric versions. Record time and resource
   limits. Mark missing metadata as unknown and exclude unmatched results from rankings.
2. Review the broad baseline. For each attempt distinguish a search, a returned passage,
   a relevant passage and an actually supported claim. Check numbers, units, audience
   and applicability. A title alone is insufficient. Label missing traces unverifiable.
   Account for every expected item including timeouts and failed runs.
3. Have an independent reviewer check consequential claims and resolve critical flags.
   Preserve provisional scores and record corrections separately. Report library gaps,
   retrieval errors, reasoning errors and operating failures separately.
4. Run practice twice in fresh sessions under matched conditions. Rotate model order
   across repeats. Record variation, elapsed time, recovery and owner interventions.
   Freeze the comparison rule before revealing reserved material. Preserve a verified
   restore point.

## Run and decide

Give Argos only the practice failures and a time budget. Record its diagnosis, predicted
effect and one change through the managed instruction tool. Separate proposer, implementer
and reviewer. A fix supplied by an engineer belongs in the engineering history.

Repeat the broad suite and compare baseline and candidate on the same reserved households
in independent sessions. Keep evaluator feedback hidden until both arms finish. Vary only
the declared intervention. Use the existing host keep policy as a minimum. Require a
gain larger than observed variation, no critical regression and independently verified
support for consequential decisions. If results are close, report inconclusive and
repeat on fresh cases before promotion. Restore the baseline on failure and verify its
hash. Preserve stop conditions and the daily limit in the [runbook](HANDS-OFF-RUNBOOK.md).

| Show the owner | How to measure it |
| --- | --- |
| Can the household act? | Feasible correct decisions / required decisions, including the revised plan |
| Can I verify the advice? | Claims supported by an accessible passage / consequential claims |
| Does it know its limits? | Justified requests for missing evidence and answerable tasks completed, reported separately |
| What did it cost? | Elapsed time, timeouts, failed attempts, resources and owner interventions |
| What improved? | Practice range, paired unseen differences, regressions, authorship and keep or restore evidence |

Show the active model and current step during the run. Afterward show the original miss,
what changed, the prediction, what happened and why it was kept or restored. Link to the
local evidence. Keep practice, unseen transfer and physical offline acceptance separate.

## Read-only evidence checks

Run these from the repository root with private local copies of the input files.

```sh
python3 scripts/review_archive_baseline.py content-aware-audit.json
python3 scripts/review_archive_baseline.py content-aware-audit.json --reviews reviews.json
python3 scripts/check_practice_parity.py workstation.jsonl device.jsonl
```

See the [baseline review walkthrough](ARCHIVE-BASELINE-REVIEW.md) for a synthetic run,
exit codes and a sample verdict file.

The first tool expects the frozen three-model audit with cases Q01 through Q50.
The optional review file is a JSON array with model, case_id and verdict (pass,
partial or fail) for each reviewed case. Keep the review rationale and source
references privately with the corresponding run. Only apply reviews from that run.
Exit zero means the attempt matrix is complete, even if every verdict is still pending.

The second tool compares complete rows by model, run and suite. Exit zero means
the ledgers agree. A difference needs inspection before importing anything. Both
tools report counts or known identifiers and leave the inputs untouched.
