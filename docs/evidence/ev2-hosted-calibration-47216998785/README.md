# EV2 hosted calibration evidence — 2026-12-03

This directory contains the answer-free aggregate receipt from the successful retry of a repeated
`challenge-hard` hosted practice sample. Attempt 1 lost runner communication after 1h 7m and
produced no score or artifact.

- Suite: `challenge-hard` 1.0.0
- Model: `ollama/qwen3:4b-instruct-2507-q4_K_M`
- Sample: 15 practice items, three per scorer category; zero held-out items
- Result: 6/15 (40.0%), at the lower edge of the 40–70% target
- Format errors: 3, all in numeric (0/3)
- Successful retry native-chat job runtime: 1h 3m 46s
- [Attempt 1, runner communication loss](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=1)
- [Attempt 2, aggregate receipt](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=2)
- [First scored sample receipt](../ev2-hosted-calibration-47183668705/ev2-challenge-hard-calibration.json)

Across the two scored samples, the result moved from 5/15 to 6/15, a one-item spread. Numeric
format errors and instruction 0/3 repeated; choice improved from 1/3 to 2/3. The receipt contains
no prompts, raw answers, item identifiers, or held-out content. The two-run mean is 11/30 (36.7%),
below target, so `challenge-hard` is not calibrated for this hosted model and runtime.
