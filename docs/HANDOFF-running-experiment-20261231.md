# A change being tested no longer raises an alarm, December 31, 2026

In every campaign, once Argos changed an instruction, all pages showed a red "1 problem" and Argos experiments called the
change "Stale". Nothing was wrong. The experiment log gains entries when a change is made and when it is decided, which
can be hours apart, and `evolution.project` treats a running record that is quiet for five minutes as stopped.

- While a campaign is active and has changed an instruction (`campaign_now` in `workspace.py`), the newest quiet real
  experiment counts as running. This applies to the dashboard, the phone site, `/api/evolution` and the problem list.
- Older unfinished experiments, and one whose campaign ended without a result, still count as stopped and still show.
- Replays and saved records are unchanged. Only the state that is shown changes.
- Argos experiments says "Updates stopped" instead of "Stale". A running one says its remaining scores appear when it
  ends and links to the page that shows them live.

Seen with Toronado's real answers during the December 31 campaign. Not checked: Firefox ESR, and no image has been built
with it.
