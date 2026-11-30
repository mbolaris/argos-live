# Graphics-aware recovery accounting

A verified reset on Toronado drained its recorded processes and found zero compute
PIDs, but rejected 974 MiB of GPU memory against the original fixed 256 MiB limit.
The NVIDIA process table reported Xorg 297 MiB, window manager 4 MiB and Firefox
658 MiB: 959 MiB of graphics allocations, leaving 15 MiB unexplained. The deployed
rule escalated to hard quarantine. One explicitly approved reboot recovered it.
The desktop footprint had not been validated before that reset attempt.

After that reboot, a separate timing retry stopped at a different item with the
unchanged 180-second turn timeout. This left a new software quarantine. No further
evaluation, reset or reboot was attempted under the known-unsuitable old GPU gate.
The failed partial timing results remain failed; neither establishes calibration.

The proposed GPU gate retains 256 MiB for unexplained allocations and permits a
fixed maximum 1536 MiB of independently accounted, pre-existing graphics contexts
per GPU. It requires bounded CSV and XML evidence, matching GPU UUIDs, NVIDIA's
exact graphics-only type, and stable live PID births and root/owner UID across
teardown. Both observed total-memory readings must cover the sum of graphics
allocations. Compute or mixed contexts, unknown PIDs, PID reuse, topology changes,
missing evidence, excess graphics and unexplained residuals all reject recovery.
The check repeats after health. The existing process, lock, health, reset-attempt
cap and hard-quarantine reboot boundary are retained. There is no threshold or
force-release option. Headless numeric legacy fixtures retain the strict 256 MiB
gate; the real Linux producer always requires XML detail.

Local tests cover the observed 974/959/15 case, exact limits, stale/foreign/new
identities, ambiguous XML, mixed/compute processes, GPU UUID isolation, excessive
residuals, and GPU state changing after health. A read-only live preview parsed
three graphics contexts totalling 333 MiB and correctly rejected the still-loaded
compute process. This preview did not stop services, clear quarantine, or establish
physical acceptance of a reset.

Recovery before normal deployment requires explicit owner approval: after merge
and green main checks, execute only the exact reviewed modules in the pinned
helper's process memory for one guarded soft-quarantine recovery attempt. The
installed runtime trees remain unchanged during that command; canonical recovery
snapshots, exclusion, counters and gates still run. No caller-selected policy or
fake host is supplied. On success, use the normal backed-up runtime deployment
and health path. On failure, preserve the hard boundary and stop without retry.
Do not deploy or execute unmerged/pending recovery code.
