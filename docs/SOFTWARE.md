# Software selection and redistribution

Upstream checked December 17, 2026. Exact primary runtime pins are in `versions.env`.
These are development candidate pins; physical media acceptance is recorded separately
in STATUS.md.

| Component | Pin | License / status | Primary source |
|---|---|---|---|
| Debian | trixie 13.8, signed snapshots 20261216T000000Z (development candidate) | Per-package licenses, image copyright archive | https://www.debian.org/releases/ |
| live-build | Builder version recorded by dpkg; target packages snapshot-pinned | GPL-2+ | https://packages.debian.org/trixie/live-build |
| OpenClaw | 2026.12.14 (candidate), npm sha512 integrity + transitive lock; scoped `ws` 8.23.0 override (now the same as OpenClaw's own requirement) | MIT; dependencies have separate licenses | https://github.com/openclaw/openclaw/tree/v2026.12.14 |
| Node | 26.15.1, upstream SHA256 | MIT with bundled third-party notices | https://nodejs.org/dist/v26.15.1/ |
| Ollama | 0.40.23, GitHub release SHA256; supports Qwen4-35B-A3B | MIT application; bundled CUDA libraries have NVIDIA terms | https://github.com/ollama/ollama/releases/tag/v0.40.23 |
| NVIDIA Debian driver | 550.163.01-2 | Proprietary NVIDIA components + separately licensed packaging/kernel code | https://packages.debian.org/trixie/nvidia-driver |
| FileZilla, Transmission, VLC | Debian packages from the pinned snapshot | GPL-2+ | https://packages.debian.org/trixie/filezilla, https://packages.debian.org/trixie/transmission-gtk, https://packages.debian.org/trixie/vlc |
| Flatpak, desktop portals, controller rules (`steam-devices`) | Debian packages from the pinned snapshot | LGPL-2.1+ / MIT | https://packages.debian.org/trixie/flatpak |
| Steam, RetroDECK | Not in the image. The person installs the current Flathub release from the menu | Steam is proprietary and under Valve's terms; RetroDECK is GPL-3.0 | https://flathub.org/apps/com.valvesoftware.Steam, https://flathub.org/apps/net.retrodeck.retrodeck |
| QEMU | Installed Ubuntu package recorded locally | GPL-2 with component exceptions | https://www.qemu.org/docs/master/system/invocation.html |
| Tiny model | qwen3:0.6b, manifest SHA256 7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435 | Apache-2.0; registry license included | https://huggingface.co/Qwen/Qwen3-0.6B |
| Qwen4 model | qwen4:35b-a3b-q4_K_M, catalog manifest and artifact hashes | Apache-2.0; approximately 37 GB download; optional and not bundled | https://ollama.com/library/qwen4 |

Debian current stable is 13.8. The fixed package snapshot is used instead of floating `stable` or a point-release promise. Package hashes are checked by APT signed metadata. Preserve the generated package manifest, upstream notices, Node LICENSE, OpenClaw LICENSE, and Ollama NVIDIA library notices with distributed images.

**Get Steam** and **Get RetroDECK** in the applications menu run `argos-get-app`. It needs the internet, encrypted
or unencrypted saved data and about 15 GB free, and it refuses in a guest session. It asks which drive the games go on,
and it limits Steam to the Games folder it makes there. RetroDECK keeps its own default access to the person's files.
Neither is pinned: Flathub serves the current release. Games and console system files are never part of the image.

OpenClaw 2026.12.14 requires Node >=24.16 <25 or >=26.1; selected Node 26.15.1 satisfies it. Use native Ollama `http://127.0.0.1:11434` and `api: ollama`, without `/v1`: https://docs.openclaw.ai/providers/ollama/configuration

Fresh profiles omit the retired `agents.defaults.heartbeat` setting. Existing owner profiles that still contain it are preserved and setup stops with instructions to back up the profile and run `openclaw doctor --fix` interactively; OpenClaw migrates heartbeat configuration to automation jobs. Proctor profiles also omit this retired setting. OpenClaw 2026.12 moved the Skill Workshop settings into its bundled plugin; Proctor profiles deny the `skill_workshop` and `skill_library` tools instead of using the old setting.

Ollama lists RTX 3090 (compute capability 8.6) and driver 550+ support: https://docs.ollama.com/gpu . Debian's 550 package is a compatibility candidate, not proof of GPU execution. Acceptance requires live Linux `nvidia-smi`, loaded model GPU allocation in `ollama ps`, runtime logs, and an actual OpenClaw response.

Secure Boot is enabled on Toronado. Signed Debian bootloader/kernel support does not automatically authorize an image-built DKMS NVIDIA module. A trust/enrollment workflow must be verified; do not change firmware settings or Windows boot configuration automatically. CPU VM testing does not validate this.

Repeatable build scripts and fixed dependency inputs do not yet establish byte-identical reproducibility. Two clean rebuilds and digest comparison are required before claiming that property. The builder itself must be pinned by manifest/snapshot before release.
