# Mission-ops 1.0.1 initial timing and difficulty

Standalone assistant-path run `2b78ea9edfd4fd25a77490b982578678` completed all
60 items on Toronado on November 29, 2026, with unchanged qwen3.8:27b and think=true.

Elapsed: 1,656.16 seconds (27m 36s); mean item latency: 27.598 seconds.
Practice: 30/30 (100%); held-out: 28/30 (93.3%); format errors: zero.
Replay scored 10/12; every other family scored 12/12. No held-out item content is exported.

This fails both preliminary gates: it exceeds the 1,500-second sizing margin and
practice exceeds the 40–80% difficulty range. It is not a completed calibration,
and no campaign was started. The result saved and admission released normally;
the assistant remained ready without a reset or reboot.

A 40-item subset at the observed mean would take about 1,104 seconds, but shrinking
the set alone cannot address perfect practice accuracy. Version 1.0.2 therefore
uses 40 items and changes three families to compact search/simultaneous-state tasks.
Ledger/procedure controls retain the first four IDs in each partition, a selection
rule recorded before inspection of the final scores. The new families are newly
authored, not selected by observed errors. Their runtime and difficulty are unknown
until fresh measurement; no calibration or keep-policy claim follows from this revision.
