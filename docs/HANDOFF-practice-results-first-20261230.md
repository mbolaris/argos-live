# Practice runs shows results first (2026-12-30)

**Changed**

- Practice runs opens with who passed the most steps, then each model's total, then every scenario, hardest first.
  Models are ranked only when they answered the same steps of the same scenarios.
- Old test queues moved from the top to a closed section at the bottom. A queue that is running still shows on top.
- Plain words replace server names: "Model on its own", "Through the assistant", "wrong-server warnings". The recorded
  setup name is in each row's tooltip.
- "Graded by" lists only the kinds of grading that exist, and is hidden when there is one kind.
- Run a test says which model takes the test and that chat is paused, instead of counting saved rows.

**Not changed:** saved records, grading, scores and the data the pages read.

**Checks:** a new Practice runs section in `smoke-places-browser.mjs`. Both pages were drawn with saved results from the
live computer at desktop and phone size.

**Uncertain:** the saved practice runs are from December 13 and 14, and no person has checked their grades.
