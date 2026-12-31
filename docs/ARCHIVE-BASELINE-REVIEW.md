# Review the archive baseline

Use the [baseline reviewer](../scripts/review_archive_baseline.py) to account for
all 150 attempts before judging answers. **Exit 0 means every expected model and
case appears exactly once.** A complete run can still contain failed attempts,
missing passages and 150 unreviewed answers.

## Choose the input

| What you have | What to run |
|---|---|
| A content-aware audit with a `cases` array, three models and Q01 through Q50 per model | Follow this guide. |
| A challenge log with a `records` array and IDs such as H02 | Use the [challenge inspector](PREPAREDNESS-WORK.md). |
| Two practice ledgers in JSON Lines format | Use the [practice parity check](HOUSEHOLD-TRIAL.md#read-only-evidence-checks). |

Run from the repository root with Python 3.11 or later. Replace the example paths
with private files outside the checkout. On Windows, substitute `py -3` for `python3`.

```sh
python3 scripts/review_archive_baseline.py /private/run/content-aware-audit.json
python3 scripts/review_archive_baseline.py /private/run/content-aware-audit.json --reviews /private/run/reviews.json
```

Start with the first command. Add reviews only after matching them to the same
run. The tool joins on `model` and `case_id` alone. It cannot detect a review
copied from another run with the same identifiers.

## Interpret the result

| Exit | What to check next |
|---|---|
| 0 | Inspect each model's evidence, execution and review fields below. |
| 1 | Read `invalid_records` and each model's `missing` and `duplicates`. Compare with the original run. A duplicate can hide a missing attempt even when `attempt_records` is 150. |
| 2 | Check the paths, UTF-8 JSON, top-level structure and review entries. An unknown verdict or a repeated review for the same model and case rejects the review file. |

For missing or duplicate pairs, the tool skips the evidence, execution and verdict
checks. Resolve the discrepancy against the saved records before reporting totals.
Keep the original files intact and account for all expected attempts.

- **`missing_evidence`** lists cases without a nonblank `excerpt` in any
  `opened_sources` entry. A title can pass this check. Read the passage to decide
  whether it supports the answer.
- **`nonzero_or_missing_returncode`** flags execution problems or absent status.
  Check the run log for the cause. A case may also appear in `missing_evidence`.
  Count that attempt once.
- **`unreviewed`** lists cases still awaiting a verdict. **`review_verdicts`**
  counts only explicit judgments. Neither a successful command nor a returned
  excerpt awards credit.

## Record a review

Keep `reviews.json` as one JSON array. This fictional example records a single
judgment. Copy the exact model ID from the report and use `pass`, `partial` or
`fail`. Leave pending cases out of the array.

```json
[
  {"model": "ollama/qwen3.8:27b", "case_id": "Q02", "verdict": "partial"}
]
```

Keep the rationale, source locator and reviewer identity privately with the run.
For missing traces, mark support as unverifiable in those notes. Review the answer
against the rubric before assigning a verdict. Have an independent reviewer check
critical flags as described in the [household trial](HOUSEHOLD-TRIAL.md#before-an-experiment).

## Try a complete run with a failed attempt

This PowerShell example generates synthetic data in a temporary file. It needs
no model, network or archive drive. Q02 fails for one model and has no passage.

```powershell
$models = 'ollama/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M', 'ollama/qwen3.8:27b', 'ollama/gpt-oss:120b'
$cases = foreach ($model in $models) {
    foreach ($number in 1..50) {
        $failed = $model -eq $models[1] -and $number -eq 2
        $sources = @()
        if (-not $failed) { $sources = @(@{ excerpt = 'Synthetic passage' }) }
        @{
            model = $model
            case_id = 'Q{0:D2}' -f $number
            returncode = [int]$failed
            opened_sources = $sources
        }
    }
}
$audit = New-TemporaryFile
try {
    @{ cases = $cases } | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $audit.FullName -Encoding ascii
    $report = py -3 scripts/review_archive_baseline.py $audit.FullName | ConvertFrom-Json
    $row = $report.models.'ollama/qwen3.8:27b'
    "exit=$LASTEXITCODE attempts=$($report.attempt_records) valid=$($report.valid_attempt_matrix)"
    "missing evidence=$($row.missing_evidence) failed=$($row.nonzero_or_missing_returncode) pending=$($row.unreviewed.Count)"
} finally {
    Remove-Item -LiteralPath $audit.FullName
}
```

Expected output for the full audit and the selected model follows.

```text
exit=0 attempts=150 valid=True
missing evidence=Q02 failed=Q02 pending=50
```

Q02 is one of the 50 pending answers for this model. The other two models also
have 50 pending answers each. No verdicts were supplied.
