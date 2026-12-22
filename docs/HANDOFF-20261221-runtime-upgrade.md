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

## OpenClaw liveness packaging

The image now applies the host’s reviewed liveness patch to the pinned
OpenClaw package. The manifest records original and patched SHA-256 values
and exact replacement anchors. The installer checks all files before writing,
and the build runs a callback, rate-limit, abort and owner-fencing smoke test.
Three patch unit tests and the smoke test passed against the real pinned
upstream files in a disposable fixture. A fresh image is still required.

## Hardened image and acceptance

Branch `upgrade/runtime-20261221`, worktree
`~/.codex/worktrees/argos-runtime-upgrade-20261221`.
Commit `0870f4c55d4644a4bb7429702016454e3c263b97` builds the final candidate.
The owner’s display settings were incorporated with XFCE packages. The image
installs the hash-verified OpenClaw liveness patch and pins parse5 8.1.1.
Changes are in `versions.env`, `scripts/lock-runtime.sh`, the live hook and
runtime lock, the display policy files, liveness scripts and manifest, and
their focused tests. The original checkout remains intact.

Toronado ISO at
`/var/lib/argos-live/runtime-upgrade-hardened-20261221/source/artifacts/argos-live-amd64.iso`
has SHA-256 `93a80a6e957109378c0c39157b8cdffce49dc2ccf75844b99e2d432c4a1c6e92`.
The build verified the installed patch hashes, parse5 version and display
session script. The package comparison against the prior builder shows 4 added,
4 removed and 37 changed packages. The removals are the superseded kernel and
matching headers and build tools. Full details and reports are in
`docs/evidence/runtime-upgrade-hardened-20261221/`.

Offline KVM managed and guest runs passed startup, CPU inference, the visible
Model Lab baseline and assistant resumption. The guest run verified the RAM
policy. The first guest attempt failed after the button click. A retry with
additional diagnostic logging in the disposable test harness passed. The
acceptance conditions were unchanged. Cropped desktop and lab screenshots
from both successful runs were reviewed. Direct kernel boot was used.

The focused liveness, runtime lock, candidate and ISO report tests passed
13 tests. An isolated patched OpenClaw passed schema/recovery, liveness and
native Ollama chat checks. The audit still reports bundled npm findings, as
documented in `docs/RUNTIME-AUDIT-20261221.md`. The parse5 override is in the
candidate image and source, and the running host was left unchanged this step.

The next release step is physical firmware boot and GPU acceptance, followed
by the preservation checks in the release process before any media write.
Browser chat reply, guest reboot reset and effective desktop idle timing remain
unverified. The next ready preparedness assignment is P1 in
`docs/PREPAREDNESS-WORK.md` when work returns to that queue.

## Browser and display acceptance

Commit `f207df85bdff451d4c129cf4811a2778a20f8997` adds the browser and live
display checks to the QEMU harness. The focused browser protocol, display
policy and boot-entry tests passed 15 tests. The guest KVM run used the ISO
from `0870f4c` and the updated harness with KVM acceleration. Its report is
`docs/evidence/runtime-upgrade-browser-20261221/guest-vm.json`.

The live XFCE settings and X saver and DPMS timers matched the policy.
Firefox sent a unique test prompt through OpenClaw and rendered the matching
assistant bubble. The browser check used a private headless Firefox profile.
The visible desktop and Model Lab screenshots were reviewed separately.
The final guest run passed after an earlier intermittent failure following
Model Lab activation. The retry used extra failure-location logging in the
disposable harness. The acceptance conditions were unchanged.

Physical firmware boot, GPU operation, guest reboot reset and actual elapsed
idle transitions remain unverified. The ISO and running host were unchanged.

## Firmware boot and guest reset

The unmodified candidate ISO booted through OVMF UEFI under KVM. The guest
entry was selected through GRUB. A first session wrote a marker in RAM and
requested a system reboot. The second guest session had a different boot ID,
no marker and no active persistence. Both sessions verified the guest command
line and RAM-backed home. The test used no network or physical disks.
The reusable runner passed on Toronado. Its report is
`docs/evidence/runtime-upgrade-firmware-20261221/firmware-guest.json`.

The changed paths are `scripts/smoke-qemu-firmware.py`,
`scripts/qemu-firmware-guest-probe.py` and `tests/test_qemu_firmware.py`.
Three focused unit tests passed. On a Linux KVM host with QEMU, OVMF and
the ISO available, reproduce with a fresh report path using

```sh
python3 scripts/smoke-qemu-firmware.py /path/to/argos-live-amd64.iso \
  --sha256 93a80a6e957109378c0c39157b8cdffce49dc2ccf75844b99e2d432c4a1c6e92 \
  --output /path/to/new-firmware-report.json
```

The runner uses the Debian OVMF paths by default. Supply `--ovmf-code` and
`--ovmf-vars` for another installation. It selects the guest menu using
timed keyboard input and defaults to a 120-second desktop wait. Increase
`--desktop-wait` on slower hosts. The test reboots only its disposable VM.

Physical GPU acceptance, physical firmware boot, Secure Boot, actual idle
transitions and legacy firmware boot remain unverified for this ISO. The next
release step is coordinated physical acceptance and the preservation checks
in `docs/RELEASE-PROCESS.md` before any media write. The host installation
and USB were unchanged.

## Legacy BIOS and UEFI coverage

The firmware runner now supports `--firmware bios` and `--firmware uefi`
(the default). Both modes passed on the same unmodified ISO with KVM, including
a guest-initiated reboot and a fresh RAM-backed home. Reports are in
`docs/evidence/runtime-upgrade-firmware-20261221/firmware-bios.json` and
`firmware-uefi.json`. The BIOS runner waits for the highlighted ISOLINUX
desktop row before selecting the guest entry. Earlier BIOS attempts sent keys
before the menu appeared and timed out after reboot.

Use the command above with `--firmware bios` for the legacy path. Four focused
firmware tests passed. Physical hardware, Secure Boot and elapsed idle
transitions remain unverified. The physical release and preservation steps
remain pending.

## Accelerated idle transitions

The disposable UEFI/KVM guest verified the shipped XFCE defaults, then used
test-only timers. The screensaver activated after 60.4 seconds with a one-minute
delay. DPMS reached Off after 12.1 seconds with 3/5/12-second settings. A QEMU
keyboard event woke the display. XTest input did not wake DPMS in an earlier
attempt, so the harness now uses a QEMU keyboard event for that check.

Evidence is in `docs/evidence/runtime-upgrade-idle-20261221/idle-guest.json`.
The runner and guest probe are `scripts/smoke-qemu-idle.py` and
`scripts/qemu-idle-transition-probe.py`. On a Debian KVM host with OVMF, run

```sh
python3 scripts/smoke-qemu-idle.py /path/to/argos-live-amd64.iso \
  --sha256 93a80a6e957109378c0c39157b8cdffce49dc2ccf75844b99e2d432c4a1c6e92 \
  --output /path/to/new-idle-report.json --desktop-wait 90
```

The test changes settings only in the disposable guest. The production
60/120/180-minute elapsed transitions and physical display behavior remain
unverified. Physical GPU and Secure Boot acceptance also remain pending.

## Corrected idle policy candidate

The full-duration test of the previous ISO stopped when the display powered off
before the intended 180-minute mark. XFCE Screensaver 4.18.4 also controls DPMS
and clamps its sleep and off settings. Its
[upstream implementation](https://github.com/xfce-mirror/xfce4-screensaver/blob/xfce4-screensaver-4.18.4/src/gs-manager.c)
explains the additional transitions. The candidate disables the screensaver's
DPMS timers and leaves the 120/180-minute settings to XFCE Power Manager.
A shortened disposable-VM diagnostic observed screensaver activation at 60
seconds, Standby at 120 seconds and Off at 180 seconds with these controls.

The rebuilt ISO is at
`/home/argos/.local/state/argos-live/runtime-upgrade-idlefix-iso-20261221/argos-live-amd64.iso`
on Toronado. Its SHA256 is
`0b391c0786c5847dab7c9318d52a8902da8571f43cdb19409862f54bbcd67d63`.
The build used commit `db96486d6fe83cfb7540e0777ce0baf4b734a72a`.
Its Debian package list matches the previous candidate. Squashfs settings and
runtime metadata were verified. Evidence is in
`docs/evidence/runtime-upgrade-idlefix-20261221/`.

Managed and guest KVM runs passed automatic startup, Model Lab baseline and
browser chat. The shipped Firefox dashboard and live test views were visually
reviewed. Both OVMF UEFI and legacy BIOS passed virtual guest reboot/reset.
Initial runtime runs stopped during Model Lab interaction, and separate retries
passed. The screenshots were reviewed locally and are not committed.

A clean Git snapshot ran 817 tests with two failures and four import errors
because `scripts/offline_archive/run-household-v2.py` and
`score-household-v2.py` are absent from Git. Both exist as owner-local files
in the original checkout. A separate scratch run with those two files added
ran 836 tests and exposed one further pre-existing practice route mismatch
between `tests/test_practice_ledger.py` and `runtime/argoslive/web/server.py`.
The owner files and original checkout were preserved. A host-dependent guest
RAM rejection test was made deterministic in `tests/test_guest_mode.py`.

The full-duration idle test passed with `scripts/smoke-qemu-idle.py --full-duration`
and `scripts/qemu-idle-duration-probe.py`. Screensaver activation occurred at
3602.8 seconds, Standby at 7203.8 seconds and Off at 10804.9 seconds. Keyboard
input woke the display. The report is `idle-duration.json` in the evidence directory.
Physical GPU, Secure Boot and physical display acceptance remain pending.
No host installation or USB media was changed. The next release step is physical
acceptance and the preservation checks in `docs/RELEASE-PROCESS.md`.


## Read-only physical release review

The physical host reports an RTX 3090 with driver 550.163.01 and Secure Boot
disabled. This describes the running host. The candidate has not been booted
on physical hardware.

The active USB has mounted encrypted persistence. A read-only geometry
comparison found that the candidate's raw prefix overlaps it by 310616064 bytes.
The image also contains GPT metadata. A raw write is blocked and would require
a new preservation design even after unmounting. No physical writes were made.
The private layout and detailed report remain in Toronado's
`idlefix-geometry-review-20261222` state directory.

Changed `scripts/plan-preserving-image.py`, its focused tests and
`docs/RELEASE-PROCESS.md` to support repeatable read-only checks. The planner
never opens a physical device or authorizes writes. The focused tests passed.
The next ready release step is to identify a separate suitable test medium
and obtain approval for any erasure, then boot the candidate and verify
physical GPU inference and persistence. Secure Boot remains untested.

## SATA2 boot-library staging · 2026-12-22

The verified idlefix ISO was copied from SATA1 to SATA2's existing
`/argos/images/003-idlefix-0b391c0786c5847dab7c9318d52a8902da8571f43cdb19409862f54bbcd67d63`
directory. SATA2 was identified by serial ending `(serial omitted)` and its ATA path
before mounting its NTFS partition. The copied ISO matched SHA-256
`0b391c0786c5847dab7c9318d52a8902da8571f43cdb19409862f54bbcd67d63`.
The kernel and initrd were extracted from that ISO. The existing menu discovers
the new `guest.cfg`, which provides `Argos 003 idlefix` and
`Argos 003 idlefix - basic graphics`. Both retain encrypted removable-USB
persistence, the USB storage quirk and the ISO path. The NTFS volume was
unmounted after verification. Image 002 and the USB were left unchanged.

The running system remains on 002. Physical boot and RTX 3090 inference for
003 are still unverified. At a supervised reboot, select `Argos 003 idlefix`,
unlock the existing persistence and check the desktop, GPU inference, local
chat and persistence. Keep 002 available for recovery if boot or acceptance
fails. No reboot was initiated during staging.

## First supervised reboot

The first physical reboot returned to 002, the configured GRUB default.
The boot library's GRUB configuration uses a 10-second timeout and selects
`Argos main f7f1f61 20261219 - restart fix` by default. Select
`Argos 003 idlefix` manually for the next acceptance attempt.

The previous shutdown logged a busy `/mnt/argos-models` unmount and an
SSH-associated Python process remaining after the SSH service stopped.
The encrypted persistence mount was logged as unmounted successfully.
Toronado returned with a new boot ID, persistence mounted and the RTX 3090
visible. The 003 physical boot and GPU inference checks remain pending.

## Second supervised reboot

The second reboot also selected 002. Encrypted persistence mounted and
`nvidia-smi` detected the RTX 3090 with driver 550.163.01. Image 003 remains
unverified on physical hardware. The GRUB configuration sets 002 as the default
after loading the image menu. A subsequent attempt needs manual selection of
003 or an explicitly approved temporary change to the boot default.

## Temporary 003 default and remote-access limitation

With owner approval, both SATA2 FAT GRUB configurations were backed up to
`/mnt/argos-models/argos-boot-default-backup-20261222`. Their final default
was changed to `Argos 003 idlefix` and read back before reboot. The 002 menu
entry remains available. No raw USB write was performed.

The owner reported seeing the Argos desktop. SSH did not return during the
12-minute observation window, so the booted image, persistence and physical
GPU inference could not be verified. The candidate build hook disables SSH
by default pending trusted LAN setup. The original GRUB default has not been
restored. The backup contains both original configuration files and checksums.

When remote access is available, verify `/proc/cmdline` and persistence, test
RTX 3090 inference, and restore the two GRUB files from the backup after
checking their contents. If recovery is needed, select 002 in GRUB and
restore the original default through the previously verified SSH connection.

## Recovery through 002 and correction for the USB adapter

SSH returned on 002 with the encrypted persistence volume mounted. Both
SATA2 GRUB files matched the expected temporary edits. I restored the
checksum-verified SATA1 backups and compared both files byte for byte after
a read-only remount. The default is again 002.

The USB SSD reports removable=0. The 003 initrd requires removable=1 for
the removable-usb persistence filter. That excludes this SSD and explains
how a desktop could start without the paired profile. The previous session
left no persistent journal entry to confirm which image actually ran.

I saved the original 003 guest.cfg as 003-guest.cfg.original in the same
SATA1 backup directory and removed persistence-media=removable-usb from
both SATA2 003 entries only. This allows discovery beyond removable devices
as in 002. The USB was the only LUKS volume detected. Both entries retain
LUKS encryption. Kernel options matched the running 002 options apart from
image paths and the basic graphics nomodeset flag. NTFS readback passed
after unmount. The ISO and USB boot layout were unchanged. Next, verify
003 boot, persistence, paired SSH, GPU inference and local chat.

## Physical 003 acceptance after the persistence correction

The authorized temporary 003 selection booted the expected idlefix ISO
on Toronado with kernel 6.12.122+deb13-amd64. Paired SSH returned, encrypted
USB persistence mounted, and all four data mounts were present. No failed
system units were listed. OpenClaw reported 2026.12.17 and Ollama 0.40.25.
Both SATA2 GRUB configurations were restored from the verified SATA1 backups
and compared byte for byte after a read-only remount. The active session
remains 003 and the next default boot is 002.

The installed argoslive.starter.serve context ran qwen3:0.6b as argos on
the RTX 3090 with driver 550.163.01. Ollama reported 691326156 bytes of
691326156 in VRAM. A repeat check inspected the assembled chat text directly
and confirmed the reply "17 + 25 = 42". This exercised local Ollama chat.
Physical OpenClaw browser chat and display timing remain unverified.
The resolver warned that /etc/host.conf contains the invalid directive
argos-live. Review this separately before permanent promotion.
