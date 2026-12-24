# Runtime upgrade on current main · 2026-12-22

Branch `upgrade/runtime-main-20261222`, based on main `a7ed15e`. It replaces
`upgrade/runtime-20261221` as the source for the next image. No image has been
built from it.

## Do not promote image 003

Image 003 was built from a branch that left main at `784ac1d` on 2026-10-12,
645 commits behind. Its versions are right and its application code is old.
On the running 003 session:

- The boot refresh replaced 50 and deleted 138 runtime files, including the
  Proctor, campaign, workload lock, Shakedown and phone modules.
- The phone service fails on every start: `cannot import name 'evolution'`.
- The image has no `argos-shutdown-root.service`, which prepares the encrypted
  drive for shutdown.
- Its refresh tool cannot record a runtime override, so each 003 boot would
  replace a restored runtime again.
- Startup progress messages contain garbled characters in place of `…`.

The earlier physical results (boot, persistence, SSH, GPU inference) remain
valid for the kernel, driver, Ollama and OpenClaw versions.

Browser chat was not run on 003's own application code. Starting the October application against a
December profile could change saved state and would not test the code we ship.

## The installed runtime is recoverable

The runtime installed before December 22 was replaced at the first restart that
day, on image 002. Local version edits had probably invalidated its override
record. Applying the four `runtime-refresh-20261222T*` snapshots in reverse
order rebuilt it in a temporary directory. All hashes matched and it imported.
It is main `ecf0aef`, the Flight Deck pages and the new version pins. It
was then restored on the running 003 session with the owner's approval (below).

## host.conf

`/etc/host.conf` was never edited. Overlayfs links saved files to image inodes,
and image 003 reuses those numbers for other files. Six image files read as the
content of a saved file. Editing `host.conf` would have overwritten `hostname`.

`/etc/hostname`, `/etc/fstab` and `/etc/locale.conf` were replaced with
identical files that have new inodes. `host.conf`, `fonts.conf` and
`locale.alias` then matched the image. Backups are in
`/var/lib/argos-live/overlay-alias-fix-20261222`. Left alone: `/etc/machine-id`
(hides `logrotate.d/wtmpdb`) and two dpkg lock files (hide two package lists).
Five other saved files, mostly apt locks, cannot be opened on 003.

`scripts/repair-overlay-aliases.py` reports these cases and repairs `/etc` with
`--apply`. Its report mode ran on Toronado. Its `--apply` path has unit tests
only; the live repair used an earlier one-off script with the same method.

## Services on 003

Kiwix serves all 126 books and Argos Library responds. All four data drives are
mounted and no system unit has failed. The Model Arena viewer and the archive
evaluation server on 11435 are not running; neither starts at boot.

## Shutdown

`/mnt/argos-models` was busy because the evaluation Ollama and a Python process
had been started from an SSH session and outlived it. The two later restarts
unmounted every data drive cleanly. In all three, the journal ends about three
seconds after shutdown begins. Any longer delay is in the final stage, which is
not logged, or in firmware and the passphrase prompt. Start the evaluation
server as a user service so that it stops before its drive is unmounted.

## What this branch contains

- OpenClaw 2026.12.17, Ollama 0.40.25, parse5 8.1.1 and the December 21 Debian
  snapshots.
- Main's liveness patcher, extended to 2026.12.17. Run on the upstream files, it
  gave the same hashes as the reviewed 003 patch, so the second patcher was dropped.
- One shared writable view of the bundled model for desktop, lab and recovery.
  Main had it only in the starter helper.
- The owner's 60/120/180-minute display policy, the browser, display, firmware
  and idle VM checks, and the protected-storage planner.

Main already includes fixed-USB persistence support
(`005-fixed-usb-persistence.hook.chroot`), so an image from this branch should
not need the `persistence-media` edit that 003 needed. This has not been booted.

## Restored on the running session

The owner approved the restore on December 22. 189 files were written and
verified. The replaced files are in
`/var/lib/argos-live/runtime-restore-20261222/before.tar`. After a graceful
desktop restart:

- The assistant reached ready in 64 seconds with `qwen3.8:27b` at 64K context,
  entirely on the RTX 3090, at 47 tokens per second.
- The phone service runs again. It restarted for about a minute first, because
  its startup self-check failed and closed connections then held its port.
- OpenClaw browser chat passed on the physical machine. A temporary Firefox
  profile rendered the matching reply in 13 seconds, in the separate session
  `agent:main:argos-acceptance-20261222`.
- The same check failed in the owner's main chat. That chat has a user-selected
  model, Qwen4 35B on llama.cpp at port 9931, and that server is not running.
  The setting was left unchanged. The failed test message remains in that chat.

This result covers the restored `ecf0aef` application on the 003 system. It is
not acceptance of image 003 or of this branch. Any reboot undoes the restore:
003 replaces the runtime at boot, and 002 needs a reinstall and a new override
record.

## Main chat moved to Qwen4 on Ollama

At the owner's request, the main chat now uses
`ollama/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M`. The model was added to the
Ollama provider at 64K context, to the per-model settings and to
`agents.defaults.modelPolicy.allow`. The default stays `qwen3.8:27b`. The browser
check then passed in the main chat in 42 seconds, including the model load. The
instruction audit still passes. The previous settings are in
`~/.local/state/argos-live/main-chat-model-backup-20261222/`.

OpenClaw caps each local Ollama model at 32,768 tokens unless its settings entry
has an explicit `contextTokens`; `contextWindow` and `num_ctx` do not lift the
cap. Qwen4 now has `contextTokens: 65536`. A 39,414-token prompt in the test chat
then ran with a 65,536 budget and no compaction.

The owner then approved the same change for `qwen3.8:27b`. It changes the
evaluation configuration receipt from `d1d38938` to `1ba472b2`, recorded in the
journal as acknowledgement `9e964012a06cca0769f08f11229a2f1f`; the audit passes. A
38,838-token prompt passed in 48 seconds with the model fully on the GPU. Scores
measured before December 22, 2026 used the old cap, so run fresh baselines before
comparing. `qwen3:14b` and `qwen3:0.6b` keep the 32K cap.

## Next

1. Run fresh `qwen3.8:27b` baselines at the 64K setting.
2. Build an image from this branch, then repeat the VM and physical acceptance,
   including browser chat, before changing the boot default.
3. Remove 003 from the boot menu after its replacement is accepted.

## Checks

The Windows suite ran 1,800 Python tests with 5 failures. The same 5 fail on
main `a7ed15e`. JavaScript tests passed except `test-improvement-plugin.mjs`,
which needs an uninstalled package and fails the same way on main. Not run: the
Linux and hosted CI checks, an image build and any VM check of this branch.

## Image 004 accepted and made the default

This replaces the earlier statements here that no image had been built or booted
from this work, and that image 002 is the default.

- Pull request 307 was merged as `b1fe3a5`. Image 004 was built from that commit
  by run 51139539883. ISO SHA-256:
  `17155354c5c2b553079f81543c30a4240ea43159a52fa7434b3ddb76ef44df45`.
- The build's own VM check failed because a first chat reply on a CPU took longer
  than its 180-second limit. The same ISO then passed the managed check with the
  practice exam, the guest check, and three encrypted fixed-USB shutdowns. Pull
  request 309 set the limit to 600 seconds, which no VM run has used yet.
- It was added to the boot library beside 000 to 003 without writing the USB
  drive. Its kernel options are the same as 003's corrected ones.
- The owner was present for the first physical boot on December 22. Persistence,
  the four data volumes, SSH, the GPU and the phone page worked. The runtime
  matched `b1fe3a5` in 214 of 214 files with no manual restore. The assistant was
  ready 199 seconds after boot. Browser chat replied on Qwen4 35B and Qwen3.8 27B.
- The owner then approved it as the GRUB default. Both GRUB files differ from the
  previous ones in that one line. The previous copies are on the boot partition
  as `grub.cfg.before-default-b1fe3a5-20261222.bak` and on the models volume.
  Image 002 is the recovery entry.

Model Arena was down after the restart because its viewer had only been started by
hand on December 20. It now has a permanent user service,
`scripts/model-arena/argos-model-arena.service`, enabled on Toronado and tested
through the phone address.

The first restart on the new default, on the evening of December 22, booted image
004. Shutdown was clean and took seconds. Startup then paused for 82 minutes just
before it mounted the encrypted persistence, consistent with waiting for the
passphrase. The machine has no network until that point, so a remote restart
needs someone at the keyboard. The assistant was ready within 76 seconds of the
unlock. Model Arena, the phone page and the four data volumes came up by
themselves, and the instruction audit passed.

`logrotate.service` had been failing because `/etc/logrotate.d/dpkg` showed the
contents of `/etc/machine-id` through the persistent overlay. Rewriting the saved
`machine-id` with identical contents separated the two files, and the service now
succeeds. The backup is in
`/var/lib/argos-live/overlay-alias-fix-20261222-machine-id`. A new image can bring
back this kind of alias for other saved files, so check for it after an image change.

Open: the physical display timers are untested and the long-documents drop below is
unexplained.

## Qwen3.8 27B baselines at 64K, December 22

All 16 assistant-path runs completed on image 004 with OpenClaw 2026.12.17 and
Ollama 0.40.25, evaluation configuration `1ba472b22c0e`, instructions
`a361c58774c8` and temperature 0. The earlier column is the latest full run under
configuration `d6d85313` at 32K, on older OpenClaw and Ollama versions.

| Suite | Earlier | 64K | Result ids |
| --- | --- | --- | --- |
| quick 1.0.0 | 20/20 | 20/20 | 2076ab30 |
| standard 1.0.0 | 70/70 | 70/70 | 0f8ab500 |
| challenge 1.3.1 | 39/40 | 39/40 | 8e31b8ab |
| challenge-hard 1.0.0 | 80/80 | 77/80 | 528c7d4a |
| documents-short 1.2.0 | 32/32 | 32/32 | 2b273b6b |
| documents-long 1.0.0 | 36/40, 35/40 | 27/40, 27/40 | d8313012, 23651867 |
| tool-schema 1.2.0 | 40/40 | 40/40 | 1cb03c2c |
| tool-plan 1.1.0 | 40/40 | 40/40 | 130ba1ab |
| tool-sequence 1.0.0 | 40/40 | 40/40 | c1b16c72 |
| mission-ops 1.0.3 | 39/40 | 39/40, 39/40 | b6e86518, bdf76003 |
| mission-budget 1.0.1 | 11/30 | 10/30, 10/30 | f2a916a5, c05ab326 |
| owner-recovery-decision 0.5.0 | 3/8 | 3/8, 4/8 | dfbe2908, f59913cf |

Equal totals hide item-level variation. Between the two runs, 8 of 40
documents-long items and 12 of 30 mission-budget items changed score.

In documents-long, quote fell to 3/10 and not_stated to 4/10 in both runs, from
5-6/10 and 10/10. Answer and summary stayed at 10/10. The context size and both
runtime versions changed together, so the cause is not established. Two runs at
32K on the current versions would separate them.

## Campaign, sandbox and first coding run, December 22 to 23

A documents-long improvement campaign (watch `b4923009`) failed on December 22
after baselines of 25/40 and 26/40. OpenClaw's repetition guard stopped the
proposal turn right after `argos_compare`. No instruction changed. The owner
approved a one-time workload reset, which passed its process, GPU and lock checks.
A retry can hit the same guard.

`bubblewrap` 0.12.0-1~deb13u1 was installed on Toronado with the owner's approval.
It lives in the persistent overlay. The owner then approved adding it to the image
package list, so images built after that change include it. Image 004 does not.

Runtime `8536fbb` was then installed through the hands-off updater, stamp
`u20261223a`. The installed tree matched the bundle and the health check passed.

First coding run, Qwen3.8 27B, result `fb82b0a7`, suite 1.0.0, evaluation
configuration `1ba472b22c0e`, instructions `a361c58774c8`, 64K context, 378 seconds:

| Category | Score |
| --- | --- |
| implement | 3/4 |
| repair | 4/4 |
| parse | 3/4 |
| plan | 4/4 |
| Total | 14/16 (practice 7/8, held out 7/8) |

All 14 submitted functions passed every case. Neither miss was a wrong function:

- `implement-01` returned one sentence saying it was testing the function, and no
  code. Tools are denied on this path. The transcript was not kept, so the reason
  is not established.
- `parse-04` used all 4,096 output tokens before writing an answer. The configured
  `maxTokens` is 4096 and thinking counts toward it.

The saved result shows 7/7 held out because a silent reply lost its partition
label. The total was unaffected. The runner now keeps the label. This is one run of
an uncalibrated suite, so it is not a ranking or a baseline for keep decisions.

## Qwen4 35B against Qwen3.8 27B, December 23

Runtime `aeddb1c` was installed first, stamp `u20261223b`, and passed its health
check. All 12 assistant-path runs then completed on one configuration per model:
`cdcf023fcb5e` for Qwen4 (`UD-Q4_K_M`, digest `6f1218027725`) and `1ba472b22c0e` for
Qwen3.8 27B, both with 64K context, 4,096 output tokens and thinking on.
Instructions were `a361c58774c8`. The models were tested as configured, which is not
fully matched: Qwen3.8 has temperature 0 and Qwen4 has no temperature set. The
`--recipe` option was not usable because it limits context to 2,048 and output to
128 tokens.

| Suite | Qwen4 35B | Qwen3.8 27B |
| --- | --- | --- |
| coding 1.0.0 | 15/16 `ffe7a0c0`, 14/16 `c5c7451b` | 16/16 `93aa0bf0`, 16/16 `3df45cd5` |
| documents-long 1.0.0 | 23/40 `41dbb4bf`, 21/40 `f6ea31e1` | 24/40 `bcbade17`, 27/40 `ed80b5b5` |
| mission-budget 1.0.1 | 9/30 `8a41b5c4`, 10/30 `e206c1dc` | 16/30 `6dfcb1b0`, 10/30 `e73ec94a` |

Typical suite times were similar: about 6 minutes for coding, 9 to 11 for
documents-long and 20 to 22 for mission-budget.

- Coding is close. Qwen3.8 also scored 14/16 (`fb82b0a7`) with the same
  configuration, so a two-point difference is within its own variation. Every
  Qwen4 miss was a reply with no usable code.
- Mission-budget is close. Qwen3.8 has scored 10, 10, 16 and 10. Most misses are
  replies that used the whole output budget: 17 and 19 for Qwen4, 10 and 14 for
  Qwen3.8.
- The documents-long scorer requires exact wording. A date answered as
  `16 June (2026)` or `not stated` written in the answer field counts as wrong. One
  reviewer reading every miss, not blinded, found the right information in 38 and 37
  of 40 Qwen4 replies, against 31 and 31 for Qwen3.8. These are not official scores.
- The remaining Qwen3.8 misses are nearly all `quote` items. It quotes a readiness
  review or design limit instead of the stated exception. The question asks which
  "exact condition" applies, so its wording may contribute.

A campaign on documents-long would therefore mostly reward output format.

The runtime now has a separate right-information count for document suites
(`document_information.py`). Applied to all 42 complete documents-long runs saved on
Toronado, it gives:

| Runs | Strict score | Right information | Of which `quote` |
| --- | --- | --- | --- |
| Qwen3.8, November 22 to 26 (34 runs) | 24 to 37 | 34 to 38 | 4 to 8 |
| Qwen3.8, December 22 and 23 (6 runs) | 24 to 27 | 31 to 33 | 1 to 3 |
| Qwen4, December 23 (2 runs) | 21, 23 | 37, 38 | 7, 8 |

It agrees with the manual reading above on all four comparison runs. That is not an
independent check: the same reviewer wrote the rules after seeing these replies.

Most of November's strict-score movement was output format. The December drop for
Qwen3.8 is different: answer, not_stated and summary items still hold the right
information every time, but it now names the wrong condition on most `quote` items.
The cause is not known. The new count is not on Toronado, in the dashboard pages or
in any keep decision.

Qwen4 then ran the tool suites and mission-ops once each. The Qwen3.8 column is the
December 22 baseline.

| Suite | Qwen4 35B | Qwen3.8 27B |
| --- | --- | --- |
| tool-schema 1.2.0 | 40/40 `2a5a5f66` | 40/40 |
| tool-plan 1.1.0 | 39/40 `654077c9` | 40/40 |
| tool-sequence 1.0.0 | 37/40 `aaaaad52` | 40/40 |
| mission-ops 1.0.3 | 38/40 `498d1c63` | 39/40, 39/40 |

One tool-sequence miss was an empty reply. These suites score written tool calls.
They do not execute tools, so long sessions with real tools remain untested. The
results do not support changing the default model from Qwen3.8.
