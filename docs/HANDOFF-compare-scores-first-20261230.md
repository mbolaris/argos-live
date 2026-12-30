# Compare models shows scores first (2026-12-30)

**Changed**

- The page opens with who had the top score most often, who was fastest, and whether a person has checked the grades.
- The table of every test comes next, with score bars, plain labels and the top score marked. On phones each test is a
  stacked block, so nothing is cut off sideways.
- "Top" and the opening sentence count only tests that every model finished and had graded on the same number of questions.
  Ungraded, partial and missing results are left out. When all models tie, no cell is marked.
- Runs in progress show at the top. Finished runs, settings, before-and-after pairs, step-through and replaced runs are in
  closed sections below. Nothing was removed.

**Not changed:** saved records, grading and the data the page reads.

**Checks:** new cases in `test-arena-ui.mjs` and a Compare models section in `smoke-places-browser.mjs`. Drawn with saved
results from the live computer at desktop and phone size.

**Uncertain:** the opening sentence counts tests, not questions, and does not weigh one test above another. Some tests ran
with different recorded settings; the row says "settings differ" when they did.
