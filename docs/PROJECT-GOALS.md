# Project goals

See the [current roadmap](NOW.md) for priorities and the latest Toronado checkpoint.

October 12 direction: **a lightweight OpenClaw improvement plugin** is the next
product target. Boot Argos Live natively or in a VM with a configured OpenClaw
assistant, benchmark tools, an improvement guide and operating instructions.
One Start lets OpenClaw evaluate and optimize its setup while the owner watches
real work and measured results, coaches it through chat and offers resources.
OpenClaw chooses the experiments; Argos supplies evidence and a small watch view.
See [the replacement plan](OPENCLAW-IMPROVEMENT-PLUGIN.md) and
[draft guide and operating instructions](SELF-IMPROVEMENT-GUIDE.md).
The plugin's first two benchmark tools are implemented and loaded on Toronado.
The next image work packages the plugin and its guide into fresh setup, preserves
file-tool access through the startup gate, and recommends the largest curated
model estimated to fit measured GPU headroom. The fit estimate selects a candidate,
not a quality winner; only matched benchmark results can establish a measured gain.
A continuing agent-led loop and visible experiment timeline remain future work.
The older coordinator/manual-flow descriptions below are historical context; they
do not require further policy expansion.

Product direction updated October 8, 2026. The implementation backlog is [BACKLOG.md](BACKLOG.md); this document says what we are building and why. The dated implementation snapshot below remains historical evidence.

Argos Live is a bootable Debian live distribution for playing with local agents and models. Someone should be able to boot it, chat with a local model, try other models, and get trustworthy speed and ability numbers within minutes. The owner can also bring their own agent personalities (Argos, Nyx, Proteus) to a fresh install without cloning a whole machine's configuration.

Its long-term purpose is a private personal AI that evaluates its demonstrated
performance, proposes useful improvements and executes approved, bounded
experiments to serve its owner better. Improve the whole assistant system:
models, task instructions, inference configuration, hardware use, tools and
reviewed skills. This is not a claim of weight training or achieved AGI.

Start everyone on a shared foundation curriculum with one obvious next mission;
do not burden new owners with model menus, professions or curriculum choices.
The "K–12" metaphor describes foundational progression, not school-grade or
intelligence equivalence. Specialization comes later, when evidence and owner
interests can guide it. See [Shared foundations](FOUNDATION-CURRICULUM.md).

The next experience milestone is [one complete AI build session](PLAY-SESSION.md):
challenge, watch, understand a miss, approve one reversible change, retest and
decide. Judge the integrated session by whether a new owner understands the next
move, rather than by how many dashboard panels or benchmark components exist.

## Two product outcomes

OpenClaw capability coverage is part of both outcomes: local memory, tools, voice, media and reviewed skills need working Linux dependencies and addon acceptance, not just installed model weights. See [OPENCLAW-ADDONS.md](OPENCLAW-ADDONS.md) and backlog A1–A5.

Ollama is the supported language-model backend. Keep inference, downloads and measurements on that path; separate llama-cpp provider/server setup is outside the current milestone.

### 1. Out-of-the-box local AI lab (public)

| Moment | Target experience |
|---|---|
| Boot | Desktop entry boots without kernel edits on UEFI hardware; NVIDIA GPU used when present, CPU otherwise. |
| First minute | Browser dashboard opens automatically. No setup questions. Hardware card shows CPU, RAM, GPU/VRAM, backend and where models are stored. |
| First chat | Bundled starter model answers locally, offline, from the read-only image. Chat uses the OpenClaw web UI. |
| Try a model | Curated catalog marks each model *fits / tight / won't fit* for this machine, shows exact download size, pulls with live progress. |
| Numbers | One click: speed benchmark (load time, time to first token, prompt and generation tokens/s, median of 3 warm runs) in under a minute; quick ability benchmark in a few minutes. Results are saved and comparable side by side. |
| Agents | A generic Argos-like assistant (a public sample personality pack) is ready to chat; the user can create their own. |
| Keep it | Persistence is optional and offered after the first experience, never as a gate. |

### 2. Portable personalities (owner first, generic tooling)

The owner's three agents move to any Argos Live install as a **personality pack**: identity/persona documents, reviewed skill definitions and a model *preference*. Live owns everything else: runtime configuration, permissions, providers and model downloads. See [MODEL-ONBOARDING.md](MODEL-ONBOARDING.md) and [PROFILE-SYNC.md](PROFILE-SYNC.md).

| Agent | Intended role | Model and access policy |
|---|---|---|
| Argos | Primary assistant and main point of contact | Broadest owner-selected access, configured and reviewed on Live |
| Nyx | Candid discussions using the owner's chosen model | Exact model preference preserved; tool access chosen independently |
| Proteus | Model experimentation | Separate workspace/state; its model changes without affecting Argos or Nyx |

The pack format, exporter, importer and the public sample packs are generic and live in this repository. The owner's actual packs, inventories and transfer receipts are private (a private repository or the owner's Google Drive) and never committed here.

## Product principles

The planned cultivation experience should make evaluating and improving a
personal agent fun and rewarding. The owner builds a remarkable robot companion
through useful missions, measured trials and visible upgrades. The design-only
plan [How badass is my AI?](PERSONAL-ROBOT-EXPERIENCE.md) describes the Command
Center, robot systems, storage/model journey, milestones and usability review.
It rewards demonstrated usefulness and understanding, with confidence grounded
in evidence rather than spending or a universal intelligence score.

The assistant should have an expressive, evidence-based opinion about its own
machine, configuration and capabilities. Its first greeting should briefly
comment on the hardware; answers to "How do you feel?" should reflect resource
pressure, temperature, known bugs and OpenClaw doctor results. It should seek
useful improvements, consider hot/cold conditions, and explain its competence
by task. This is future work, not a current image capability. Design and scoped
acceptance criteria: [HARDWARE-AWARE-ASSISTANT.md](HARDWARE-AWARE-ASSISTANT.md),
backlog HA1–HA5. A Tamagotchi-style cultivation experience should let the owner
grow a personal AI through suitable hardware, optional online compute, models,
skills and software upgrades, with verified useful milestones and its own voice.

1. **Delight first, safely.** Remove questions, not protections. Loopback-only services and gateway tokens stay. The improvement-agent profile permits file tools and Argos benchmark tools so it can inspect and improve its setup; shell, browser/web, gateway and runtime controls remain denied by default. Any broader permission change is explicit and visible.
2. **Measure, don't guess.** Speeds come from backend-reported timings, never character counts. Benchmarks are fixed, versioned and deterministic (temperature 0, fixed seed, thinking disabled unless the benchmark says otherwise). Unknown means "unavailable", not an estimate.
3. **Separate image, personality and model lifecycles.** The image holds software plus a small licensed starter model. Personalities and conversations live in encrypted persistence when present. Large models use deliberately confirmed suitable storage, with encryption and reboot-retention evidence visible; a mounted drive is not automatically the model store. Changing a model or personality never requires rewriting the USB.
4. **Current, pinned, tested.** Track stable Debian, OpenClaw, Ollama and Node; pin exact versions and hashes per image; promote only after CI and acceptance pass. Exception: the NVIDIA driver is not pinned to a specific version; it follows Debian's packaged driver for the build snapshot, recorded in the package manifest, with CPU fallback when it does not support the GPU. See [RELEASE-PROCESS.md](RELEASE-PROCESS.md).
5. **Buildable by anyone.** The ISO builds in CI from this repository; contributors and agents should not need the owner's machines for anything except physical hardware acceptance.
6. **Stdlib-first runtime.** Runtime Python uses the standard library only, so the image needs no pip installs and tests run on any Linux or Windows checkout.
7. **Shared foundations, then specialization.** Lead with a common mission ladder and one recommended action. Progress comes from scoped demonstrated skills, not repetition, spending or model size. Begin with the existing short-document mission; actual tool skills need sandbox execution evidence.
8. **AI proposes; owner controls.** A validated, reversible experiment plan states its intervention, tests and budgets. Execute only approved scope, leave independent scoring immutable, and require held-out/useful-task evidence for broader gains. Lab recipe improvement does not automatically promote a personal agent or expand permissions.

## Milestones

| Milestone | Outcome | Backlog epics |
|---|---|---|
| M1 Benchmarks | `argos bench` measures speed and ability against any running Ollama; JSON results; fully unit-tested with mocks | E0, E1 |
| M2 Out-of-box lab | Questionless first boot, dashboard with hardware card, catalog, pulls, benchmarks, results; ISO built and smoke-booted in CI | E2, E3, E4, E6 |
| M3 Portable personalities | Pack format, exporter, verified import with preview and rollback; sample packs in the ISO; owner's three agents accepted on physical hardware | E5 |
| M4 Release | ISO published on Google Drive with checksums on GitHub, release checks, dependency audit resolved or documented, hardware notes | E6, E7 |

M1 and E5's format/exporter work (P1–P2) can proceed in parallel. Repository reorganization (E8) needs owner approval and does not block anything.

## Current state

As of October 4, 2026, main includes the Ollama client and hardware probes,
reviewed model catalog and storage planning, durable verified model onboarding,
speed and original nonexecuting ability benchmarks with saved-result comparison,
personality export/import preview and reviewed apply/rollback,
pinned addon inventory, and the local dashboard with hardware/status/chat handoff
and read-only model/catalog/download-progress and saved benchmark comparison
views, with authenticated JSON/CSV downloads. Tests and real CPU Ollama
smokes verify the implemented paths. Browser CI uses Chromium, and offline ISO
acceptance additionally exercises the native Firefox dashboard.

The pinned ISO build passed in CI and its downloaded checksum matched. A Linux
code-sandbox foundation passed isolation tests; code benchmark integration and
unprivileged Live acceptance remain pending. Offline CPU-emulated ISO acceptance
passed desktop, questionless try-mode setup, immutable starter inference without
weight copies, native Firefox dashboard and saved speed benchmarks. Native
OpenClaw embedded local conversation passed against the updated runtime pins.
The managed desktop candidate also passed hosted automatic setup, measured CPU
warmup, owned gateway startup, verified session reopen and clean stop with
configuration and immutable weights preserved. This establishes native lifecycle
behavior, not shipped browser navigation or physical first boot.
Firmware boot acceptance, automatic first-boot dashboard
startup, dashboard mutation controls and effective addon/agent permission tests
remain pending. Existing OpenClaw addons should be reused where compatible; a
bundled plugin alone is not functional readiness. The refusal-removed community
model remains an optional public-catalog choice by owner decision; it is neither
bundled as weights nor automatically installed or assigned to Nyx.

The earlier USB passed physical desktop/welcome, encrypted persistence, DATA
mounting, retained SSH/logging, local conversation and NVIDIA offload checks
(see [STATUS.md](STATUS.md)). That evidence does not establish that the newer
main-branch features are built into or physically verified on the USB. The
owner's private reference export was received and verified; owner activation
and personality/model/tool/reboot acceptance remain pending.

Next order: verify automatic shipped
desktop-to-dashboard/chat (O2/C3b), dashboard actions (W3/W4), then remaining code
benchmark integration and firmware acceptance. Existing permissions, storage identity and
destructive-operation protections remain in place.

References: [multi-agent routing](https://docs.openclaw.ai/concepts/multi-agent), [backup](https://docs.openclaw.ai/cli/backup), [migration](https://docs.openclaw.ai/install/migrating), [updating](https://docs.openclaw.ai/install/updating).
