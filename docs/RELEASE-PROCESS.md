# Maintaining current stable software

Argos tracks the latest stable OpenClaw and Ollama releases, Debian stable with security/point updates, and a supported compatible Node runtime. Latest upstream, candidate and physically accepted image are three separate states. Never label a discovered release as installed or tested.

## Discovery

The GitHub Actions upstream workflow runs daily and on demand with read-only repository permissions. It compares OpenClaw's npm latest tag with its stable GitHub release, discovers stable Ollama, and checks the newest Node patch in our pinned major. It records exact integrity/checksum metadata and writes a candidate versions file and JSON report as artifacts. Missing metadata, a prerelease, or registry/release disagreement fails discovery. It never upgrades the live assistant, edits the repository, posts issues or publishes images.

An implementing agent can also run `node scripts/check-upstream.mjs work/upstream-report`. A successful discovery job means the check worked, not that the image is current or accepted. Read its changed-version list. The Debian portion reports snapshot age; it does not inspect every Debian package or certify that security fixes have shipped.

## Candidate preparation

1. Review upstream release notes, model/GPU compatibility, configuration migrations, changed permissions, plugin/skill compatibility and dependency advisories. Prefer the latest compatible supported LTS Node line; a major change is a deliberate compatibility decision. Check supported Node engines rather than simply selecting the numerically newest runtime.
2. Copy reviewed candidate runtime pins into `versions.env`. Refresh both Debian and Debian-security snapshots to recent available timestamps; use signed APT metadata and keep authentication enabled. Keep Debian stable codename fixed until a tested major upgrade. Include stable updates and security updates. Resolve kernel, firmware, browser, desktop and NVIDIA packages from those repositories; inspect the complete package-manifest diff. Driver upgrades require physical GPU acceptance. A snapshot older than seven days is a refresh reminder, not a security guarantee.
3. Regenerate the transitive OpenClaw lock with `scripts/lock-runtime.sh` in the compatible Linux runtime. Capture the npm audit and investigate findings; do not suppress advisories or silently force dependency replacements. Fetch exact pinned archives and verify their recorded digests. Include license/redistribution notices and a source commit in release evidence.
4. Build from a fresh chroot and newly resolved package lists. Never reuse stale rootfs/lock caches after a version change. `SOURCE_DATE_EPOCH` follows the selected Debian snapshot. Preserve the previous ISO and its acceptance record.

## Required acceptance before promotion

- Run repository tests, runtime smoke tests and a disposable first-boot ISO test. Verify wallpaper/welcome, offline bundled-model startup, readiness-to-conversation behavior, diagnostics and clean stopping/recovery.
- Back up a private disposable profile and verify restoration. Exercise Argos/Nyx/Proteus configuration compatibility with isolated workspaces, effective tool policies and conversation recall. An upstream schema change must not silently drop agents or credentials. Real personal profiles require private backups before activation.
- Rehearse configuration migrations on a disposable copy of the preserved profile. For OpenClaw 2026.10.1, run `openclaw doctor --fix --non-interactive` before starting a profile that has legacy `agents.entries.*.default` markers; verify system, heartbeat, auth-inheritance, Talk and channel owners, then run `openclaw config validate`. Do not delete the marker manually. Resolve include-file constraints using OpenClaw's documented migration process and retain the original files/state backup.
- Verify the physical desktop, persistence unlock, storage identity, retained LAN SSH/logs, local GPU inference and a saved conversation through reboot. Record exact installed versions and kernel/driver/model details. VM success does not establish physical NVIDIA acceptance.
- Produce the ISO checksum, package manifest, dependency audit, source revision, version manifest and test report. Record any unresolved blocker explicitly. Promote only after required checks pass; retain known-good rollback artifacts.

Updates should normally produce a new image plus a preservation-checked USB update. Do not perform unattended in-place npm/apt upgrades under the running personal profile. Configuration, credentials and conversations stay on encrypted persistence; model files can remain on the owner-selected DATA volume. Before media writes, reidentify the device, back it up, prove persistence preservation and obtain approval for any new erasure.

## Upgrading Toronado without writing the USB drive

The USB drive holds the only copy of the encrypted saved data. New images go to the internal boot library instead.

1. Check the source. `git merge-base --is-ancestor origin/main <build commit>` must succeed. Image 003 failed this check and removed newer application code when it booted.
2. Build, then pass the VM acceptance for that exact ISO checksum.
3. Identify every drive by serial number. Copy the ISO to the models drive and verify its checksum there.
4. Copy it to a new versioned directory in the boot library, with its kernel, initrd and `guest.cfg`. Verify the copies after a read-only remount. Never replace an existing image directory.
5. Compare the new kernel options with those of the image that is running. Record each difference.
6. Back up both GRUB files with checksums. Leave the default on the accepted image.
7. Record the installed runtime tree and its override state. Booting another image drops the override and replaces the runtime.
8. With the owner present, boot the new entry once. Confirm the image in `/proc/cmdline`, then persistence, SSH, mounts, GPU inference, browser chat, the phone page and a clean restart.
9. Run `scripts/repair-overlay-aliases.py` in report mode. Saved files can hide unrelated files in a new image.
10. Change the default only after acceptance and the owner's approval. Keep the previous image as the recovery entry.

## December 18, 2026 candidate

The source candidate pins OpenClaw 2026.12.14 and Ollama 0.40.23, one step ahead of Toronado, which runs OpenClaw 2026.12.5 and Ollama 0.40.21. Node 26.15.1 and the Debian snapshots of 20261216T000000Z are unchanged from the December 17 candidate. Toronado's runtime updater refuses bundles whose host pin differs from the installed OpenClaw, so Toronado needs this image (or the same OpenClaw upgrade) before it accepts runtime bundles built from this candidate.

OpenClaw 2026.12.14 asks for exactly `ws` 8.23.0, so `OPENCLAW_WS_OVERRIDE` now pins the same version and changes nothing; it can be dropped in a later candidate. The Argos liveness patch was ported to the renamed locals of the 2026.12.14 tool wrapper. The optional patched backend `0.40.21-argos-tool-free1` is bound to stock 0.40.21's native payload, so it cannot be selected on an image with stock 0.40.23; Toronado has it staged but not selected. The remaining findings are in [RUNTIME-AUDIT-20261218.md](RUNTIME-AUDIT-20261218.md). A clean image build, VM acceptance and physical acceptance are separate gates.

## December 17, 2026 candidate

The source candidate pins OpenClaw 2026.12.5, Ollama 0.40.21, Node 26.15.1 and Debian snapshots of 20261216T000000Z. The OpenClaw and Ollama versions are the ones Toronado already runs. Newer releases existed at preparation time (OpenClaw 2026.12.14, Ollama 0.40.23); they had not been tried on Toronado, so they were left for a later candidate.

Node 26.15.1 links `libatomic1`. The image receives it through its desktop packages; a minimal container needs it installed explicitly before `scripts/lock-runtime.sh`.

Profiles that still contain the retired `agents.defaults.heartbeat` setting stop at setup with instructions to run `openclaw doctor --fix` after a backup. Rehearse that migration on a disposable copy.

`OPENCLAW_WS_OVERRIDE` replaces OpenClaw's exact `ws` 8.22.0 dependency with the patched 8.23.0. Drop the override when a later OpenClaw pin already depends on a fixed version. The remaining findings are in [RUNTIME-AUDIT-20261217.md](RUNTIME-AUDIT-20261217.md). A clean image build, VM acceptance and physical acceptance are separate gates.

## October 11, 2026 OpenClaw candidate

Addon acceptance is a release gate: inventory bundled and external OpenClaw plugins, pin compatible external package versions/integrity, retain Linux dependency/model-asset notices, and smoke-test every advertised capability against the candidate host. Include per-agent tool denial, offline behavior, missing-provider recovery and private rollback. See [OPENCLAW-ADDONS.md](OPENCLAW-ADDONS.md); an installed plugin or copied skill is not a passed feature test.

OpenClaw 2026.10.1 remains the latest stable version on the October 12 recheck. The npm registry and signed GitHub release agree; the package integrity is recorded in `versions.env`. Its declared Node engine range (`>=24.16.0 <25 || >=26.1.0`) includes the existing Node 26.10.0 pin. This candidate intentionally changes OpenClaw only; Ollama 0.35.1 and Node 26.10.0 remain unchanged. The candidate lock and bundled addon inventory were prepared from the verified 2026.10.1 archive in [candidate run 38184735385](https://github.com/mbolaris/argos-live/actions/runs/38184735385).

The physically accepted image remains OpenClaw 2026.9.7, Ollama 0.35.0 and Node 26.10.0. This candidate does not update installed media. Candidate compatibility, a clean ISO/VM acceptance, and physical acceptance must accompany promotion.

The build enables signed security/updates snapshots, and clean 2026.9.7 CI candidates have built successfully with package manifests. The new runtime pins still need their own clean image acceptance. The 2026.10.1 npm audit reports five vulnerable transitive packages (three high, two moderate), all under `node_modules/npm/node_modules/`. Static review found the bundled npm CLI is selected only under Bun; Argos pins Node, while explicit plugin-install/update paths remain the relevant npm operations. This is not a clean audit or exploit test; keep the residual exposure visible and do not force unsupported dependency overrides. See [the October 11 audit](RUNTIME-AUDIT-20261011.md) and the [October 4 audit](RUNTIME-AUDIT-20261004.md). The snapshots were ten days old at discovery and are now pinned to `20261011T000000Z`; the clean build must authenticate them and its full package-manifest diff still needs review. Existing USB bytes are unchanged.

Daily discovery and verified hosted candidate preparation are implemented. The preparation artifact includes runtime pins, lock, addon metadata, audit and checksummed provenance; see [RUNTIME-CANDIDATES.md](RUNTIME-CANDIDATES.md). Candidate PR creation and automatic acceptance/promotion remain agent-driven. Repository Actions must be enabled for these workflows.


## Read-only geometry review

Before considering a raw image prefix, capture a fresh layout of the intended
device and identify every range that must survive. The planner accepts a saved
JSON layout and a regular image file. It never opens a physical device.

```sh
python3 scripts/plan-preserving-image.py /path/to/argos-live-amd64.iso --layout /path/to/reviewed-layout.json
```

A synthetic layout has this shape.

```json
{
  "sector_bytes": 512,
  "device_bytes": 8192,
  "mounted": false,
  "protected_ranges": [
    {"name": "persistence", "start_bytes": 4096, "size_bytes": 4096}
  ]
}
```

Exit 2 means the raw prefix is blocked by mounting, capacity or overlap.
Exit 0 establishes only that the supplied ranges do not overlap the prefix.
The planner always requires separate partition-table review and never authorizes
a write. Verify device identity, current geometry, primary and backup partition
metadata, backups and restoration before any separately authorized operation.
An image's GPT metadata can replace the device's existing metadata even when
the byte ranges do not overlap. Never write to mounted live media.
