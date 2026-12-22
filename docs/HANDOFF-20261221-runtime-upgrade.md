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

## First image boot finding

The isolated ISO from commit `09f17d7` built successfully with SHA-256
`a097278444d559be4a1a4e489505d0a93c533f630bbec16ebc0cc6ce890e0b56`.
The package comparison against the prior Toronado build showed 5 added,
22 removed and 37 changed packages. The removed set includes XFCE screensaver
and power-manager packages present in the owner's pending display changes.
Those changes remain in the original checkout.

Both KVM modes failed at first reply. A disposable diagnostic identified
Ollama 0.40.25 trying to create `manifests-v2` in the read-only seed.
The subsequent source fix gives Ollama private writable metadata and
symlinks to verified image weights. Rebuild and repeat both VM modes before
release. The first build aligned its installed package metadata after npm
installation and verified it with an npm CI dry run. Its build script used
isolated paths. The image is diagnostic and remains unpromoted.

The second ISO, from `347f9a8`, built with SHA-256
`ebe45976ef3b818db6da6d6f64658f1206ca25fdc62575c3fed03491ed20a6ed`.
Its managed desktop reached a verified first reply and gateway readiness.
The Model Lab then failed at model-service because it used the original
seed path. The next fix moves view ownership into the shared backend context
used by startup and the lab. Repeat image and VM acceptance.

## Final candidate and acceptance

Commit `fcd56ba280b925807978f5c8e361509daf17117c` built the third ISO on
Toronado at `/var/lib/argos-live/runtime-upgrade-release-20261221/source/artifacts/argos-live-amd64.iso`.
SHA-256 `9affa41c3977e136af8cd62e0a8e45967db912df08804303265d537e88dac7b7`.
The clean build verified the pinned runtime metadata. Both offline KVM runs
passed automatic startup, CPU inference, authenticated dashboard, Model Lab
speed and ability results, and assistant resumption. The guest run also
verified the RAM policy. The cropped desktop and lab screenshots were
visually reviewed. Direct kernel boot was used. Firmware boot, browser chat
reply, guest reboot reset and physical GPU acceptance remain unverified.

Build and VM reports and the complete package diff are in
`docs/evidence/runtime-upgrade-20261221/`. The build report predates VM
acceptance and retains its original boot flag. The separate VM reports
record the results.

The package diff contains 22 removals against the prior Toronado build,
including XFCE screensaver and power-manager packages. The owner's pending
display changes remain in the original checkout. Integrate and verify those
changes before promotion. The live OpenClaw liveness patch also needs
packaging review. Keep the current boot media and running Debian installation
unchanged until physical acceptance and preservation checks are complete.

## Display policy integration

The owner’s pending XFCE display policy is now included on this branch.
The package list restores screensaver and power-manager packages. The
session policy applies the owner’s 60/120/180-minute timers. The build
report checks the XML defaults. The original checkout remains unchanged.
A fresh image and VM acceptance are needed for these changes.
