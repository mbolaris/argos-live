# Argos Live

Boot a USB stick or SSD into a private, local AI assistant that measures itself and gets better at
your work while you watch.

Argos Live is a Debian live system with OpenClaw as the
assistant and Ollama for local models. Everything runs on your hardware. It is
built for people who tune local models and agents: change one thing, run a fair test, get a verdict.

## What you can do

- **Chat locally.** A small starter model is in the image and works offline. Bigger curated models
  download with an exact size, license and GPU-fit estimate before you confirm.
- **Measure.** Speed (time to first token, tokens per second) and fixed ability suites: quick (20),
  standard (70), challenge (40), three tool-call suites (40 each) and a short-document reading suite.
  Results are saved privately and compared only when the suite version, model and hardware match.
- **Let it improve itself.** Describe a recurring task and what success looks like. Argos saves
  baselines, tries one reversible instruction change, measures again and keeps the change only if it
  clears a fixed bar. **Auto Climb** runs built-in practice tiers to find weaknesses cheaply. See
  [How Argos improves itself](docs/HOW-IMPROVEMENT-WORKS.md).
- **Keep your state private.** Settings, conversations, results and models live on LUKS-encrypted
  persistence. Nothing is exposed to the network by default, and SSH stays off until you pair a key.

## Where to start

| You want to | Read |
|---|---|
| Understand how improvement and verdicts work | [docs/HOW-IMPROVEMENT-WORKS.md](docs/HOW-IMPROVEMENT-WORKS.md) |
| Boot and set up | [First run](#first-run) below and [docs/FIRST-BOOT.md](docs/FIRST-BOOT.md) |
| Benchmark models | [Speed measurements](#speed-measurements) below and [docs/ABILITY-BENCHMARK.md](docs/ABILITY-BENCHMARK.md) |
| Find any other document | [docs/README.md](docs/README.md) |
| Build the image | [Build the image](#build-the-image) below |

## Status

Development software, not a release. As of November 2026, the reference machine (Toronado) runs Argos
from an encrypted USB SSD. That setup includes a 27B model on the GPU, Auto Climb practice tiers 1–3,
task-focused campaigns and the hands-off improvement loop. Exact software pins are in
[versions.env](versions.env); release gates are in [docs/RELEASE-PROCESS.md](docs/RELEASE-PROCESS.md).
The October 3 physical acceptance record is in [docs/STATUS.md](docs/STATUS.md). No host
installation is included.

## First run

The **Argos Welcome and Assistant** window opens when XFCE starts and is also available in the applications menu. It reports local model availability, mounted encrypted persistence, and network connectivity (a network connection does not imply internet access). Choose a writable model directory, accept the conversation-only permissions, and click **Start Assistant**. Setup uses the bundled model without downloading weights; progress appears in the welcome window. A session without persistence requires explicit temporary-session confirmation. Storage is remembered by an explicit directory and identity marker; if missing, startup stops without creating fallback directories. External model volumes are not automatically mounted or encrypted.

The build includes a SHA256-pinned Qwen3 0.6B model (522,653,767 bytes including metadata), with its Apache-2.0 license. Setup copies it into selected writable storage and verifies it. Qwen4-35B-A3B Q4_K_M (`qwen4:35b-a3b-q4_K_M`) is available in the curated catalog as an optional approximately 37 GB download. Its 33.6 GiB of weights exceed the recorded RTX 3090's 24 GB VRAM, so full GPU residency is not possible on that card; CPU/RAM offload and performance remain untested. Check available RAM and storage before selecting it. To choose it, run `argos select-model --model qwen4:35b-a3b-q4_K_M`, then `argos download --required-gib 40`. Downloads require internet, can resume via repeated Ollama pulls, and all referenced blobs are SHA256-verified. `argos verify` repeats the integrity check. The tiny model is intended for basic conversation; its quality is limited.

The welcome window waits for gateway readiness before opening the authenticated local conversation in Firefox. Startup logs stay in a private file and can be inspected with **View diagnostics**; the known gateway token is redacted in that view. Closing the welcome window keeps a running assistant available. **Stop Assistant** is available for a process started by that window; reopening the window can reuse an already-ready assistant without starting another daemon. `argos start` remains available for command-line diagnostics. Neither service is exposed to the LAN by default. GitHub is unnecessary for generic local use. Optional provider setup uses OpenClaw's local onboarding prompt; keys must never enter the repository.

## Persistence and USB safety

Large models and other files can use an existing internal data volume; see [optional data storage](docs/DATA-STORAGE.md). Disk identity and mount configuration stay local to each computer. Conversations and authentication settings remain on encrypted persistence by default.

The physical boot menu defaults to the NVIDIA desktop with nouveau blocked, keeps `console=tty0`, and offers text diagnostics with GPU drivers disabled. Automatic screen locking and compositing are disabled for this live desktop; this does not remove the account password or the disk-unlock passphrase. Boot snapshots run independently of the desktop, with bounded persistent journaling and serialized export through `argos-export-boot`. Persistence must be unlocked for logs to survive a reboot.

SSH remains disabled until explicitly configured with an owner public key and trusted directly attached LAN controller. An administrator can use `scripts/setup-local-ssh.sh PUBLIC_KEY CONTROLLER_IP [USER]` from the source bundle. It enables key-only restricted access, disables forwarding, and grants only the fixed boot-evidence export command. Verify the printed host-key fingerprint on the controller. Never forward SSH through the router or distribute private keys.

Owner selected encrypted persistence with a passphrase at boot. Final media preparation must add a LUKS partition and ext4 filesystem labeled `persistence`, containing `/persistence.conf` with `/ union`. Boot parameters include `persistence persistence-encryption=luks`. Enter passphrases in a local secure prompt only. Keep a separate encrypted backup; the live image has no recovery key.

The current USB candidate and internal disks are recorded in [docs/INVENTORY.md](docs/INVENTORY.md). Disk numbers and letters are transient. Never use them alone for selection. No destructive operations until the exact device, final image checksum, and erasure are confirmed.

## Keeping the distro current

### Speed measurements

`argos bench speed --model qwen3:0.6b --json` measures an installed model using fixed public prompts, one warm-up and three measured runs per size. It saves real counts/timings and median/range, unloads the candidate and restores the previously loaded model. Stop competing assistant workloads first. See [benchmark method and limits](docs/SPEED-BENCHMARK.md); Live/GPU acceptance and dashboard cards are still pending.

`argos bench ability --model qwen3:0.6b --suite quick` runs 20 original reasoning, knowledge, instruction, JSON and tool-format probes with measured progress. `--suite standard` runs 70. Results distinguish wrong answers from format errors and save scores, output and timings privately. Generated code is excluded until execution isolation is verified. See [ability method and limits](docs/ABILITY-BENCHMARK.md).

`argos bench openclaw --suite tool-schema --json` evaluates the configured assistant on 40 schema-grounded proposed tool calls. `tool-plan` adds multi-constraint selection and value derivation; `tool-sequence` tests ordered two- and three-call plans with explicit references to prior results. Each tool suite reports separate 20-item practice and bundled held-out scores with disjoint tool names and argument keys. These authored probes do not execute tools or provide independent validation.

`argos bench results` lists saved run IDs. `--compare ID ID` compares matching complete runs, `--csv` exports that comparison, `--load ID` shows raw JSON and `--delete ID` removes a selected result. See [comparison requirements](docs/BENCHMARK-RESULTS.md).

`argos bench all --model qwen3:0.6b --suite quick --size short` runs speed followed by ability without setup. Omit `--size short` for the full speed workload. Both save independent results; `--json` emits one batch containing them. A failed ability stage keeps an already-saved speed result. `--ollama URL`, `--timeout 1–600` and `--results-dir PATH` work across benchmark commands. Stop competing workloads before benchmarking.

The [Proctor core](docs/PROCTOR-DESIGN.md) is a developer foundation for separate,
timed assessments with immutable signed transcripts. Its choice/numeric state
engine and regression tests are available; the daemon, MCP/OpenClaw adapters,
model runner and calibrated exam banks remain follow-up work.

### Hardware snapshot

`argos hw --json` reports CPU, RAM, GPU memory/driver, disks, kernel and readable Secure Boot state without requiring setup or modifying storage. Add `--model-dir /path/to/models` (repeatable) to check existing directories' capacity. Missing measurements are `null`; PCI GPU names alone do not establish driver or inference readiness. The CLI can also run from a source checkout with `python3 runtime/argos.py hw --json`.

The [release process](docs/RELEASE-PROCESS.md) tracks stable upstream releases daily, records verified candidate pins, and requires clean builds and regression/physical acceptance before promotion. Software discovery does not change a running personal profile.

## Acceptance and future milestones

See [docs/STATUS.md](docs/STATUS.md), [docs/SOFTWARE.md](docs/SOFTWARE.md), and [docs/WINDOWS-VM.md](docs/WINDOWS-VM.md). Private GitHub customization and host installation are later milestones. Import configuration only after explicit repo selection; never execute imported setup scripts by default. No personalization credentials or previous private workspace files are copied into this image.

## Build the image

Use the local Ubuntu-26.04 WSL2 environment. Build filesystems stay on WSL ext4, while source and final artifacts live in this checkout. No internal disk partition or Windows boot files are modified.

```powershell
wsl -d Ubuntu-26.04 -u root -- bash /mnt/c/Projects/Argos-Live/scripts/bootstrap-builder.sh
wsl -d Ubuntu-26.04 -u root -- bash /mnt/c/Projects/Argos-Live/scripts/lock-runtime.sh
wsl -d Ubuntu-26.04 -u root -- python3 /mnt/c/Projects/Argos-Live/scripts/fetch-seed-model.py /var/lib/argos-live/seed-model
wsl -d Ubuntu-26.04 -u root -- bash /mnt/c/Projects/Argos-Live/scripts/build.sh
```

The builder needs debootstrap, Debian archive keys, and Linux mount access. The live root includes XFCE, networking, diagnostics, cryptsetup, OpenClaw, Node, Ollama, and NVIDIA DKMS. Output: `artifacts/argos-live-amd64.iso`, `SHA256SUMS`, package manifest. Preserve build logs locally; never log credentials.
