# Auto Climb baseline reuse

Base `818226b` on `fix/auto-climb-baseline-reuse-main`.

The engineering change in `runtime/argoslive/auto_climb.py` allows a new
session after budget exhaustion to reuse completed, saturated practice tiers.
Reuse requires matching configuration, instructions, code, suite, runner and
live model digest evidence. Older or incomplete records are assessed again.
The original records are retained with the new session. This is a controller
change made by the coding agent; it is not evidence of an Argos-chosen experiment.

`tests/test_auto_climb_tiers.py` covers reuse, invalid evidence, unavailable
or changed model identity and a persisted budget stop. Run
`bash scripts/check.sh` on Linux. The integrated check passed 1,774 tests
with 8 skips in a disposable Linux container, including exam and shell checks.

Live model behavior and deployment remain unverified. The December 11 records
predate the required code and model evidence and cannot be reused. The next
step is release review and an owner-authorized runtime trial with fresh evidence.
