# Campaigns stop when no change could be kept (2026-12-28)

**Changed:** `change_room` in `runtime/argoslive/instruction_changes.py` reads the keep rule and says
whether any score could still pass it. `controller_bridge.py` attaches the answer to each finished
baseline and refuses further baselines and edits with `no-room-for-a-gain`. `proctor_service.py` ends
the campaign as `no_room_for_a_gain`; the dashboard and the plugin say why.

**Not changed:** the keep rule, its thresholds, and any campaign whose change is already being measured.
Single-run health checks are not judged.

**Checks:** new cases in `test_instruction_changes`, `test_controller_bridge`, `test_proctor_service`,
`test_proctor_campaign` and `test-improvement-plugin.mjs`, including the 2026-12-27 `long-jobs` scores.

**Uncertain:** no real campaign has ended this way yet. With an older plugin installed the host still
refuses and ends the campaign, but the agent sees only a general refusal.

**Next:** a harder `long-jobs` version, because the current one has no room at 16,384 answer tokens.
