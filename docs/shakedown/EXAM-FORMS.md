# Original exam-style Proctor forms

Shipped exam-style forms are original Argos questions modelled on the public structure of a
familiar exam. They must never copy, paraphrase, or template official or leaked questions. Use a
style-form title, include the required non-affiliation disclaimer, and report raw counts only.
Do not compute or imply a scaled score, percentile, IQ, pass/fail result, admissions outcome, or
comparison with human test takers. An official score depends on the official test's item bank,
adaptive scoring model, and calibration; a small Argos form does not provide that evidence.

## SAT-style short form

Run the two original forms against the locally selected Argos model, outside any active campaign.
This is a planned interruption: each sitting can take up to 30 minutes, and the everyday assistant
is unavailable while the forms run.

```text
argos proctor sat --json
```

Before running, use the Argos dashboard's **Stop assistant** control and wait until its startup
status is `stopped`. The CLI refuses to compete with an existing OpenClaw gateway or Ollama
listener; do not kill processes or use systemd to work around that guard. After the command exits,
use **Start assistant** and wait for `ready` with a verified model reply. If either administration
is incomplete or leaves recovery required, do not retry it as a fresh score; resolve the workload
recovery first.

The command runs a practice form first, then a separate sealed form only if practice completes.
The sealed session uses a separate OpenClaw session, withholds correctness feedback from the model,
and returns its raw counts only to the host. Each administration has a 30-minute cap; a started
sealed session that ends incomplete remains quarantined.

Each administration is a 20-question short form: 10 Reading and Writing and 10 Math, split into
two five-question modules per section. The first module routes 0–2 correct to the easier second
module and 3–5 correct to the harder one. The four module timers total 27 minutes 46 seconds;
there is no intermission, calculator, or reference sheet. The Proctor's 30-minute cap applies to
each administration. The practice form contains 30 banked original items and the sealed form
contains a different 30; a route administers 20 of its banked items.

This deliberately abbreviated format follows only a subset of the digital SAT's public shape.
The official SAT has 54 Reading and Writing questions over two 32-minute modules and 44 Math
questions over two 35-minute modules, with a 10-minute break between sections. It reports
200–800 section scores and a 400–1600 total. Argos does not reproduce that length, full content
coverage, calculator policy, official item bank, or scoring calibration, so its results are
just raw counts such as `Reading and Writing 7/10; Math 8/10`.

Official references: [SAT structure](https://satsuite.collegeboard.org/sat/whats-on-the-test/structure),
[what SAT scores mean](https://satsuite.collegeboard.org/scores/what-scores-mean), and
[how SAT scores are calculated](https://satsuite.collegeboard.org/scores/what-scores-mean/how-scores-calculated).

## Content review record

The shipped v1 banks contain 60 original questions, 30 per form. The implementer performed a
second-pass key audit: every Math key was independently recalculated, and every Reading and
Writing key was checked against the wording and choices. One awkward sentence-combination choice
was corrected during that pass. The sidecar records the intended skill, key rationale, and a
taxonomy-owned diagnosis for every wrong option. This is an answer-key/content check, not a
psychometric calibration or an independent human review; the form remains marked
`uncalibrated`.

Rebuild and validate the shipped banks with:

```text
python scripts/build-sat-style-form.py
python scripts/shakedown-check-exam.py
```

The checker requires both forms, both sections on every route, the routing thresholds, original
content metadata, and exactly one sidecar card for every banked item and wrong option.

## Toronado shakedown record

On 2026-12-02, `qwen3.8:27b` completed both forms in one Toronado maintenance window. Practice
results were Reading and Writing 10/10 and Math 10/10. Held-out results were Reading and Writing
9/10 and Math 10/10. The assistant returned to ready afterward.

This is one engineering shakedown on the original, uncalibrated short form. Keep the section
counts separate; they do not support a scaled score, percentile, or SAT-performance prediction.
