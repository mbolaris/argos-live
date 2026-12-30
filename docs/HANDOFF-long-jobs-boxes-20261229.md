# Harder long-jobs questions and saved token counts (2026-12-29)

**Changed:** `long-jobs` 1.3.0 has 12 new questions (`shelf`: 40 small changes to a row of twelve boxes) and 12 unchanged
ones from 1.2.0, which is now in `archive/`. Keep policy 10 moves the three-run rule to it with a practice gain of 8 of 48.
Results now save `generation_usage` for every answer that OpenClaw reports counts for, including blank replies.

**Why:** 79% of practice answers in 1.2.0 were right, so a change had to reach 46 of 48. Every blank reply had hit the
16,384-token answer limit, which saved results did not show. The [benchmark guide](ABILITY-BENCHMARK.md) has the trials.

**Checked:** `tests/test_worked_suites.py` solves every question again with separate code.

**Uncertain:** the difficulty of the new type rests on eight trial answers, and the whole version has no baseline yet.

**Next:** install the runtime and the plugin together, then run baselines of 1.3.0 before a campaign.
