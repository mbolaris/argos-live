# Live tests during a campaign, and Flight deck retired (2026-12-30)

**Changed**

- Flight deck is removed, as the owner asked: its page, script, styles and links. The old address `/deck` opens Home.
  Its tests went with it. No results or records were touched.
- During a campaign, Live tests shows which run it is on, whether a change is being tested, and the time left overall.
  The counts come from `/api/activity`, the same source Home uses. If they can't be read, the strip stays hidden.
- The progress bar shows right and missed answers apart, with both counts in words.
- With no question-by-question comparison yet, the page says what earlier runs of the same test and length scored.
- The graphics card's temperature and load are beside the clock.
- Streaks appear from two in a row. Internal stage names are gone.

**Not changed:** the monitor's data, tests, grading, and what stays hidden about held-out questions.

**Checks:** new cases in `test-monitor-ui.mjs`; campaign checks in `smoke-places-browser.mjs`; `/deck` in
`smoke-dashboard-browser.mjs`.

**Uncertain:** drawn with saved results and made-up progress. It has not been watched during a real campaign.
