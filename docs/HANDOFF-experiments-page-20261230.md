# Argos experiments page, and the prototype page removed, December 30, 2026

**Removed (the owner decided):** the unlinked `/prototype` page (`prototype.html`, `.js`, `.css`), its four routes in
`server.py` and `scripts/capture-prototype.mjs`. Nothing else used them. `/prototype` now answers "not found".

**Argos experiments (`/evolution`)** showed each experiment twice, once in a list and once in a chart, put internal ids at
the top and had six technical sections in a row. With Toronado's nine experiments it is now about 2.2 phone screens.

- One list. Each row draws where the test stood before, where it got to with the change, and the score it needed. The
  separate "How close each try came" chart is gone; its explanation is under "How to read the lines".
- The phone starts with the newest four and "Show all"; the desktop with eight. An experiment opened from a link is
  always in the list. Opening one brings its result into view.
- The open experiment reads result, scores, why, then the idea.
- Counts, timeline, questions, plan, rule and event log are inside one closed "Full record", with the ids, the
  corrections and one line naming what was not recorded. A link to one step of the timeline opens it.
- The timeline's keys (space, arrows, T, L) work only while the timeline is open. Before, pressing space to scroll the
  page started a playback nobody could see.
- Records made before the longer limit cut the idea at exactly 280 characters. The page ends those at a whole word.
- The invented examples moved to the bottom of the page.

Not checked: Firefox ESR, a real running experiment on this layout, and no image has been built with it.
