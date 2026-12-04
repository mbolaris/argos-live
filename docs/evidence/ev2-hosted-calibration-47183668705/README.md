# EV2 hosted calibration evidence — 2026-12-03

This directory contains an answer-free aggregate receipt from the second attempt at the
`challenge-hard` hosted practice sample. The first attempt ended when the GitHub-hosted runner
lost communication; it produced no score or artifact.

- Suite: `challenge-hard` 1.0.0
- Model: `ollama/qwen3:4b-instruct-2507-q4_K_M`
- Sample: 15 practice items, three per scorer category; zero held-out items
- Result: 5/15 (33.3%), below the 40–70% target
- Format errors: 3, all in numeric (0/3)
- Successful attempt runtime: 42m 9s
- [Attempt 1, runner communication loss](https://github.com/mbolaris/argos-live/actions/runs/47183668705?attempt=1)
- [Attempt 2, aggregate receipt](https://github.com/mbolaris/argos-live/actions/runs/47183668705?attempt=2)
- [Repeat-run receipt: 6/15, one-item spread](../ev2-hosted-calibration-47216998785/ev2-challenge-hard-calibration.json)

The receipt has no prompts, raw answers, item identifiers, or held-out content. This is a
preliminary practice sample, not a full-suite score and not evidence about Toronado's deployed
model. Across the two scored samples, the mean was 11/30 (36.7%), below target. A later repeat
attempt initially lost runner communication without producing a receipt; the retry scored 6/15.
