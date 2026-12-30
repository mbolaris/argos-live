# Home and Argos experiments show how close each try came (2026-12-30)

**Changed**

- Home: a panel for the last finished try with Argos's own idea, its score before and after, and the score it needed.
- Home during a campaign: which run it is on, questions done, a rough time left and when chat should be back.
  `workspace.campaign_now` sends counts only: no question, answer or score. The time left assumes every allowed run is used
  and is held back until 8% of the campaign is done.
- Argos experiments: "How close each try came" puts every measured change on one scale. It is closed on narrow screens.
- Ideas are saved with up to 1,024 characters (280 before) and are cut after a whole word. Older cut ones now end in "…".

**Not changed:** the keep rule, campaigns, and what counts as held out.

**Checks:** new cases in `test_workspace`, `test_evolution`, `test-workspace-format.mjs` and `smoke-places-browser.mjs`.
The desktop height limit for `/evolution` went from 1,376 to 1,720 px (two screens) to make room for the chart. The pages were also drawn
with saved results from the live computer.

**Uncertain:** the campaign view has only been drawn with made-up progress, not watched during a real campaign.
Tries under the older rule show the best run before and the lowest run after, because that is what that rule compared.
