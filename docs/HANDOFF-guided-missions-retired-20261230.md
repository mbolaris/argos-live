# Guided missions retired, Self-improvement rebuilt (2026-12-30)

Claude made this change at the owner's request. The owner asked to retire Guided missions and keep improving the pages.

## What changed

- **`/` opens Home** on the desktop, as it already did on the phone. Guided missions has left the menu and the Models page.
- **Self-improvement has its own address, `/improve`.** It opens with what happened in the last campaign, then the start form. The live view and replays, recent test runs, Argos's notes and the limits of a campaign are folded below. The live view opens by itself while a campaign runs.
- The form can now start campaigns on **Long documents** and **Hard challenge**. The campaign controller already accepted both.
- The campaign timeline leaves out repeated "still waiting" steps and keeps every saved result, change, failure and records check.
- **Remote access moved to Settings.** Its fold opens by itself when the owner's approval is needed or something is wrong. The recovery rules and requests are the same.
- **`/?view=lab`** shows the detailed test records. The image's "Argos Model Lab" launcher and its start-up check use it. The page title they look for is unchanged.
- Old addresses such as `/#improve-title`, `/#replay=…` and `/#models-title` go to the page that has that part now.

## Follow-up the same day

Every update ends with one quick test through the campaign controller. On the first install that check replaced the last real result at the top of Self-improvement. The page now recognizes an update's check by its first words. It then reports the last change Argos tried, from the change history, and mentions the check after it.

## Not changed

No keep rules, scores, records, models or saved settings. No SSH behavior.

## Remaining

- The Guided missions code is unlinked, not deleted. Its section of `index.html`, much of `app.js` and five browser checks remain, and `/?view=missions` opens it for those checks. Deleting it is the next step, as its own change.
- `scripts/qemu-guest-check.py` opens `/?view=lab` now. No image has been built with this change.
- The new running-campaign view was checked with made-up data. It has not been watched during a real campaign.
