# Auto Climb watch and recovery findings

## Verified host workload soft-reset

Use `argos workload soft-reset --home /home/argos` as the trusted host owner.
The equivalent module command is `python3 -m argoslive.workload_recovery soft-reset --home /home/argos`.
It is not an agent tool, does not run automatically, and does not reset Auto Climb's
instruction/model rollback state. Resolve any outstanding mutation through its
existing journal before resuming a climb.

Reservation `state` remains `quarantined` for compatibility. The additive
`quarantine_level` is `soft_quarantine` for uncertain software/worker teardown or
`hard_quarantine` after a failed reset. Legacy quarantine is eligible for the same
strict verification, never automatically released by age. Hard quarantine cannot
use existing same-boot evidence recovery or this command; the existing verified
kernel reboot boundary is required. There is no force option.

The command acquires the parent and child OS locks, saves an owner-only diagnostic
snapshot, stops the managed assistant through its birth/port-verified authenticated
desktop stop control (including warm model unloading), then tears down birth-verified worker/service processes with TERM and
KILL. Lock files are never deleted: acquiring their OS locks proves exclusion.
An occupied lock returns `busy` without disturbing its owner. The desktop owner
itself is never killed. Process records preserve boot ID and start ticks, including
owned gateway/backend supervisors and delegated workers. Unknown surviving members
of a former worker session block recovery rather than authorizing a guessed kill.
New live same-user process births during teardown or the health probe also block
release: a worker may fork a detached CPU process that a GPU-only check would miss.
Run recovery during a quiet maintenance window to avoid unrelated process launches.
Temporary controller socket directories are not reused; retained stale sockets
remain forensic artifacts and carry no admission authority.

All three gates must pass:

1. Recorded processes have drained, including former worker sessions/groups.
2. Bounded NVIDIA memory, compute-PID and XML-detail queries succeed. No compute
   PIDs remain. Each GPU has at most 256 MiB of unexplained memory. Up to 1,536 MiB
   of additional graphics memory is accepted only for graphics-only contexts that
   were already present on that GPU before teardown, with the same live PID birth
   and root/owner UID afterwards. UUIDs bind accounting per GPU. Missing or
   inconsistent evidence, unknown/mixed process types, reused/new PIDs and excess
   graphics or residual memory all fail closed. Recheck after runtime health.
3. Parent/child exclusion is still held and runtime health passes. If the assistant
   is stopped, the normal pinned owned backend and gateway contexts are started
   for a bounded health probe and shut down cleanly. Existing listeners are never
   adopted or killed. Normal desktop startup owns the next persistent assistant.

The cold-idle baseline is deliberately conservative. The managed assistant is
stopped before this gate, so a warm model is not itself a fault. On a device where
the display exceeds the fixed graphics allowance, reset fails closed. The
unexplained-memory limit remains 256 MiB; graphics credit cannot cover unknown
allocations. Graphics process memory must not exceed either observed device total,
so double-counted or drifting evidence cannot hide an unexplained allocation.
Process names never authorize credit or termination. There is no caller-controlled
threshold override, and no graphics process is terminated by this accounting.
Review real device evidence before enabling unattended recovery. Reservations from older deployments
without `process_tracking: journaled-launches/1` require reboot recovery.
Embedded standalone evaluation turns, controller workers, delegated workers, and
owned services write a launch intent before Popen and settle it only after recording
the process birth. Unresolved launch intents block soft-reset even when GPU memory
is idle: a crash between launch and registration cannot prove the absence of an
orphaned CPU process.

Snapshots and receipts live in `.local/state/argos-live/workload/recovery/`, with
UTC creation times and unique attempt IDs. Snapshots contain reservation/child
metadata, PID ancestry, and bounded NVIDIA output, never argv, environment,
gateway configuration, or agent text. A hard marker is written before teardown;
an interrupted reset cannot leave admission open. Any verification failure retains
quarantine and records its gate and reason. Result-store files are never changed.

JSON receipts use `schema: argos-soft-reset/1`, `status`, `id`, `reservation_id`,
`generation`, `boot_id`, `created`, `snapshot`, `receipt`, and `gates` with boolean
`process`, `gpu`, `lock_health` entries for attempted gates. Failures include
`failed_gate`, `reason`, and `error_type`; GPU receipts retain bounded query output.
`gpu_verification` and `gpu_after_health_verification` add the per-GPU graphics,
residual and PID accounting, or the exact bounded rejection reason. XML process
names are never retained. NVIDIA documents `G` as a graphics context and distinguishes
it from compute and mixed context types in its [nvidia-smi reference](https://docs.nvidia.com/deploy/nvidia-smi/).
Success exits 0 with `status: ready`; an idempotent repeat exits 0 with
`status: already_ready`. Hard quarantine, busy exclusion and diagnostic refusal
exit 1. Refusals before an attempt have a reduced receipt with no snapshot path.

Every actual reset consumes one durable attempt, including manually invoked ones.
After two resets without a successful standalone evaluation or a released,
audited controller containing a validated complete evaluation, the next attempt
escalates without teardown. Successful maintenance or repeated CLI calls do not
reset this budget. No background retry loop is installed by this change.

A valid changed boot returns `reboot_recovery_pending` without teardown or escalation:
normal workload admission already knows how to settle that prior-boot reservation.
Hard quarantine records the boot of the failed reset separately from the original
worker boot, so an older worker identity cannot bypass a new hard quarantine.

Before Toronado deployment: require Linux process/service tests and CI, review
the cold-idle GPU limit on the actual hardware, and use the normal backed-up
runtime deployment path. Local mock tests do not establish GPU drainage on hardware.

Observed on a physical persistent boot of the OpenClaw 2026.10.1 image. The initial eight practice checks passed five; three answers lacked exact supporting quotes. No candidate gain was accepted.

The 8B acquisition ended interrupted near the advertised total. The coordinator imposes a 300-second operation limit and cancels its child when exceeded; the session duration and interrupted state are consistent with that path, but the old session did not retain the precise cancellation cause. This change preserves an explicit limit explanation for future occurrences without increasing budgets or retrying automatically.

The later 14B candidate failed on its third practice answer with assistant-error. The original 4B model was restored. The original CLI adapter discarded stderr, so that exact failure cannot be attributed confidently. Ollama logs show earlier GPU discovery watchdog timeouts; they are startup evidence, not proof of the later answer failure. Future nonzero CLI exits retain bounded stderr in an owner-only local log, never in browser responses.

Watch fixes: render actual reply.text; suppress the previous answer while the current task is pending; completed counts cannot exceed the suite total; show acquisition percentage and hide stale challenge content; explain receipt checks; show blocked/options-exhausted summaries, current kept model, and failed attempts. The user sees no claimed gain after an incomplete comparison.

Verification: Auto Climb coordinator tests, assistant-trial tests, Node presentation regressions and existing Chromium fixture browser smoke, including download and blocked mobile captures. Fixture results do not establish real model improvement, incremental streaming, physical GPU or Firefox acceptance.

Remaining product work: persistent before/after scorecard throughout the run; visible ladder movement after validated gains; narrative transitions that explain each candidate; actual incremental assistant output if the gateway supplies it. Do not animate invented tokens.


## Physical follow-up on Toronado

The first patched live run completed its 14B practice retest: zero gains and two regressions, so the coordinator restored the original 4B model. The 8B acquisition again ended interrupted after its weight transfer; the cause is still unconfirmed. Private onboarding exception-chain diagnostics now preserve evidence for the next explicitly bounded test.

The live run also exposed an attempt-accounting bug: the final reserved slot was treated as exhausted during its own checks. The cap now applies before choosing a new candidate, while the duration cap remains enforced during every turn and child operation. Failed attempts still consume slots. A regression verifies that a one-attempt session actually finishes exactly one attempt.

Proposal selection now tries the reviewed quote instruction before a model download when at least two misses are all correct, direct answers missing exact source quotations. Mixed failures retain the existing model policy. This changes proposal order only; independent validation, gain thresholds, exposure tracking and Keep/Restore remain unchanged.


Four additional authored validation packs (val-p5 through val-p8) provide disjoint passages and questions after the first four packs were consumed on Toronado. Original packs, scorers, acceptance thresholds and exposure history are retained without resets. New packs use the same three answer, three missing-information and two everyday-control checks. This is still a finite reading/grounding curriculum, not evidence of broad ability or unlimited climbing.


A new approved climb can resume one retained paused/interrupted job for the same exact catalog tag and freshly checked store. Cancelled and failed integrity jobs are excluded. The normal verified acquisition pipeline is retained, and failed attempts continue to consume the session budget. Acquisition UI distinguishes transfer, verification, loading, reply check and publishing; it does not call downloaded bytes a ready model.


The next physical run exposed a duplicate-instruction proposal: the reviewed quote block was already installed. Selection now excludes instructions already present in AGENTS.md. A direct isolated OpenClaw probe confirmed AGENTS.md was fully injected without truncation, while the 4B answer still omitted a quote. This is behavior evidence, not a missing-bootstrap-file diagnosis. No validation pack was consumed and no mutation occurred in that blocked attempt. Coordinator exception chains are now retained privately for future failures.


A later physical run failed during a 4B held-out baseline, before any model mutation. The CLI emitted only its generic command failure; the startup journal showed three failed readiness probes and teardown of the owned gateway. The installed OpenClaw 2026.10.1 probe handler exposes separate /readyz and /healthz contracts. Startup now distinguishes them during a bounded reserved workload: a live gateway is not killed solely for temporary readiness failure. Liveness never qualifies startup/chat, and the original failure path remains when liveness fails or no workload owns the gateway. Workload time limits and owner Stop remain active. Eleven startup and eleven dashboard-probe tests pass, including sustained failure cleanup and busy-gateway preservation.
