# Handoff: Models page in Argos Library, 2026-12-17

The owner asked for a good-looking way to browse the model archive on desktop and phone, with details and a data-driven picture for each model, and to choose one to use. It is a page at `/models` in Argos Library. **Installed on Toronado on 2026-12-17 with the owner's approval.**

## What it does

- Lists every complete model on the model and archive drives by reading the GGUF files. No model server is needed to browse. Versions of one model share a card.
- Draws each model from its numbers: one dot per 50 million parameters, bright dots for active parameters, shape for family, colour for the maker's country, ring segments for bits of precision, and a broken ring for uncensored models.
- "Use this model" starts a private Ollama on `127.0.0.1:11438`, loads the model and opens a chat. It unloads after 15 quiet minutes. If another model server has something in memory, the page asks first.
- It never changes which model Argos or the archive assistant uses.

## Changed paths

- New in `scripts/offline_archive/library/`: `model_archive.py`, `model_facts.json` (families, countries, cautions; edit this for new models), `static/models.html`, `static/models.css`, `static/models.js`, `static/portrait.js`
- Edited there: `argos_library.py` (routes, `--models`, clean stop, and reading a refused request before hanging up), `static/index.html` (Models link)
- New: `tests/test_model_archive.py`

## Checks

- `py -3 -m unittest discover -s tests -p "test_*archive*.py"`: 72 tests, 3 skipped, passed 24 times in a row under load. Earlier runs failed now and then because a refused request was dropped before its answer arrived; that is fixed.
- Built-in browser at 1360x900 and 375x812 with Toronado's real model list and a stand-in Ollama: gallery, filters, details, loading, chat, busy question.
- On Toronado, from a temporary folder on spare ports: Qwen3 0.6B loaded in 4 s, answered with and without thinking, and stopped. Graphics memory went from 177 MiB to 2,764 MiB and back to 177 MiB. The model folders were unchanged and the temporary folder was removed.
- After installing, on Toronado: all 14 models listed, installed files match `SHA256SUMS`, book suggestions still work, and the Tailscale address serves the page. Qwen3.8 27B loaded in 37 s and answered at 52 tokens a second; Qwen4 35B-A3B Q4_K_M took 48 s and 114. Graphics memory returned to 297 MiB.
- The 120B models also load and answer through the page: GPT-OSS in 129 s and Nemotron in 174 s. Graphics memory returned to 297 MiB.
- Firefox on Toronado (headless): gallery, details, loading and chat with Qwen3 0.6B, no page errors, about 60 frames a second.

## Installation and rollback

- Installed in `/mnt/argos-archive/software/library/`. `SHA256SUMS` is updated. The service file did not change.
- Replaced files (`argos_library.py`, `static/index.html`, `SHA256SUMS`) are in `/mnt/argos-archive/software/backups/pre-models-page-20261217/`.
- To roll back, copy those three back, delete `model_archive.py`, `model_facts.json`, `static/models.*` and `static/portrait.js`, and run `sudo systemctl restart argos-library`.

## Not checked

- A real phone or Safari.
- Speeds on the page come from short, structured test answers. Qwen3.8 27B logged 129 tokens a second there and 52 in ordinary prose.
- Active parameter counts are computed from each file. GPT-OSS, Nemotron and Qwen4 match their published figures.

## Next

The owner tries it on the phone. An optional later step is a separate, confirmed button that changes the model Argos itself uses.
