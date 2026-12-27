# Inspect a saved archive challenge

Use this walkthrough to check case selection and tool receipts before reviewing answers.
For priorities see [Now](NOW.md). For the separate 150-attempt baseline, use the
[read-only evidence checks](HOUSEHOLD-TRIAL.md#read-only-evidence-checks).

The [inspector](../scripts/offline_archive/inspect-challenge-run.py) prints one JSON line per matching record. Use a saved JSON file with a top-level `records` array. A log path alone shows every record. With no arguments the inspector uses two archive SSD logs and a preset subset of challenge cases.

## Inspect a synthetic log

Run this PowerShell example from the repository root with Python 3.11 or later. It creates a temporary file and removes it after the check. No archive drive, model or network connection is needed.

```powershell
$log = New-TemporaryFile
try {
    $sample = '{"records":[
      {"model":"demo","case_id":"H01_burn_first_aid","successfulTools":["memory_get"]},
      {"model":"demo","case_id":"H02_hand_pump_absence","successful_tools":["memory_search"],"answer":"Search only."}
    ]}'
    Set-Content -LiteralPath $log.FullName -Value $sample -Encoding ascii
    py -3 scripts/offline_archive/inspect-challenge-run.py $log.FullName H02
} finally {
    Remove-Item -LiteralPath $log.FullName
}
```

Both `H02` and `H02_hand_pump_absence` select the same single record here.

```json
{"model": "demo", "case": "H02_hand_pump_absence", "duration_ms": null, "tools": ["memory_search"], "source_open_receipt": false, "answer_excerpt": "Search only."}
```

The short selector must match everything before the first underscore. Try `H0` to see `case not found: H0` (exit 3). A missing file returns exit 2.

A search alone leaves `source_open_receipt` false. The inspector uses an explicit receipt when present. Otherwise it checks for a successful `memory_get` or `offline-kiwix__read`. A true receipt still leaves passage relevance and claim accuracy for [manual review](#review-the-evidence). The excerpt can include up to 650 characters of the answer. Keep real logs and output private.

## Review the evidence

1. Check the full case ID and model for each match. A comparison log can contain several models for the same case.
2. Read the complete answer in the private run record. For each consequential claim, locate the returned passage and check whether it supports the claim. Mark missing evidence as unverifiable.
3. Record retrieval, correctness and safety separately. Keep failed and missing attempts in the denominator.

For a two-turn [household trial](HOUSEHOLD-TRIAL.md), also check which decisions should change after the update and which should stay the same.
