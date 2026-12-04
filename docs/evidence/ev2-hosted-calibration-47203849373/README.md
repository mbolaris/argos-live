# EV2 hosted calibration evidence — 2026-12-03

This directory contains the answer-free aggregate receipt from the hosted `documents-long`
practice sample.

- Suite: `documents-long` 1.0.0
- Model: `ollama/qwen3:4b-instruct-2507-q4_K_M`
- Sample: 12 practice items, three per scorer category; zero held-out items
- Result: 11/12 (91.7%), above the 40–70% target
- Format errors: 0
- Native-chat job runtime: 1h 3m 34s
- [Hosted workflow run 47203849373](https://github.com/mbolaris/argos-live/actions/runs/47203849373)
- [Repeated sample receipt: 11/12, zero-item spread](../ev2-hosted-calibration-47216998558/ev2-documents-long-calibration.json)

The receipt has no prompts, raw answers, item identifiers, or held-out content. This is a
preliminary practice sample, not a full-suite score and not evidence about Toronado's deployed
model. The repeated sample scored 11/12 again in 39m 48s, also above target, with the same category
breakdown. The observed spread is zero; both runs remain too easy for calibration.
