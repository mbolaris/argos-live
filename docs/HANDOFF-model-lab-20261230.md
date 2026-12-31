# Model Lab shortened, December 30, 2026

Model Lab (`/?view=lab`) listed every saved run as a full card and repeated most of Settings. With Toronado's 128 saved
runs it was 84 phone screens long. It is now about 3.

- **Saved tests** come first: one line per test with its latest score, and one line per run inside it. The recorded
  settings, categories and download are under each run's "Details". Nothing recorded was dropped from the page.
- Comparing: tick two to eight runs and a bar with the compare buttons stays in view. Results open above the list.
- **Test the chat model now** holds the two local tests that were called the "live proving ground".
- Older scores from the archive and the notes on what scores mean are folded at the end.
- Models, storage, capabilities, hardware and the assistant's controls show only in Settings. Their markup is still in
  the file because Settings uses it and the image's start-up check counts it.
- The page loads `places.css` like Settings and Self-improvement do.

`smoke-dashboard-browser.mjs` now checks downloads, storage and model switching in Settings, where they are used.
`smoke-model-lab-browser.mjs` checks the one-line-per-test list.

Not checked: Firefox ESR, and no image has been built with it.
