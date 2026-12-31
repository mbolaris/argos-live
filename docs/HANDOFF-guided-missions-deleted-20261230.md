# Guided missions code deleted, December 30, 2026

The owner asked for this after [the page was retired](HANDOFF-guided-missions-retired-20261230.md).

## What went

- The `#command-center` section of `index.html` and the two pop-ups only it opened.
- Its script in `app.js`: next mission, skill map, result card, answer replay, practice trials, Auto Climb and the
  "ask about a document" box. Settings and Self-improvement used to run all of this in the background, asking the server
  for its data every few seconds. They no longer do.
- 593 style rules nothing uses now, and the harder-practice launcher in `tests.js` that lived on the old page.
- The `/?view=missions` address. It opens Home, like any other old address.
- Five browser checks and three screenshot scripts for the old page, and the unit tests of its drawing code.

## What stayed

- The live view of a running local test (`#arena`). It now sits in Model Lab under "Detailed test records".
- `scripts/smoke-model-lab-browser.mjs` takes over the parts of the old checks that still matter: one test at a time,
  stopping, what the page says while the assistant recovers, saved results, and the download window.
- The server side: `/api/command-center`, `/api/assistant-trial`, `/api/auto-climb` and `/api/lab/task`, with their
  Python modules and tests. No page calls them. Campaign, headroom and recording code shares those modules, so removing
  them is a separate job.

## Not checked

Not seen in Firefox ESR, and no image has been built with it.
