# Argos workspace and Test lab

Branch codex/test-lab-navigation. Owner requested interactive comparisons and a coherent phone and desktop workspace. Codex implemented the views outside scored trials.

- Home shows the recommended mission. Chat opens assistant readiness and the existing Talk to Argos action. Models opens the model section.
- Evaluate opens Shakedown for a quick first lap, subsequent laps and queued jobs. Live feed reports monitored jobs and recent results. The navigation strip samples monitored activity every ten seconds.
- Test lab reads the latest matching files in /mnt/argos-models/logs every five seconds. It is independent of Shakedown. Each ring is a Qwen4 variant. Select a segment to inspect a suite. Replay animates report order at a fixed rate. The center measures coverage. The graph joins general misses by case ID. Archive, difficult and refusal answers require review.
- Archive browses the curated core and links to a separate local Kiwix service.

The main dashboard uses its existing loopback session. The separate Tailscale monitor exposes Live feed, Test lab and recent results to the configured identity. The Controls page can request a 60-second number match on the desktop. Approval permits local Ollama conversation and quick, standard or full Shakedown laps for 30 minutes. Use Disconnect to revoke it. Requesting a new code replaces any previous grant. Session storage holds the key and expiry is enforced in memory on the server. The desktop dashboard, model settings, archive and agent tools stay local. Do not publish the operator listener.

Implementation lives in runtime/argoslive/web/{server,remote_monitor,archive,test_view}.py and static/{navigation,tests,archive,shakedown,monitor,index} assets. Run tests/test_dashboard*.py, tests/test_remote_monitor.py, tests/test_archive_page.py and tests/test_test_view.py with unittest discovery and scripts/smoke-dashboard-browser.mjs with the pinned browser runtime.

Next verify on physical phones including approval, expiry and disconnect. Test lab currently assumes fixed suites and numbered progress files. Add signed-off run identities and suite hashes before comparing additional model families.
