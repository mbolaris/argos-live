# Compare models and Test results in plain words (2026-12-30)

Claude made this change at the owner's request to keep improving the pages.

## What changed

- **Compare models, one test in detail** opens with who got the most right, who was fastest and any critical failure. One sentence says how the test was run. Marks appear only for settings that differed between models.
- The detail table stacks on phones, so nothing is cut off. The grading column appears only when models were graded differently or on different question counts.
- Grading is named for who did it: "Graded by an AI assistant", or "Read by an AI assistant, not scored" when there is no score.
- **Recent runs** shows the newest six, with a button for the rest. A finished, graded run shows its score.
- **Test results** labels are now "Better since the change", "Worse since the change", "No clear change", "Too few runs to tell" and "First setup". The rules behind them did not change: better or worse still means every run since the change scored higher or lower.
- Phone rows on Test results are two lines. The range and version show once a test is open.

Changed paths: `arena.*`, `tests.*` and `models.js` in `runtime/argoslive/web/static`, `tests/test-arena-ui.mjs`, `scripts/smoke-places-browser.mjs`.

## Not changed

No scores, records, settings or models. The saved verdict names in `score_history.py` are the same.

## Remaining

Guided missions (`/`) still has the older look and repeats its title. The image's start-up check recognizes that page by its title, so keep the title when restyling it.
