# Self-improvement while a campaign runs, and the order of saved runs, December 30, 2026

**While a campaign runs, `/improve`** was 6.4 phone screens and showed the counts three times, internal ids and a whole
40-step question. With the same real answers from Toronado it is now about 2.3.

- The top says whether Argos is measuring itself or testing a change, and when chat should be back.
- The card says "Test run 2 of up to 6, question 11 of 24, about 3 hr left", with one bar for the whole campaign. The
  time left uses the same rule as Home (`campaign_now` in `workspace.py`): nothing until 8% is done.
- The run's number comes from the run itself, because the live feed keeps only the four newest runs.
- A long question starts folded. Once opened, it stays open for the next refresh and the next question.
- Answers are listed newest first, closed, five at a time. The list redraws only when an answer arrives, so one being
  read stays open.
- "Finished test runs" lists only finished ones, and says how many more or fewer were right than the run before.
- The second "Live test" card, the replay picker and the run ids are hidden until the campaign ends.

**Saved runs** were listed by the file's modification time. "Last test" on Models uses the first few, so runs copied,
restored or saved close together could name the wrong one. The list is now in order of each run's own date. The page
check that failed now and then was this fault.

Not checked: Firefox ESR, and no image has been built with it.
