# Contributor guide

Start with the [current work order](NOW.md) and [implementation rules](BACKLOG.md#rules-for-implementing-agents). Run `git status --short --branch` and `git rev-parse --short HEAD` from the repository root. Preserve existing edits and local files.

## Find the implementation

| Task | Start here | Focused tests |
|---|---|---|
| Search and read archive guides | [Archive view](../runtime/argoslive/web/archive.py) and [browser UI](../runtime/argoslive/web/static/archive.js) | [Archive page](../tests/test_archive_page.py) |
| Inspect a saved challenge | [Synthetic log walkthrough](PREPAREDNESS-WORK.md#inspect-a-synthetic-log) and [inspector](../scripts/offline_archive/inspect-challenge-run.py) | [Case selection and receipts](../tests/test_inspect_challenge_run.py) |
| Review the broad baseline | [Evidence checks](HOUSEHOLD-TRIAL.md#read-only-evidence-checks) and [baseline reviewer](../scripts/review_archive_baseline.py) | [Attempt counts and verdicts](../tests/test_review_archive_baseline.py) |
| Compare practice records | [Ledger comparison](../scripts/check_practice_parity.py) | [Practice parity](../tests/test_practice_parity.py) |
| Change experiment tools | [Improvement guide](SELF-IMPROVEMENT-GUIDE.md) | [Plugin tests](../tests/test-improvement-plugin.mjs) |

## Check a change locally

Run the inspector tests from the repository root. They use synthetic logs and need no archive drive, model or network access.

```sh
python3 -m unittest discover -s tests -p test_inspect_challenge_run.py
```

On Windows use `py -3` in place of `python3`. Substitute another Python test filename from the table to check that component. The wider Linux check is `bash scripts/check.sh`.

## Evaluate a household run

- **Prepare** a fictional [practice household](HOUSEHOLD-TRIAL.md). Separate prompts from the rubric. Keep unseen cases and scoring keys outside the repository and learner workspace.
- **Audit** each claim against the passage returned on that turn. Keep raw logs and private reviews out of Git.
- **Score** the original and revised decisions. Credit useful partial answers and specific requests for missing information. Include failed attempts.

In the handoff, record the branch, revision, changed paths, reproduction commands, results, remaining uncertainty and next task. Attribute the experiment to whoever chose it. Separate local checks from live model results and physical boot evidence.
