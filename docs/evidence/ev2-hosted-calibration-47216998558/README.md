# EV2 hosted calibration evidence — 2026-12-03

This directory contains the answer-free aggregate receipt from the repeated `documents-long`
hosted practice sample.

- Suite: `documents-long` 1.0.0
- Model: `ollama/qwen3:4b-instruct-2507-q4_K_M`
- Sample: 12 practice items, three per scorer category; zero held-out items
- Result: 11/12 (91.7%), above the 40–70% target
- Format errors: 0
- Native-chat job runtime: 39m 48s
- [Hosted workflow run 47216998558](https://github.com/mbolaris/argos-live/actions/runs/47216998558)
- [First sample receipt](../ev2-hosted-calibration-47203849373/ev2-documents-long-calibration.json)

This repeat matches the first run exactly: quote scored 2/3; answer, not-stated, and summary each
scored 3/3. The observed score spread is zero. The receipt contains no prompts, raw answers, item
identifiers, or held-out content. Both samples remain above target, so `documents-long` is not
calibrated for this hosted model and runtime.
