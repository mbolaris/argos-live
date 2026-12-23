# Mission control UI handoff

Branch `codex/argos-ui-quality` starts at `06874cc`. The original dashboard
HTML, CSS and JS hashes matched the installed files on Toronado before edits.
This is a local change. No files were deployed to Toronado.

In `runtime/argoslive/web/static/`, `index.html` and `style.css` put the
mission first and group assistant status and chat. In `app.js`, the setup
link moves focus to assistant status. The existing readiness checks still
control chat. The separate Flight Deck remains unchanged.

The 14 dashboard unit tests, JS syntax check and
`scripts/smoke-dashboard-browser.mjs` passed on Windows. Browser checks use
synthetic data in Chromium at 320, 390, 820 and 1200 pixels. The setup link
opens the workbench and focuses assistant status. Next, check Firefox ESR
on Toronado with a real model and review the handoff between Mission control
and Flight Deck, including where Home leads.
