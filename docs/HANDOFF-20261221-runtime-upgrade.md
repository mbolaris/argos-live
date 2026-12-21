# Runtime upgrade handoff · 2026-12-21

Branch `upgrade/runtime-20261221` contains the scoped runtime candidate. The original checkout and its owner changes remain untouched.

## Installed and verified

- Toronado OpenClaw 2026.12.17 passed configuration validation, gateway health and a local chat. The existing profile, selected model and host liveness patch were retained.
- System Ollama 0.40.25 passed CPU and RTX 3090 starter inference. The desktop returned to its stopped state.
- The archive evaluation server on loopback 11435 now runs the verified 0.40.25 binary from the models volume. A shadow instance matched all nine model digests before the idle server was replaced. The previous binary remains on the archive volume. No model data was changed.
- Node already reported 26.15.1 on Toronado. The candidate pins that version. NVIDIA remains 550.163.01-2.

## Source and checks

- `versions.env`, the OpenClaw lock and addon inventory pin the reviewed runtime and signed Debian snapshot. The owned Ollama pin matches.
- Pack application preserves migrated automation ownership. The schema smoke checks the migrated schedule in SQLite.
- The model browser checks the pinned host Ollama version before starting a session. `scripts/offline_archive/serve-archive-evaluation.sh` provides the archive evaluation launch command.
- Pack tests passed 31 with one skip, runtime candidate tests passed 6, and model archive tests passed 18 before the additional version-check test passed. Linux owned-Ollama tests passed 6.
- The full Windows suite ran 803 tests with 5 failures, 4 errors and 40 skips. Missing household runner and scorer files are local-only in the original checkout, and several tests assume POSIX permissions or path formatting. The scoped branch does not include those unrelated files.
- OpenClaw runtime schema and isolated gateway checks passed. The npm audit still reports 5 high and 13 moderate findings. The previous runtime had the same counts. An unforced lock-only fix changed no versions.

## Release status

The Debian snapshots authenticated with Debian archive keys. A simulated upgrade proposed 70 package changes and no removals, including kernel and libc updates. The running Debian overlay and boot media were left unchanged. No physical reboot or USB write was performed.

The candidate remains unpromoted. The live host liveness patch is retained on the host and is not packaged in this image candidate. Next, review dependency exposure, package or explicitly resolve the patch difference, build a fresh image, review the package manifest and complete VM and physical GPU and boot acceptance. USB changes require the preservation and device checks in the release process.
